"""Source adapters and idempotent ingestion.

Each adapter turns one source's format into the same normalized record. `ingest()` then:
  * upserts by (source, source_listing_id); re-running an unchanged snapshot changes nothing,
  * records price and status changes as listing events and ask observations,
  * marks listings missing from a full snapshot as withdrawn,
  * resolves identity for new or changed listings,
  * records a failed run (and touches no listing) when the fetch or parse fails.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import identity
from .db import audit, source_id, stable_hash

FIELDS = ("title", "ref_text", "dial_text", "bracelet_text", "bezel_text", "seller_name", "seller_type",
          "seller_verified", "country", "condition", "box", "papers", "papers_date", "serial_last4",
          "photo_hash", "provenance_flag", "original_flag", "status", "ask_amount", "ask_currency",
          "shipping_usd", "url")


class SourceUnavailable(Exception):
    pass


# --------------------------------------------------------------------------- adapters

def _read(path: Path) -> str:
    try:
        return Path(path).read_text()
    except OSError as e:
        raise SourceUnavailable(f"could not read {Path(path).name}: {e.strerror}") from e


def load_dealer_a(path) -> tuple[str, list[dict]]:
    """Dealer A pushes a JSON stock feed: nested price, set and sold blocks."""
    doc = json.loads(_read(path))
    out = []
    for it in doc["items"]:
        sold = it.get("sold") or {}
        state = {"available": "active", "sold": "sold", "hold": "active"}[it["state"]]
        out.append({
            "source_listing_id": it["sku"],
            "url": f"https://dealer-a.example/stock/{it['sku']}",
            "title": it["model"],
            "ref_text": it.get("reference"),
            "dial_text": it.get("dial"),
            "bracelet_text": it.get("bracelet"),
            "bezel_text": it.get("bezel"),
            "seller_name": "Sample Dealer A",
            "seller_type": "dealer",
            "seller_verified": 1,
            "country": it["location"]["country"],
            "condition": it.get("condition"),
            "box": int(it["set"]["box"]),
            "papers": int(it["set"]["papers"]),
            "papers_date": it["set"].get("card_date"),
            "serial_last4": it.get("serial_last4"),
            "photo_hash": it.get("image_phash"),
            "provenance_flag": None,
            "original_flag": it.get("modification"),
            "status": state,
            "ask_amount": it["price"]["amount"] if it.get("price") else None,
            "ask_currency": it["price"]["currency"] if it.get("price") else None,
            "shipping_usd": it.get("shipping_usd"),
            "sale": ({"kind": "sale", "amount": sold["amount"], "currency": sold["currency"], "on": sold["date"]}
                     if sold else None),
            "claims": {},
        })
    return doc["feed_generated"], out


def load_market_b(path, fetched_at: str) -> tuple[str, list[dict]]:
    """Marketplace B exposes a flat CSV export through its approved API."""
    text = _read(path)
    out = []
    for r in csv.DictReader(text.splitlines()):
        status = r["status"].strip().lower()
        claims = {}
        if r.get("claimed_water_resistance"):
            claims["water_resistance"] = r["claimed_water_resistance"]
        out.append({
            "source_listing_id": r["listing_id"],
            "url": f"https://marketplace-b.example/l/{r['listing_id']}",
            "title": r["title"],
            "ref_text": r["ref"] or None,
            "dial_text": r["dial"] or None,
            "bracelet_text": r["bracelet"] or None,
            "bezel_text": r["bezel"] or None,
            "seller_name": r["seller"],
            "seller_type": r["seller_type"],
            "seller_verified": int(r["verified_seller"] or 0),
            "country": r["country"],
            "condition": r["condition"] or None,
            "box": int(r["box"] or 0),
            "papers": int(r["papers"] or 0),
            "papers_date": r["papers_date"] or None,
            "serial_last4": r["serial_tail"] or None,
            "photo_hash": r["photo_phash"] or None,
            "provenance_flag": None,
            "original_flag": r["modification"] or None,
            "status": status,
            "ask_amount": float(r["price"]) if r["price"] else None,
            "ask_currency": r["currency"] or None,
            "shipping_usd": float(r["shipping_usd"]) if r["shipping_usd"] else None,
            "sale": ({"kind": "sale", "amount": float(r["sold_price"]), "currency": r["sold_currency"],
                      "on": r["sold_date"]} if status == "sold" else None),
            "claims": claims,
        })
    return fetched_at, out


def load_auction_c(path) -> tuple[str, list[dict]]:
    """Auction house C publishes results per lot: hammer, buyer's premium, estimate, provenance."""
    doc = json.loads(_read(path))
    out = []
    for lot in doc["lots"]:
        sold = lot["result"] == "sold"
        out.append({
            "source_listing_id": lot["lot_id"],
            "url": f"https://auction-c.example/lot/{lot['lot_id']}",
            "title": lot["title"],
            "ref_text": lot.get("reference"),
            "dial_text": lot.get("dial"),
            "bracelet_text": lot.get("bracelet"),
            "bezel_text": lot.get("bezel"),
            "seller_name": "Sample Auction House C",
            "seller_type": "auction_house",
            "seller_verified": 1,
            "country": lot["country"],
            "condition": lot.get("condition"),
            "box": int(lot.get("box", 0)),
            "papers": int(lot.get("papers", 0)),
            "papers_date": lot.get("papers_date"),
            "serial_last4": None,
            "photo_hash": lot.get("image_phash"),
            "provenance_flag": lot.get("provenance"),
            "original_flag": lot.get("modification"),
            "status": "sold" if sold else "unsold",
            "ask_amount": None,
            "ask_currency": None,
            "shipping_usd": None,
            "sale": {
                "kind": "auction_hammer" if sold else "unsold",
                "amount": lot.get("hammer"),
                "currency": lot["currency"],
                "on": lot["sale_date"],
                "buyer_premium_pct": lot.get("buyer_premium_pct"),
                "low_estimate": lot.get("low_estimate"),
                "high_estimate": lot.get("high_estimate"),
            },
            "claims": {},
        })
    return doc["published"], out


