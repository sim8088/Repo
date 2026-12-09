"""Cross-source deduplication of physical watches.

Pairs are only scored when they are candidates: compatible identity (same base reference and no
conflicting configuration) and at least one positive signal (photo hash close, same serial tail or
same warranty-card month). Each scored pair gets a decision with its features written down:

  score >= 0.80 -> same          (listings point to one watch row)
  score <= 0.20 -> distinct
  otherwise     -> needs_review  (kept distinct until a person decides)

A conflicting serial tail or warranty-card month makes a pair distinct regardless of photos.
Merges are reversible: every listing keeps its origin watch id, and regrouping after a reversal
restores it.
"""

from __future__ import annotations

import json

from .db import audit, base_reference_of

SAME, DISTINCT = 0.80, 0.20


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def features(a, b) -> tuple[float, list[dict]]:
    f: list[dict] = []

    def add(name, weight, why):
        f.append({"feature": name, "weight": weight, "why": why})

    if a["serial_last4"] and b["serial_last4"]:
        if a["serial_last4"] == b["serial_last4"]:
            add("serial_tail", 0.50, f"serial ends {a['serial_last4']} in both")
        else:
            add("serial_tail", -1.00, f"serial tails differ ({a['serial_last4']} vs {b['serial_last4']})")
    else:
        add("serial_tail", 0.0, "serial tail missing on at least one side")

    if a["photo_hash"] and b["photo_hash"]:
        d = hamming(a["photo_hash"], b["photo_hash"])
        if d == 0:
            add("photo", 0.40, "identical perceptual hash: same photographs")
        elif d <= 6:
            add("photo", 0.20, f"photo hashes {d} bits apart: similar, could be the same watch re-shot "
                               "or a different watch in the same studio")
        elif d > 12:
            add("photo", -0.20, f"photo hashes {d} bits apart: different photographs")
        else:
            add("photo", 0.0, f"photo hashes {d} bits apart: inconclusive")

    if a["papers_date"] and b["papers_date"]:
        if a["papers_date"] == b["papers_date"]:
            add("papers_date", 0.15, f"warranty card dated {a['papers_date']} in both")
        else:
            add("papers_date", -0.40, f"warranty cards differ ({a['papers_date']} vs {b['papers_date']})")

    if a["seller_name"] and a["seller_name"] == b["seller_name"]:
        add("seller", 0.10, f"same seller ({a['seller_name']})")
    if a["country"] and b["country"] and a["country"] != b["country"]:
        add("country", -0.10, f"different countries ({a['country']} vs {b['country']})")

    pa, pb = _price(a), _price(b)
    if pa and pb and pa[1] == pb[1] and abs(pa[0] - pb[0]) / max(pa[0], pb[0]) <= 0.05:
        add("price", 0.05, "prices within 5%")

    score = sum(x["weight"] for x in f)
    if any(x["weight"] <= -1.0 for x in f):
        score = min(score, 0.0)
    return round(score, 3), f


def _price(row):
    if row["ask_amount"]:
        return row["ask_amount"], row["ask_currency"]
    return None


def _compatible(conn, a, b) -> bool:
    ba = base_reference_of(conn, a["match_entity_type"], a["match_entity_id"])
    bb = base_reference_of(conn, b["match_entity_type"], b["match_entity_id"])
    if ba is None or ba != bb:
        return False
    if a["match_entity_type"] == b["match_entity_type"] == "configuration":
        return a["match_entity_id"] == b["match_entity_id"]
    return True


def _candidate(a, b) -> bool:
    if a["serial_last4"] and a["serial_last4"] == b["serial_last4"]:
        return True
    if a["papers_date"] and a["papers_date"] == b["papers_date"]:
        return True
    if a["photo_hash"] and b["photo_hash"] and hamming(a["photo_hash"], b["photo_hash"]) <= 12:
        return True
    return False


