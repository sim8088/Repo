"""Comparable-sales valuation, methodology v1.

Every candidate observation gets a decision and a reason. Only confirmed transactions can set a
value; asking prices are reported beside it, never inside it.

Order of evaluation for a configuration page (e.g. 126334-0021):
  1. exact level: observations whose listing resolved to this configuration.
     >= min_exact usable comps -> status "ok".
  2. fallback level: every observation resolved to the same base reference (126334, any dial or
     bracelet). >= min_fallback usable comps -> status "fallback", labelled as such everywhere.
  3. otherwise -> status "insufficient". No number is produced.
A base reference with a suffix (126610LV) has no wider fallback: widening to "126610" would pool
the Starbucks with the 126610LN, which is exactly the merge the product must never make.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from .db import base_reference_of, entity_label, stable_hash

METHODOLOGY_V1 = {
    "window_days": 365,
    "min_exact": 5,
    "min_fallback": 8,
    "half_life_days": 180,
    "range_percentiles": [20, 80],
    "fx_max_gap_days": 5,
    "dup_window_days": 3,
    "dup_price_tolerance": 0.01,
    "excluded_conditions": ["fair", "poor"],
}

SALE_KINDS = ("sale", "auction_hammer", "unsold")


def condition_grade(text: str | None) -> str:
    t = (text or "").lower()
    for grade, words in (("unworn", ("unworn", "new", "stickers")), ("poor", ("poor", "damaged")),
                         ("fair", ("fair", "heavily polished", "heavy wear")),
                         ("very good", ("very good",)), ("excellent", ("excellent", "mint")),
                         ("good", ("good",))):
        if any(w in t for w in words):
            return grade
    return "unknown"


def fx_to_usd(conn, amount: float, currency: str, on: str, max_gap_days: int):
    """Return (usd, rate, rate_date) using the latest rate on or before `on`, or None if too old/missing."""
    if currency == "USD":
        return amount, 1.0, on
    r = conn.execute("SELECT on_date, usd_per_unit FROM fx_rate WHERE currency=? AND on_date<=? "
                     "ORDER BY on_date DESC LIMIT 1", (currency, on)).fetchone()
    if r is None or (date.fromisoformat(on) - date.fromisoformat(r["on_date"])).days > max_gap_days:
        return None
    return amount * r["usd_per_unit"], r["usd_per_unit"], r["on_date"]


@dataclass
class Comp:
    obs_id: int
    listing_id: int
    source: str
    source_listing_id: str
    watch_id: int
    kind: str
    observed_on: str
    amount: float | None
    currency: str | None
    buyer_premium_pct: float | None
    identity: str
    condition: str
    box_papers: str
    used: bool = False
    reason: str = ""
    usd: float | None = None
    fx_rate: float | None = None
    fx_date: str | None = None
    basis: str = ""
    weight: float = 0.0
    similarity: str = ""


@dataclass
class Valuation:
    entity_type: str
    entity_id: int
    label: str
    as_of: str
    methodology: str
    status: str
    level: str | None
    point_usd: float | None
    low_usd: float | None
    high_usd: float | None
    n_used: int
    explanation: list[str]
    exact: list[Comp]
    fallback: list[Comp] = field(default_factory=list)
    asks: list[dict] = field(default_factory=list)
    liquidity: dict = field(default_factory=dict)
    inputs_hash: str = ""
    valuation_id: int | None = None

    @property
    def used(self) -> list[Comp]:
        return [c for c in (self.fallback if self.status == "fallback" else self.exact) if c.used]


def params_for(conn, version: str) -> dict:
    r = conn.execute("SELECT params_json FROM methodology WHERE version=?", (version,)).fetchone()
    if r is None:
        raise KeyError(f"unknown methodology {version}")
    return json.loads(r["params_json"])


def _pool(conn, base_id: int):
    """Sale-like observations from the same collection, plus unresolved listings, so the page can show
    near-miss comps (other suffixes, other configurations, unresolved identities) and why they were refused."""
    coll = conn.execute("SELECT g.collection_id FROM base_reference b JOIN generation g ON g.id=b.generation_id "
                        "WHERE b.id=?", (base_id,)).fetchone()["collection_id"]
    return conn.execute(
        f"""SELECT o.*, l.source_listing_id, l.watch_id, l.match_entity_type, l.match_entity_id, l.match_level,
                   l.match_status, l.match_notes, l.condition, l.box, l.papers, l.provenance_flag,
                   l.original_flag, s.key AS source_key, s.tier
            FROM market_observation o JOIN listing l ON l.id=o.listing_id JOIN source s ON s.id=l.source_id
            WHERE o.kind IN ({','.join('?' * len(SALE_KINDS))})
              AND (l.match_level='unresolved' OR COALESCE(
                    (SELECT g.collection_id FROM base_reference b JOIN generation g ON g.id=b.generation_id
                     WHERE b.id = CASE l.match_entity_type WHEN 'base_reference' THEN l.match_entity_id
                       ELSE (SELECT base_reference_id FROM configuration WHERE id=l.match_entity_id) END), -1) = ?)
            ORDER BY s.tier, o.observed_on, o.id""",
        (*SALE_KINDS, coll)).fetchall()


def evaluate(conn, level: str, target_id: int, base_id: int, as_of: str, p: dict,
             point_in_time: bool = False) -> list[Comp]:
    as_of_d = date.fromisoformat(as_of[:10])
    window_start = as_of_d - timedelta(days=p["window_days"])
    out: list[Comp] = []
    kept: list[Comp] = []
    for r in _pool(conn, base_id):
        c = Comp(obs_id=r["id"], listing_id=r["listing_id"], source=r["source_key"],
                 source_listing_id=r["source_listing_id"], watch_id=r["watch_id"], kind=r["kind"],
                 observed_on=r["observed_on"], amount=r["amount"], currency=r["currency"],
                 buyer_premium_pct=r["buyer_premium_pct"],
                 identity=entity_label(conn, r["match_entity_type"], r["match_entity_id"]),
                 condition=r["condition"] or "not stated",
                 box_papers=("box" if r["box"] else "no box") + ", " + ("papers" if r["papers"] else "no papers"))
        out.append(c)
        obs_base = base_reference_of(conn, r["match_entity_type"], r["match_entity_id"])
        c.similarity = ("exact configuration" if r["match_entity_type"] == "configuration"
                        and level == "configuration" and r["match_entity_id"] == target_id
                        else "same base reference" if obs_base == base_id else "different identity")

        if r["match_status"] == "needs_review":
            c.reason = f"identity under review: {r['match_notes']}"
            continue
        if r["match_level"] == "unresolved":
            c.reason = f"identity unresolved: {r['match_notes']}"
            continue
        if obs_base != base_id:
            c.reason = f"different reference ({c.identity}); markets are never pooled across references"
            continue
        if level == "configuration":
            if r["match_entity_type"] == "base_reference":
                c.reason = f"identity only established to the base reference ({r['match_notes']})"
                continue
            if r["match_entity_id"] != target_id:
                c.reason = f"different factory configuration ({c.identity})"
                continue
        if r["observed_on"] > as_of[:10]:
            c.reason = "after the valuation date"
            continue
        if point_in_time and r["known_at"][:10] > as_of[:10]:
            c.reason = "not yet known to Crown Index on the valuation date"
            continue
        if r["kind"] == "unsold":
            c.reason = "unsold lot: no transaction (counted only as a liquidity signal)"
            continue
        if date.fromisoformat(r["observed_on"]) < window_start:
            c.reason = f"older than the {p['window_days']}-day window"
            continue
        if r["original_flag"]:
            c.reason = f"not original factory configuration: {r['original_flag']}"
            continue
        if r["provenance_flag"]:
            c.reason = f"unusual provenance, valued separately: {r['provenance_flag']}"
            continue
        grade = condition_grade(r["condition"])
        if grade in p["excluded_conditions"]:
            c.reason = f"condition below valuation standard ({grade})"
            continue
        if r["kind"] == "auction_hammer":
            if r["buyer_premium_pct"] is None:
                c.reason = "hammer price only; buyer's premium unknown, so the all-in price cannot be established"
                continue
            all_in = r["amount"] * (1 + r["buyer_premium_pct"] / 100)
            c.basis = f"hammer {r['amount']:,.0f} + {r['buyer_premium_pct']:g}% premium"
        else:
            all_in = r["amount"]
            c.basis = "reported sale price"
        fx = fx_to_usd(conn, all_in, r["currency"], r["observed_on"], p["fx_max_gap_days"])
        if fx is None:
            c.reason = (f"no {r['currency']} rate within {p['fx_max_gap_days']} days of {r['observed_on']}; "
                        "will not convert at a different date's rate")
            continue
        c.usd, c.fx_rate, c.fx_date = round(fx[0], 2), fx[1], fx[2]
        dup = next((k for k in kept if k.watch_id == r["watch_id"]
                    and abs((date.fromisoformat(k.observed_on) - date.fromisoformat(r["observed_on"])).days)
                    <= p["dup_window_days"]
                    and abs(k.usd - c.usd) / k.usd <= p["dup_price_tolerance"]), None)
        if dup:
            c.reason = (f"same transaction already counted (observation #{dup.obs_id} from {dup.source} "
                        f"{dup.source_listing_id}); listings were matched as one physical watch")
            continue
        age = (as_of_d - date.fromisoformat(r["observed_on"])).days
        c.weight = round(0.5 ** (age / p["half_life_days"]), 4)
        c.used = True
        c.reason = "used"
        kept.append(c)
    return out


def weighted_percentile(values: list[tuple[float, float]], pct: float) -> float:
    pts = sorted(values)
    total = sum(w for _, w in pts)
    target = pct / 100 * total
    acc = 0.0
    for v, w in pts:
        acc += w
        if acc >= target - 1e-9:
            return v
    return pts[-1][0]


def asks_for(conn, entity_type: str, entity_id: int, as_of: str, p: dict, stale: set[int]) -> list[dict]:
    if entity_type == "configuration":
        where, args = "l.match_entity_type='configuration' AND l.match_entity_id=?", (entity_id,)
    else:
        where = ("(l.match_entity_type='base_reference' AND l.match_entity_id=?) OR (l.match_entity_type="
                 "'configuration' AND l.match_entity_id IN (SELECT id FROM configuration WHERE base_reference_id=?))")
        args = (entity_id, entity_id)
    rows = conn.execute(
        f"SELECT l.*, s.key AS source_key FROM listing l JOIN source s ON s.id=l.source_id "
        f"WHERE l.status='active' AND ({where}) ORDER BY l.id", args).fetchall()
    out = []
    best_per_watch: dict[int, dict] = {}
    for r in rows:
        fx = fx_to_usd(conn, r["ask_amount"], r["ask_currency"], r["last_seen_at"][:10], p["fx_max_gap_days"])
        a = {"listing_id": r["id"], "source": r["source_key"], "source_listing_id": r["source_listing_id"],
             "watch_id": r["watch_id"], "ask": r["ask_amount"], "currency": r["ask_currency"],
             "usd": round(fx[0], 2) if fx else None, "seller": r["seller_name"], "verified": bool(r["seller_verified"]),
             "country": r["country"], "condition": r["condition"], "box": r["box"], "papers": r["papers"],
             "shipping_usd": r["shipping_usd"], "last_seen": r["last_seen_at"], "match_status": r["match_status"],
             "counted": False, "note": ""}
        if r["source_id"] in stale:
            a["note"] = "source feed is stale; price not current"
        elif r["match_status"] == "needs_review":
            a["note"] = "identity under review"
        elif fx is None:
            a["note"] = "no FX rate for the listing date"
        else:
            prev = best_per_watch.get(r["watch_id"])
            if prev is None or a["usd"] < prev["usd"]:
                if prev:
                    prev["counted"] = False
                    prev["note"] = f"same physical watch as {a['source']} {a['source_listing_id']}; counted once"
                a["counted"] = True
                best_per_watch[r["watch_id"]] = a
            else:
                a["note"] = f"same physical watch as {prev['source']} {prev['source_listing_id']}; counted once"
        out.append(a)
    return out


def liquidity(comps: list[Comp], as_of: str) -> dict:
    as_of_d = date.fromisoformat(as_of[:10])
    relevant = [c for c in comps if c.reason == "used" or c.kind == "unsold" and "unsold" in c.reason]
    sold = [c for c in comps if c.used]
    unsold = [c for c in comps if c.kind == "unsold" and c.reason.startswith("unsold")]
    auction_sold = [c for c in sold if c.kind == "auction_hammer"]
    in90 = [c for c in sold if (as_of_d - date.fromisoformat(c.observed_on)).days <= 90]
    return {
        "sales_365d": len(sold),
        "sales_90d": len(in90),
        "auction_sell_through": (f"{len(auction_sold)}/{len(auction_sold) + len(unsold)}"
                                 if auction_sold or unsold else "n/a"),
        "last_sale": max((c.observed_on for c in sold), default=None),
        "n_relevant": len(relevant),
    }


def value(conn, entity_type: str, entity_id: int, as_of: str, version: str = "v1", *,
          stale: set[int] | None = None, point_in_time: bool = False, store: bool = True) -> Valuation:
    p = params_for(conn, version)
    base_id = base_reference_of(conn, entity_type, entity_id)
    label = entity_label(conn, entity_type, entity_id)
    exact = evaluate(conn, entity_type, entity_id, base_id, as_of, p, point_in_time)
    used = [c for c in exact if c.used]
    explanation: list[str] = []
    fallback: list[Comp] = []
    status, level, chosen = "insufficient", None, []

    level_name = "this exact configuration" if entity_type == "configuration" else "this reference"
    if len(used) >= p["min_exact"]:
        status, level, chosen = "ok", entity_type, used
        explanation.append(f"{len(used)} usable confirmed sales of {level_name} in the last "
                           f"{p['window_days']} days (minimum {p['min_exact']}).")
    else:
        explanation.append(f"Only {len(used)} usable confirmed sale(s) of {level_name}; the methodology "
                           f"needs {p['min_exact']}.")
        if entity_type == "configuration":
            fallback = evaluate(conn, "base_reference", base_id, base_id, as_of, p, point_in_time)
            fb_used = [c for c in fallback if c.used]
            base_label = entity_label(conn, "base_reference", base_id)
            if len(fb_used) >= p["min_fallback"]:
                status, level, chosen = "fallback", "base_reference", fb_used
                explanation.append(f"Widened to the {base_label} family: {len(fb_used)} usable sales across "
                                   f"all dials and bracelets (minimum {p['min_fallback']}). This is a family "
                                   "estimate, not a price for this configuration.")
            else:
                explanation.append(f"The {base_label} family has {len(fb_used)} usable sales "
                                   f"(minimum {p['min_fallback']}).")
        else:
            siblings = conn.execute(
                "SELECT number||suffix AS r FROM base_reference WHERE number=(SELECT number FROM base_reference "
                "WHERE id=?) AND id<>?", (base_id, base_id)).fetchall()
            if siblings:
                explanation.append("No wider fallback: widening to the reference number would pool this "
                                   "market with " + ", ".join(s["r"] for s in siblings) + ".")
            else:
                explanation.append("No wider fallback is defined for a reference-level page.")

    point = low = high = None
    if chosen:
        vals = [(c.usd, c.weight) for c in chosen]
        point = round(weighted_percentile(vals, 50), -1)
        low = round(weighted_percentile(vals, p["range_percentiles"][0]), -1)
        high = round(weighted_percentile(vals, p["range_percentiles"][1]), -1)
        dates = sorted(c.observed_on for c in chosen)
        explanation.append(f"Recency-weighted median (half-life {p['half_life_days']} days) of all-in USD "
                           f"prices from {dates[0]} to {dates[-1]}; range is the weighted "
                           f"P{p['range_percentiles'][0]} to P{p['range_percentiles'][1]}.")
    else:
        explanation.append("Insufficient evidence: no value is published. Asking prices are shown for "
                           "context only.")

    v = Valuation(entity_type, entity_id, label, as_of, version, status, level, point, low, high, len(chosen),
                  explanation, exact, fallback,
                  asks_for(conn, entity_type, entity_id, as_of, p, stale or set()),
                  liquidity(fallback if status == "fallback" else exact, as_of))
    inputs = {"status": status, "level": level, "params": p,
              "comps": [(c.obs_id, c.usd, c.weight, c.fx_rate) for c in chosen]}
    v.inputs_hash = stable_hash(inputs)
    if store:
        v.valuation_id = conn.execute(
            "INSERT INTO valuation (entity_type, entity_id, methodology_version, as_of, status, level, point_usd,"
            " low_usd, high_usd, n_used, inputs_json, inputs_hash, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (entity_type, entity_id, version, as_of, status, level, point, low, high, len(chosen),
             json.dumps(inputs, sort_keys=True), v.inputs_hash, as_of)).lastrowid
        conn.commit()
    return v


def reproduce(conn, valuation_id: int) -> tuple[bool, Valuation]:
    """Recompute a stored valuation from its as-of date and methodology version and compare inputs."""
    r = conn.execute("SELECT * FROM valuation WHERE id=?", (valuation_id,)).fetchone()
    v = value(conn, r["entity_type"], r["entity_id"], r["as_of"], r["methodology_version"], store=False)
    return v.inputs_hash == r["inputs_hash"], v


def backtest(conn, entity_type: str, entity_id: int, as_of: str, version: str = "v1",
             point_in_time: bool = False) -> dict:
    """Value each sale used at `as_of` again, using only sales dated before it, and compare.

    point_in_time=False is an event-time backtest (it trusts observation dates). point_in_time=True
    also hides anything Crown Index had not ingested yet, which is the honest production setting.
    """
    final = value(conn, entity_type, entity_id, as_of, version, store=False)
    rows = []
    for c in sorted(final.used, key=lambda c: c.observed_on):
        day_before = (date.fromisoformat(c.observed_on) - timedelta(days=1)).isoformat()
        v = value(conn, entity_type, entity_id, day_before, version, point_in_time=point_in_time, store=False)
        err = None if v.point_usd is None else (v.point_usd - c.usd) / c.usd
        rows.append({"sale": c.source_listing_id, "on": c.observed_on, "actual_usd": c.usd, "status": v.status,
                     "predicted_usd": v.point_usd, "n_used": v.n_used, "error_pct": None if err is None else
                     round(err * 100, 1),
                     "in_range": None if v.point_usd is None else v.low_usd <= c.usd <= v.high_usd})
    scored = [r for r in rows if r["error_pct"] is not None]
    return {
        "rows": rows,
        "n": len(rows),
        "n_valued": len(scored),
        "mean_abs_error_pct": round(sum(abs(r["error_pct"]) for r in scored) / len(scored), 1) if scored else None,
        "range_hit_rate": (f"{sum(1 for r in scored if r['in_range'])}/{len(scored)}" if scored else "n/a"),
    }


def as_dict(v: Valuation) -> dict:
    return asdict(v)