# --------------------------------------------------------------------------- ingestion

def ingest(conn, source_key: str, loader, *, full_snapshot: bool = True, actor: str = "ingest",
           attempted_at: str | None = None) -> dict:
    """Run one ingestion. `loader` is a zero-argument callable returning (fetched_at, records)."""
    sid = source_id(conn, source_key)
    try:
        fetched_at, records = loader()
    except (SourceUnavailable, ValueError, KeyError) as e:
        at = attempted_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute("INSERT INTO ingestion_run (source_id, fetched_at, status, error) VALUES (?,?,?,?)",
                     (sid, at, "failed", str(e)))
        audit(conn, at, actor, "ingestion_failed", "source", sid, error=str(e))
        conn.commit()
        return {"status": "failed", "error": str(e)}

    run = conn.execute("INSERT INTO ingestion_run (source_id, fetched_at, status) VALUES (?,?,?)",
                       (sid, fetched_at, "running")).lastrowid
    stats = {"seen": 0, "new": 0, "changed": 0, "withdrawn": 0}
    seen_ids = set()
    for rec in records:
        stats["seen"] += 1
        seen_ids.add(rec["source_listing_id"])
        outcome = _upsert(conn, sid, rec, fetched_at)
        if outcome in ("new", "changed"):
            stats[outcome] += 1

    if full_snapshot:
        for row in conn.execute("SELECT id, source_listing_id FROM listing WHERE source_id=? AND status='active'",
                                (sid,)).fetchall():
            if row["source_listing_id"] not in seen_ids:
                conn.execute("UPDATE listing SET status='withdrawn' WHERE id=?", (row["id"],))
                conn.execute("INSERT INTO listing_event (listing_id, at, kind, old_value, new_value) "
                             "VALUES (?,?,?,?,?)", (row["id"], fetched_at, "status_change", "active", "withdrawn"))
                stats["withdrawn"] += 1

    conn.execute("UPDATE ingestion_run SET status='ok', n_seen=?, n_new=?, n_changed=?, n_withdrawn=? WHERE id=?",
                 (stats["seen"], stats["new"], stats["changed"], stats["withdrawn"], run))
    audit(conn, fetched_at, actor, "ingestion_ok", "source", sid, **stats)
    conn.commit()
    return {"status": "ok", **stats}


