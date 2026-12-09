"""Query parsing, listing search and saved-search alerts.

"Wimbledon Oyster under $14k" -> dial=wimbledon, bracelet=oyster, budget <= 14,000 USD.
Typos within one or two letters are tolerated ("wimbeldon"), references can be partial or
formatted any way ("126334 0021", "M126334-0021"), and nicknames resolve to exactly one reference.
Results are one row per physical watch, so the same watch on two marketplaces appears once.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .db import base_reference_of, entity_label
from .identity import _nickname, vocabulary
from .normalize import extract_attributes, norm_text, parse_budget, parse_references
from .valuation import fx_to_usd


@dataclass
class Query:
    text: str
    budget_usd: float | None = None
    base_ids: set[int] = field(default_factory=set)
    config_id: int | None = None
    attrs: dict[str, str] = field(default_factory=dict)
    interpretation: list[str] = field(default_factory=list)


def parse(conn, text: str) -> Query:
    q = Query(text)
    q.budget_usd, rest = parse_budget(text)
    if q.budget_usd:
        q.interpretation.append(f"budget at most ${q.budget_usd:,.0f} (asking price converted to USD)")
    for tok in parse_references(rest):
        rows = conn.execute("SELECT * FROM base_reference WHERE number=? AND (?='' OR suffix=?)",
                            (tok.number, tok.suffix, tok.suffix)).fetchall()
        if not rows:
            rows = conn.execute("SELECT * FROM base_reference WHERE number LIKE ?", (tok.number + "%",)).fetchall()
        if len(rows) > 1:
            # "126610 green": a bare colour picks the suffix whose bezel has that colour, if exactly one does.
            words = set(norm_text(rest).split())
            narrowed = [r for r in rows if conn.execute(
                "SELECT 1 FROM configuration WHERE base_reference_id=? AND bezel IN ({})".format(
                    ",".join("?" * len(words))), (r["id"], *words)).fetchone()] if words else []
            if len(narrowed) == 1:
                q.interpretation.append(f"colour taken as bezel colour, which singles out "
                                        f"{narrowed[0]['number']}{narrowed[0]['suffix']}")
                rows = narrowed
        for r in rows:
            q.base_ids.add(r["id"])
            if tok.config_code:
                c = conn.execute("SELECT id FROM configuration WHERE base_reference_id=? AND config_code=?",
                                 (r["id"], tok.config_code)).fetchone()
                if c:
                    q.config_id = c["id"]
        if rows:
            q.interpretation.append("reference " + " or ".join(r["number"] + r["suffix"] for r in rows)
                                    + (f"-{tok.config_code}" if tok.config_code else ""))
    nick = _nickname(conn, norm_text(rest))
    if nick:
        q.base_ids = {nick["id"]} if not q.base_ids or nick["id"] in q.base_ids else q.base_ids
        q.interpretation.append(f"nickname {nick['_alias']!r} = {nick['display_name']} only")
    q.attrs, _ = extract_attributes(vocabulary(conn), title=rest)
    for k, v in q.attrs.items():
        q.interpretation.append(f"{k} = {v}")
    return q


def search(conn, text: str, *, stale: set[int] | None = None, fx_date: str = "2026-12-09") -> dict:
    q = parse(conn, text)
    if not (q.base_ids or q.attrs or q.config_id):
        return {"query": q, "results": [], "notes": ["no reference, nickname or attribute recognised"]}
    rows = conn.execute("SELECT l.*, s.key AS source_key FROM listing l JOIN source s ON s.id=l.source_id "
                        "WHERE l.status='active' AND l.match_level != 'unresolved'").fetchall()
    by_watch: dict[int, dict] = {}
    notes = []
    for r in rows:
        base = base_reference_of(conn, r["match_entity_type"], r["match_entity_id"])
        if q.base_ids and base not in q.base_ids:
            continue
        cfg = None
        if r["match_entity_type"] == "configuration":
            cfg = conn.execute("SELECT * FROM configuration WHERE id=?", (r["match_entity_id"],)).fetchone()
            if q.config_id and cfg["id"] != q.config_id:
                continue
        fit = "exact"
        for f in ("dial", "bracelet"):
            if f not in q.attrs:
                continue
            if cfg is not None:
                if cfg[f] != q.attrs[f]:
                    fit = None
                    break
            else:
                configs = conn.execute(f"SELECT {f} FROM configuration WHERE base_reference_id=?", (base,)).fetchall()
                if not any(c[f] == q.attrs[f] for c in configs):
                    fit = None
                    break
                fit = "possible"
        if fit is None:
            continue
        if q.config_id and cfg is None:
            fit = "possible"
        if r["match_status"] == "needs_review":
            notes.append(f"{r['source_key']} {r['source_listing_id']} hidden: identity under review")
            continue
        if stale and r["source_id"] in stale:
            notes.append(f"{r['source_key']} {r['source_listing_id']} hidden: source feed is stale")
            continue
        fx = fx_to_usd(conn, r["ask_amount"], r["ask_currency"], fx_date, 5)
        usd = round(fx[0]) if fx else None
        if q.budget_usd and (usd is None or usd > q.budget_usd):
            continue
        item = {"listing_id": r["id"], "source": r["source_key"], "source_listing_id": r["source_listing_id"],
                "identity": entity_label(conn, r["match_entity_type"], r["match_entity_id"]),
                "fit": fit, "ask": r["ask_amount"], "currency": r["ask_currency"], "usd": usd,
                "seller": r["seller_name"], "verified": bool(r["seller_verified"]), "country": r["country"],
                "watch_id": r["watch_id"], "match_notes": r["match_notes"]}
        w = by_watch.setdefault(r["watch_id"], {"watch_id": r["watch_id"], "listings": []})
        w["listings"].append(item)
    results = []
    for w in by_watch.values():
        w["listings"].sort(key=lambda i: (i["usd"] is None, i["usd"]))
        w["best"] = w["listings"][0]
        w["fit"] = "exact" if any(i["fit"] == "exact" for i in w["listings"]) else "possible"
        results.append(w)
    results.sort(key=lambda w: (w["fit"] != "exact", w["best"]["usd"] or 0))
    return {"query": q, "results": results, "notes": notes}


# --------------------------------------------------------------------------- alerts

def evaluate_alert(conn, alert: dict, *, valuations: dict, stale: set[int]) -> dict:
    """Two kinds: a query with a budget, or "a verified listing N% below comparable sales"."""
    fired, suppressed = [], []
    if "query" in alert:
        res = search(conn, alert["query"], stale=stale)
        for w in res["results"]:
            best = w["best"]
            if w["fit"] != "exact":
                suppressed.append({"watch_id": w["watch_id"], "listing": best,
                                   "why": "possible match only: " + (best["match_notes"] or "configuration not established")})
                continue
            also = [f"{i['source']} {i['source_listing_id']}" for i in w["listings"][1:]]
            fired.append({"watch_id": w["watch_id"], "listing": best,
                          "why": f"{best['identity']} asking ${best['usd']:,.0f} "
                                 f"({best['ask']:,.0f} {best['currency']}) is under ${res['query'].budget_usd:,.0f}"
                                 + (f"; same watch also listed as {', '.join(also)} (one alert)" if also else "")})
        return {"alert": alert, "fired": fired, "suppressed": suppressed + [{"why": n} for n in res["notes"]]}

    v = valuations[alert["entity_slug"]]
    if v.status != "ok":
        return {"alert": alert, "fired": [], "suppressed": [{"why": f"no exact valuation ({v.status}); "
                                                                     "a comps alert needs exact comps"}]}
    threshold = v.point_usd * (1 - alert["below_comps_pct"] / 100)
    for a in v.asks:
        if not a["counted"]:
            continue
        gap = (v.point_usd - a["usd"]) / v.point_usd * 100
        line = (f"{a['source']} {a['source_listing_id']} asks ${a['usd']:,.0f}, {gap:.1f}% below the "
                f"${v.point_usd:,.0f} comp value ({v.n_used} sales, methodology {v.methodology})")
        if a["usd"] > threshold:
            continue
        if alert.get("verified_only") and not a["verified"]:
            suppressed.append({"listing": a, "why": line + "; seller not verified"})
            continue
        fired.append({"listing": a, "why": line})
    return {"alert": alert, "fired": fired, "suppressed": suppressed}