def run(conn, at: str, actor: str = "auto:v1") -> list[int]:
    rows = conn.execute("SELECT * FROM listing WHERE match_level != 'unresolved'").fetchall()
    new = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a["source_id"] == b["source_id"] or not _compatible(conn, a, b) or not _candidate(a, b):
                continue
            lo, hi = sorted((a["id"], b["id"]))
            score, feats = features(a, b)
            decision = "same" if score >= SAME else "distinct" if score <= DISTINCT else "needs_review"
            prior = conn.execute(
                "SELECT * FROM dedup_decision WHERE listing_a=? AND listing_b=? ORDER BY id DESC LIMIT 1",
                (lo, hi)).fetchone()
            if prior and (prior["reversed_at"] or not prior["decided_by"].startswith("auto")):
                continue  # a person decided or reversed this pair; automation does not overrule them
            if prior and prior["features_json"] == json.dumps(feats, sort_keys=True):
                continue
            did = conn.execute(
                "INSERT INTO dedup_decision (listing_a, listing_b, decision, score, features_json, decided_by,"
                " decided_at) VALUES (?,?,?,?,?,?,?)",
                (lo, hi, decision, score, json.dumps(feats, sort_keys=True), actor, at)).lastrowid
            audit(conn, at, actor, "dedup_decision", "dedup_decision", did, listing_a=lo, listing_b=hi,
                  decision=decision, score=score)
            new.append(did)
    regroup(conn)
    conn.commit()
    return new


def current_decisions(conn):
    """Latest non-reversed decision per pair."""
    return conn.execute(
        "SELECT d.* FROM dedup_decision d WHERE d.reversed_at IS NULL AND d.id = ("
        " SELECT MAX(id) FROM dedup_decision x WHERE x.listing_a=d.listing_a AND x.listing_b=d.listing_b"
        " AND x.reversed_at IS NULL)").fetchall()


def regroup(conn) -> None:
    parent: dict[int, int] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    listings = conn.execute("SELECT id, origin_watch_id FROM listing").fetchall()
    for r in listings:
        find(r["id"])
    for d in current_decisions(conn):
        if d["decision"] == "same":
            parent[find(d["listing_a"])] = find(d["listing_b"])

    groups: dict[int, list] = {}
    for r in listings:
        groups.setdefault(find(r["id"]), []).append(r)
    for members in groups.values():
        canonical = min(m["origin_watch_id"] for m in members)
        for m in members:
            conn.execute("UPDATE listing SET watch_id=? WHERE id=?", (canonical, m["id"]))
            conn.execute("UPDATE watch SET merged_into=? WHERE id=?",
                         (None if m["origin_watch_id"] == canonical else canonical, m["origin_watch_id"]))


def decide(conn, listing_a: int, listing_b: int, decision: str, reviewer: str, at: str, reason: str) -> int:
    """A reviewer's decision. It is recorded beside the automatic one, never over it."""
    lo, hi = sorted((listing_a, listing_b))
    a = conn.execute("SELECT * FROM listing WHERE id=?", (lo,)).fetchone()
    b = conn.execute("SELECT * FROM listing WHERE id=?", (hi,)).fetchone()
    score, feats = features(a, b)
    feats.append({"feature": "reviewer", "weight": 0, "why": reason})
    did = conn.execute(
        "INSERT INTO dedup_decision (listing_a, listing_b, decision, score, features_json, decided_by, decided_at)"
        " VALUES (?,?,?,?,?,?,?)", (lo, hi, decision, score, json.dumps(feats, sort_keys=True), reviewer, at)).lastrowid
    audit(conn, at, reviewer, "dedup_review", "dedup_decision", did, decision=decision, reason=reason)
    regroup(conn)
    conn.commit()
    return did


def reverse(conn, decision_id: int, reviewer: str, at: str, reason: str) -> None:
    d = conn.execute("SELECT listing_a, listing_b FROM dedup_decision WHERE id=?", (decision_id,)).fetchone()
    # Reverse this decision and any older live one for the same pair, so nothing older resurfaces.
    conn.execute("UPDATE dedup_decision SET reversed_at=?, reversed_by=?, reversal_reason=? "
                 "WHERE listing_a=? AND listing_b=? AND id<=? AND reversed_at IS NULL",
                 (at, reviewer, reason, d["listing_a"], d["listing_b"], decision_id))
    audit(conn, at, reviewer, "dedup_reversed", "dedup_decision", decision_id, reason=reason)
    regroup(conn)
    conn.commit()