def _upsert(conn, sid: int, rec: dict, fetched_at: str) -> str:
    raw = {k: v for k, v in rec.items()}
    chash = stable_hash(raw)
    row = conn.execute("SELECT * FROM listing WHERE source_id=? AND source_listing_id=?",
                       (sid, rec["source_listing_id"])).fetchone()
    values = {k: rec.get(k) for k in FIELDS}
    day = fetched_at[:10]

    if row is None:
        wid = conn.execute("INSERT INTO watch (created_at) VALUES (?)", (fetched_at,)).lastrowid
        cols = ", ".join(FIELDS)
        lid = conn.execute(
            f"INSERT INTO listing (source_id, source_listing_id, raw_json, content_hash, first_seen_at, last_seen_at,"
            f" origin_watch_id, watch_id, {cols}) VALUES (?,?,?,?,?,?,?,?,{','.join('?' * len(FIELDS))})",
            (sid, rec["source_listing_id"], json.dumps(raw, sort_keys=True), chash, fetched_at, fetched_at,
             wid, wid, *values.values()),
        ).lastrowid
        conn.execute("INSERT INTO listing_event (listing_id, at, kind, new_value) VALUES (?,?,?,?)",
                     (lid, fetched_at, "created", values["status"]))
        if values["ask_amount"] is not None and values["status"] == "active":
            _observe(conn, lid, "ask", day, fetched_at, values["ask_amount"], values["ask_currency"])
        _record_sale(conn, lid, rec, fetched_at)
        _record_claims(conn, sid, lid, rec, fetched_at)
        rematch(conn, lid, fetched_at, actor="ingest")
        return "new"

    if row["content_hash"] == chash:
        conn.execute("UPDATE listing SET last_seen_at=? WHERE id=?", (fetched_at, row["id"]))
        return "unchanged"

    lid = row["id"]
    if values["ask_amount"] != row["ask_amount"] and values["ask_amount"] is not None:
        conn.execute("INSERT INTO listing_event (listing_id, at, kind, old_value, new_value) VALUES (?,?,?,?,?)",
                     (lid, fetched_at, "price_change", f"{row['ask_amount']} {row['ask_currency']}",
                      f"{values['ask_amount']} {values['ask_currency']}"))
        if values["status"] == "active":
            _observe(conn, lid, "ask", day, fetched_at, values["ask_amount"], values["ask_currency"])
    if values["status"] != row["status"]:
        conn.execute("INSERT INTO listing_event (listing_id, at, kind, old_value, new_value) VALUES (?,?,?,?,?)",
                     (lid, fetched_at, "status_change", row["status"], values["status"]))
    sets = ", ".join(f"{k}=?" for k in FIELDS)
    conn.execute(f"UPDATE listing SET {sets}, raw_json=?, content_hash=?, last_seen_at=? WHERE id=?",
                 (*values.values(), json.dumps(raw, sort_keys=True), chash, fetched_at, lid))
    _record_sale(conn, lid, rec, fetched_at)
    _record_claims(conn, sid, lid, rec, fetched_at)
    rematch(conn, lid, fetched_at, actor="ingest")
    return "changed"


def _observe(conn, lid, kind, on, known_at, amount, currency, premium=None, low=None, high=None):
    conn.execute(
        "INSERT OR IGNORE INTO market_observation (listing_id, kind, observed_on, known_at, amount, currency,"
        " buyer_premium_pct, low_estimate, high_estimate) VALUES (?,?,?,?,?,?,?,?,?)",
        (lid, kind, on, known_at, amount, currency, premium, low, high))


def _record_sale(conn, lid, rec, fetched_at):
    s = rec.get("sale")
    if s:
        _observe(conn, lid, s["kind"], s["on"], fetched_at, s.get("amount"), s.get("currency"),
                 s.get("buyer_premium_pct"), s.get("low_estimate"), s.get("high_estimate"))


def _record_claims(conn, sid, lid, rec, fetched_at):
    for field, value in (rec.get("claims") or {}).items():
        exists = conn.execute("SELECT 1 FROM claim WHERE entity_type='listing' AND entity_id=? AND field=? AND value=?",
                              (lid, field, value)).fetchone()
        if exists:
            continue
        ev = conn.execute("INSERT INTO evidence (source_id, kind, url, source_record_id, captured_at) VALUES (?,?,?,?,?)",
                          (sid, "listing", rec.get("url"), rec["source_listing_id"], fetched_at)).lastrowid
        conn.execute("INSERT INTO claim (entity_type, entity_id, field, value, evidence_id, observed_at, confidence,"
                     " status) VALUES (?,?,?,?,?,?,?,?)", ("listing", lid, field, value, ev, fetched_at, "low", "pending"))


def rematch(conn, lid: int, at: str, actor: str) -> identity.Match:
    row = conn.execute("SELECT * FROM listing WHERE id=?", (lid,)).fetchone()
    m = identity.resolve(conn, ref_text=row["ref_text"], title=row["title"], dial=row["dial_text"],
                         bracelet=row["bracelet_text"], bezel=row["bezel_text"])
    before = (row["match_entity_type"], row["match_entity_id"], row["match_level"])
    conn.execute(
        "UPDATE listing SET match_entity_type=?, match_entity_id=?, match_level=?, match_confidence=?,"
        " match_status=?, match_notes=? WHERE id=?",
        (m.entity_type, m.entity_id, m.level, m.confidence, m.status, "; ".join(m.notes), lid))
    after = (m.entity_type, m.entity_id, m.level)
    if before != after and before[2] is not None:
        conn.execute("INSERT INTO listing_event (listing_id, at, kind, old_value, new_value) VALUES (?,?,?,?,?)",
                     (lid, at, "identity_change", json.dumps(before), json.dumps(after)))
        audit(conn, at, actor, "identity_changed", "listing", lid, before=before, after=after, notes=m.notes)
    return m


# --------------------------------------------------------------------------- source health

def source_health(conn, as_of: str) -> list[dict]:
    now = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
    out = []
    for s in conn.execute("SELECT * FROM source WHERE kind IN ('dealer_feed','marketplace','auction_house')"):
        last_ok = conn.execute("SELECT * FROM ingestion_run WHERE source_id=? AND status='ok' "
                               "ORDER BY fetched_at DESC LIMIT 1", (s["id"],)).fetchone()
        last = conn.execute("SELECT * FROM ingestion_run WHERE source_id=? ORDER BY id DESC LIMIT 1",
                            (s["id"],)).fetchone()
        age_h = None
        if last_ok:
            age_h = (now - datetime.fromisoformat(last_ok["fetched_at"].replace("Z", "+00:00"))) / timedelta(hours=1)
        stale = age_h is None or age_h > s["freshness_target_hours"]
        state = "stale" if stale else ("degraded" if last and last["status"] == "failed" else "healthy")
        out.append({"key": s["key"], "name": s["name"], "target_h": s["freshness_target_hours"],
                    "age_h": age_h, "state": state, "stale": stale,
                    "last_error": last["error"] if last and last["status"] == "failed" else None})
    return out


def stale_sources(conn, as_of: str) -> set[int]:
    keys = {h["key"] for h in source_health(conn, as_of) if h["stale"]}
    return {source_id(conn, k) for k in keys}
