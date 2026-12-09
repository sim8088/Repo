"""Static HTML for the work sample: overview, watch pages, deduplication review."""

from __future__ import annotations

import json
from datetime import date
from html import escape
from pathlib import Path

from . import calc, search, valuation
from .db import entity_label
from .pipeline import AS_OF, PAGES, SAVED_SEARCHES, SEARCH_EXAMPLES, entity

CSS = """
/* VOICE  quiet, editorial luxury: few hues, fine rules, generous air
   IDEA   a maison catalogue: each reference opens on a dark full-bleed plate, then calm reading
   PICTURE the dark hero plate with the reference name set large and the value as its caption
   COLOUR  white and warm stone, near-black plates, one oxblood accent; status colours kept muted
   TYPE    Cormorant Garamond for display, Figtree for text; four sizes
   LAYOUT  centred wordmark and nav, full-bleed hero, 1180px reading column */
:root{color-scheme:light;--ink:#141414;--muted:#6b6862;--line:#e4e0d8;--paper:#fff;--stone:#f5f2ec;--plate:#111110;
--plate-ink:#f3efe6;--accent:#7a1f2b;--ok:#2d5e45;--okbg:#e9f1ec;--warn:#7d5a12;--warnbg:#f7efdd;--bad:#8a2a2a;
--badbg:#f6e7e5;--info:#2e4a63;--infobg:#e8eef3}
*{box-sizing:border-box;min-width:0}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.6 Figtree,-apple-system,"Segoe UI",Roboto,
Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums;overflow-x:clip}
a{color:var(--accent);text-underline-offset:3px;text-decoration-thickness:1px}
a:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
header.top{background:#fff;border-bottom:1px solid var(--line);padding:22px 16px 0;text-align:center}
header.top .brand{font-family:"Cormorant Garamond",Georgia,serif;font-size:30px;font-weight:500;letter-spacing:.12em;
color:var(--ink);text-decoration:none}
header.top nav{display:flex;justify-content:center;flex-wrap:wrap;gap:4px 28px;padding:14px 0 12px}
header.top nav a{color:var(--ink);text-decoration:none;font-size:14px;padding:6px 0;border-bottom:1px solid transparent}
header.top nav a:hover{border-bottom-color:var(--ink)}
.sample{background:var(--stone);color:var(--muted);padding:9px max(5vw,16px);font-size:13px;text-align:center}
main{max-width:1180px;margin:0 auto;padding:0 max(4vw,16px) 64px}
h1,h2,h3{font-family:"Cormorant Garamond",Georgia,serif;font-weight:500;line-height:1.08;text-wrap:balance}
h1{font-size:clamp(34px,5vw,52px);margin:8px 0 10px}
h2{font-size:clamp(26px,3vw,34px);margin:64px 0 16px;padding-top:28px;border-top:1px solid var(--line)}
h3{font-size:22px;margin:32px 0 10px}
.hero{margin-inline:calc(50% - 50vw);background:var(--plate);color:var(--plate-ink);
padding:clamp(40px,7vw,96px) max(5vw,16px) clamp(36px,5vw,64px);text-align:center;
background-image:radial-gradient(ellipse 70% 90% at 50% 0%,#2a2824 0%,transparent 70%)}
.hero h1{color:#fff;max-width:900px;margin-inline:auto}.hero p{max-width:720px;margin:8px auto 0;color:#cfc9bc}
.hero .crumbs,.hero .crumbs a{color:#a9a395}.hero code{background:#26241f;color:#e9e4d8}
.hero .figure{font-family:"Cormorant Garamond",Georgia,serif;font-size:clamp(40px,6vw,64px);color:#fff;margin-top:18px;line-height:1}
.hero .caption{color:#b9b3a6;font-size:14px;margin-top:8px}
.hero .badge{margin-top:12px}
.hero a{color:#e9dcc6}
.crumbs{color:var(--muted);font-size:13px}.crumbs a{color:var(--muted)}
.muted{color:var(--muted)}.small{font-size:13px}
.grid{display:grid;gap:20px;grid-template-columns:repeat(auto-fit,minmax(min(260px,100%),1fr))}
.card{background:var(--stone);border:0;border-radius:0;padding:22px 24px}
.kpi .v{font-size:30px;font-family:"Cormorant Garamond",Georgia,serif;line-height:1.1}
.kpi .l{color:var(--muted);font-size:13px}
.badge{display:inline-block;padding:2px 10px;border-radius:2px;font-size:12px;font-weight:600;white-space:nowrap;border:1px solid currentColor}
.b-ok{background:var(--okbg);color:var(--ok)}.b-warn{background:var(--warnbg);color:var(--warn)}
.b-bad{background:var(--badbg);color:var(--bad)}.b-info{background:var(--infobg);color:var(--info)}.b-mute{background:#f1f0ed;color:#5d5a55}
.tablewrap{overflow-x:auto;border-top:1px solid var(--ink);background:#fff}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{padding:10px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-weight:600;font-size:13px;color:var(--muted);background:#fff}
td.n,th.n{text-align:right;white-space:nowrap}tr.used td{background:#f7faf8}tr.rej td{color:#55524d}
.value{font-family:"Cormorant Garamond",Georgia,serif;font-size:46px;line-height:1.05;margin-top:6px}.range{color:var(--muted)}
.explain{padding-left:20px}.explain li{margin:4px 0}
details{margin:14px 0}summary{cursor:pointer;color:var(--accent);font-weight:600;padding:8px 0}
.tiles{display:grid;gap:16px;grid-template-columns:repeat(auto-fill,minmax(min(220px,100%),1fr))}
.tile{background:linear-gradient(160deg,#f7f4ee,#ebe6dc);padding:18px;min-height:150px;font-size:13px}
.tile .k{font-size:12px;color:var(--muted);margin-bottom:4px}
code{background:var(--stone);padding:1px 5px;font-size:12.5px;overflow-wrap:anywhere}
blockquote{margin:12px 0;padding:4px 0 4px 18px;border-left:2px solid var(--accent);font-family:"Cormorant Garamond",Georgia,serif;font-size:22px}
.chart{background:#fff;border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:12px 0;margin-top:20px}
.legend span{margin-right:16px;font-size:12px;color:var(--muted)}
ul.plain{list-style:none;padding:0;margin:0}ul.plain li{padding:9px 0;border-bottom:1px solid var(--line)}
h1,h2,h3,.value,.kpi .v,.hero .figure,blockquote{font-variant-numeric:lining-nums tabular-nums}
@media (max-width:600px){header.top .brand{font-size:24px}header.top nav{gap:2px 18px}.value{font-size:38px}table{font-size:13px}}
"""

STATUS = {"ok": ("Valued from exact comps", "b-ok"), "fallback": ("Family fallback estimate", "b-warn"),
          "insufficient": ("Insufficient evidence", "b-bad")}


def e(x) -> str:
    return escape("" if x is None else str(x))


def usd(x) -> str:
    return "—" if x is None else f"${x:,.0f}"


def money(amount, cur) -> str:
    return "—" if amount is None else f"{amount:,.0f} {e(cur)}"


def page(title: str, body: str, depth: int = 0) -> str:
    up = "../" * depth
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} · Crown Index</title>
<meta name="claude:search" content="Crown Index work sample: a luxury watch research site with watch reference pages, comparable-sales tables that show which sales were used or rejected and why, a sourcing comparison of listings, search examples, alerts and deduplication decisions. Styled like a market research terminal. Sample data is fictitious.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:wght@500;600&family=Figtree:wght@400;600&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body>
<header class="top"><a class="brand" href="{up}index.html">CROWN INDEX</a>
<nav><a href="{up}index.html">Overview</a><a href="{up}ref/126334-0021.html">126334-0021</a>
<a href="{up}ref/126334-0022.html">126334-0022</a><a href="{up}ref/126610LV.html">126610LV</a>
<a href="{up}ref/126334.html">Datejust 41 family</a><a href="{up}dedup.html">Deduplication</a></nav></header>
<div class="sample" role="note"><strong>Work sample.</strong> Dealers, marketplace, auction house, listings, prices and
exchange rates are fictitious and exist only to exercise the method. Reference numbers are real; their specifications
are unverified until checked against captured manufacturer material.</div>
<main>{body}</main></body></html>"""


def table(headers: list[str], rows: list[str], numeric: set[int] = frozenset()) -> str:
    th = "".join(f'<th scope="col"{" class=n" if i in numeric else ""}>{h}</th>' for i, h in enumerate(headers))
    return f'<div class="tablewrap"><table><thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def tr(cells: list, numeric: set[int] = frozenset(), cls: str = "") -> str:
    tds = "".join(f'<td{" class=n" if i in numeric else ""}>{c}</td>' for i, c in enumerate(cells))
    return f'<tr class="{cls}">{tds}</tr>'


# --------------------------------------------------------------------------- chart

def chart(v: valuation.Valuation, as_of: str) -> str:
    comps = v.fallback if v.status == "fallback" else v.exact
    pts = [c for c in comps if c.usd and c.similarity != "different identity"]
    asks = [a for a in v.asks if a["usd"]]
    vals = [c.usd for c in pts] + [a["usd"] for a in asks] + [x for x in (v.low_usd, v.high_usd) if x]
    if not vals:
        return '<p class="muted">No priced observations to chart.</p>'
    end = date.fromisoformat(as_of[:10])
    start = date(end.year - 1, end.month, end.day)
    lo, hi = min(vals) * 0.97, max(vals) * 1.03
    W, H, L, R, T, B = 760, 240, 64, 16, 14, 30

    def x(d):
        d = max(date.fromisoformat(d), start)
        return L + (d - start).days / max((end - start).days, 1) * (W - L - R)

    def y(val):
        return T + (hi - val) / (hi - lo) * (H - T - B)

    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="Sales and asking prices over the last '
           f'12 months for {e(v.label)}">']
    for k in range(5):
        val = lo + (hi - lo) * k / 4
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{y(val):.1f}" y2="{y(val):.1f}" stroke="#eee"/>'
                   f'<text x="{L - 6}" y="{y(val) + 4:.1f}" font-size="11" text-anchor="end" fill="#777">'
                   f'${val / 1000:,.1f}k</text>')
    for m in range(0, 13, 3):
        mm = (start.month - 1 + m) % 12 + 1
        yy = start.year + (start.month - 1 + m) // 12
        d = date(yy, mm, 1)
        if start <= d <= end:
            out.append(f'<text x="{x(d.isoformat()):.1f}" y="{H - 8}" font-size="11" text-anchor="middle" '
                       f'fill="#777">{d.strftime("%b %Y")}</text>')
    if v.low_usd:
        out.append(f'<rect x="{L}" width="{W - L - R}" y="{y(v.high_usd):.1f}" height="{max(y(v.low_usd) - y(v.high_usd), 2):.1f}" '
                   f'fill="{"#e6f2ea" if v.status == "ok" else "#fbf0d9"}"/>'
                   f'<line x1="{L}" x2="{W - R}" y1="{y(v.point_usd):.1f}" y2="{y(v.point_usd):.1f}" '
                   f'stroke="#1f6b46" stroke-dasharray="4 3"/>')
    for c in pts:
        title = f"{c.source} {c.source_listing_id} {c.observed_on} {usd(c.usd)}: {c.reason}"
        if c.used:
            out.append(f'<circle cx="{x(c.observed_on):.1f}" cy="{y(c.usd):.1f}" r="5" fill="#1f4d3a">'
                       f'<title>{e(title)}</title></circle>')
        else:
            out.append(f'<circle cx="{x(c.observed_on):.1f}" cy="{y(c.usd):.1f}" r="5" fill="#fff" stroke="#9b2c2c" '
                       f'stroke-width="1.5"><title>{e(title)}</title></circle>')
    for a in asks:
        cx, cy = x(a["last_seen"][:10]), y(a["usd"])
        out.append(f'<path d="M{cx - 6:.1f},{cy + 5:.1f} L{cx + 6:.1f},{cy + 5:.1f} L{cx:.1f},{cy - 6:.1f}Z" '
                   f'fill="#c28a1c" opacity=".85"><title>{e(a["source"])} {e(a["source_listing_id"])} asking '
                   f'{usd(a["usd"])}</title></path>')
    out.append("</svg>")
    legend = ('<div class="legend"><span>● confirmed sale used</span><span>○ sale rejected (hover for reason)</span>'
              '<span>▲ current asking price</span><span>▭ value range</span></div>')
    return f'<div class="chart">{"".join(out)}{legend}</div>'


# --------------------------------------------------------------------------- sections

def comps_table(comps: list[valuation.Comp], show_identity_rejects: bool = True) -> str:
    rows = []
    shown = [c for c in comps if show_identity_rejects or c.similarity != "different identity"]
    for c in sorted(shown, key=lambda c: (not c.used, c.similarity == "different identity", c.observed_on), reverse=False):
        decision = ('<span class="badge b-ok">used</span>' if c.used else '<span class="badge b-bad">rejected</span>')
        fx = "" if c.fx_rate in (None, 1.0) else f"<br><span class='muted small'>@ {c.fx_rate} ({e(c.fx_date)})</span>"
        rows.append(tr([
            e(c.observed_on), f"{e(c.source)}<br><span class='muted small'>{e(c.source_listing_id)}</span>",
            e(c.kind.replace("_", " ")), money(c.amount, c.currency) + (
                f"<br><span class='muted small'>+{c.buyer_premium_pct:g}% premium</span>" if c.buyer_premium_pct else ""),
            usd(c.usd) + fx, e(c.similarity), f"{e(c.condition)}<br><span class='muted small'>{e(c.box_papers)}</span>",
            decision, e(c.reason) if not c.used else f"weight {c.weight:.2f}<br><span class='muted small'>{e(c.basis)}</span>",
        ], numeric={3, 4}, cls="used" if c.used else "rej"))
    return table(["Date", "Source", "Type", "Original", "All-in USD", "Match", "Condition", "Decision", "Why"],
                 rows, numeric={3, 4})


def valuation_card(v: valuation.Valuation) -> str:
    label, cls = STATUS[v.status]
    counted = [a for a in v.asks if a["counted"]]
    med_ask = sorted(a["usd"] for a in counted)[len(counted) // 2] if counted else None
    if v.point_usd:
        head = (f'<div class="value">{usd(v.point_usd)}</div><div class="range">Supported range {usd(v.low_usd)} – '
                f'{usd(v.high_usd)}</div>')
        if v.status == "fallback":
            head += (f'<p><span class="badge b-warn">Fallback</span> This number describes the whole '
                     f'{e(entity_label_from(v))} family, not this configuration.</p>')
    else:
        head = '<div class="value">No value published</div><div class="range">The evidence fails the methodology.</div>'
    lq = v.liquidity
    return f"""<div class="grid">
<div class="card"><span class="badge {cls}">{label}</span>{head}
<p class="small muted">Methodology {e(v.methodology)} · as of {e(v.as_of[:10])} · {v.n_used} sales used ·
inputs <code>{e(v.inputs_hash[:12])}</code></p></div>
<div class="card"><div class="kpi"><div class="l">Asking prices (deduplicated)</div><div class="v">{usd(med_ask)}</div></div>
<p class="small muted">{len(counted)} physical watch(es) offered{'' if not (med_ask and v.point_usd) else
    f' · median ask {((med_ask / v.point_usd) - 1) * 100:+.1f}% vs value'}. Asks never enter the value.</p></div>
<div class="card"><div class="kpi"><div class="l">Liquidity</div><div class="v">{lq.get('sales_365d', 0)} sales / 12 mo</div></div>
<p class="small muted">{lq.get('sales_90d', 0)} in the last 90 days · auction sell-through {e(lq.get('auction_sell_through'))}
· last sale {e(lq.get('last_sale') or '—')}</p></div></div>
<ul class="explain">{''.join(f'<li>{e(x)}</li>' for x in v.explanation)}</ul>"""


def entity_label_from(v):
    return "base reference" if v.level == "base_reference" else "reference"


def sourcing_table(conn, v: valuation.Valuation) -> str:
    if not v.asks:
        return '<p class="muted">No active listings for this identity.</p>'
    rows = []
    for a in v.asks:
        landed = (a["usd"] or 0) + (a["shipping_usd"] or 0) if a["usd"] else None
        vs = (f"{(a['usd'] / v.point_usd - 1) * 100:+.1f}%" if a["usd"] and v.point_usd and v.status == "ok" else "—")
        status = ('<span class="badge b-ok">counted</span>' if a["counted"]
                  else f'<span class="badge b-mute">not counted</span>')
        ev = conn.execute("SELECT at, kind, old_value, new_value FROM listing_event WHERE listing_id=? AND "
                          "kind='price_change' ORDER BY at", (a["listing_id"],)).fetchall()
        hist = "".join(f"<br><span class='muted small'>{e(x['at'][:10])}: {e(x['old_value'])} → {e(x['new_value'])}</span>"
                       for x in ev)
        rows.append(tr([
            f"{e(a['source'])}<br><span class='muted small'>{e(a['source_listing_id'])}</span>",
            e(a["seller"]) + (' <span class="badge b-info">verified</span>' if a["verified"] else ""),
            e(a["country"]), e(a["condition"]),
            ("Box" if a["box"] else "No box") + " · " + ("papers" if a["papers"] else "no papers"),
            money(a["ask"], a["currency"]) + hist, usd(a["usd"]), usd(a["shipping_usd"]), usd(landed), vs,
            e(a["last_seen"][:16].replace("T", " ")), status + (f"<br><span class='muted small'>{e(a['note'])}</span>"
                                                                if a["note"] else ""),
        ], numeric={5, 6, 7, 8, 9}))
    return (table(["Source", "Seller", "Ships from", "Condition", "Set", "Ask (original)", "Ask USD", "Shipping",
                   "Landed*", "vs value", "Last verified", "Status"], rows, numeric={5, 6, 7, 8, 9})
            + '<p class="small muted">* Landed = asking price at the listing-date FX rate plus the seller\'s quoted '
              'shipping. Import duty, sales tax and buyer fees are <strong>not included</strong> because they depend on '
              'the buyer; the calculator below takes them as inputs.</p>')


def specs(conn, etype: str, eid: int) -> str:
    base_id = eid if etype == "base_reference" else conn.execute(
        "SELECT base_reference_id FROM configuration WHERE id=?", (eid,)).fetchone()["base_reference_id"]
    claims = conn.execute(
        """SELECT c.*, s.name AS source_name, s.tier, ev.kind AS ev_kind, ev.note AS ev_note, ev.source_record_id
           FROM claim c JOIN evidence ev ON ev.id=c.evidence_id JOIN source s ON s.id=ev.source_id
           WHERE (c.entity_type='base_reference' AND c.entity_id=?)
              OR (c.entity_type=? AND c.entity_id=?)
              OR (c.entity_type='listing' AND c.entity_id IN (SELECT id FROM listing WHERE match_entity_type=?
                                                              AND match_entity_id=?))""",
        (base_id, etype, eid, etype, eid)).fetchall()
    by_field: dict[str, list] = {}
    for c in claims:
        by_field.setdefault(c["field"], []).append(c)
    rank = {"accepted": 0, "pending": 1, "disputed": 2, "superseded": 3, "rejected": 4}
    rows = []
    for field, cs in by_field.items():
        cs = sorted(cs, key=lambda c: (c["entity_type"] == "listing", rank[c["status"]], c["tier"],
                                     c["entity_type"] == "base_reference"))
        top = cs[0]
        if top["entity_type"] == "listing":
            continue
        badge = {"accepted": "b-ok", "pending": "b-warn", "disputed": "b-bad"}.get(top["status"], "b-mute")
        status = "pending capture" if top["status"] == "pending" and top["ev_kind"] == "reference_knowledge" else top["status"]
        conflicts = [c for c in cs[1:] if c["value"] != top["value"] and c["status"] != "superseded"]
        conf = "".join(f"<br><span class='badge b-bad'>conflict</span> <span class='small'>{e(c['value'])!s} from "
                       f"{e(c['source_name'])} {e(c['source_record_id'] or '')} ({e(c['confidence'])} confidence, not "
                       f"accepted)</span>" for c in conflicts)
        rows.append(tr([e(field.replace("_", " ").capitalize()), e(top["value"]) + conf,
                        f'<span class="badge {badge}">{e(status)}</span>',
                        f"{e(top['source_name'])}<br><span class='muted small'>{e(top['ev_note'] or '')}</span>",
                        e(top["confidence"])]))
    return table(["Field", "Value", "Review status", "Evidence", "Confidence"], rows)


def gallery(conn, etype: str, eid: int) -> str:
    rows = conn.execute(
        "SELECT l.source_listing_id, l.photo_hash, s.name, s.may_publish_photos FROM listing l JOIN source s "
        "ON s.id=l.source_id WHERE l.match_entity_type=? AND l.match_entity_id=? AND l.photo_hash IS NOT NULL",
        (etype, eid)).fetchall()
    tiles = ['<div class="tile"><div class="k">Official render</div><strong>Not shown</strong><br>Manufacturer imagery '
             'needs written permission. Request logged under source "manufacturer".</div>',
             '<div class="tile"><div class="k">Representative reference photo</div><strong>None on file</strong><br>'
             'This exact configuration has no licensed reference photograph yet. It is listed on the coverage '
             'report as missing.</div>']
    for r in rows[:6]:
        ok = r["may_publish_photos"]
        tiles.append(f'<div class="tile"><div class="k">Photo of an actual watch</div><strong>{e(r["source_listing_id"])}'
                     f'</strong> · {e(r["name"])}<br>'
                     + ("Licence permits publishing with credit. (Image files are not part of the sample data.)" if ok
                        else "Held privately: the source licence does not permit publishing its photographs. Used "
                             "only for matching (perceptual hash).") + "</div>")
    return f'<div class="tiles">{"".join(tiles)}</div>'


def timeline(conn, v: valuation.Valuation, etype: str, eid: int) -> str:
    items = []
    intro = conn.execute("SELECT value FROM claim WHERE field IN ('introduced','production') AND ((entity_type="
                         "'base_reference' AND entity_id=?) OR (entity_type=? AND entity_id=?))",
                         (eid if etype == "base_reference" else conn.execute(
                             "SELECT base_reference_id FROM configuration WHERE id=?", (eid,)).fetchone()[0],
                          etype, eid)).fetchone()
    if intro:
        items.append(("—", f"Production: {intro['value']} <span class='badge b-warn'>pending capture</span>"))
    for c in v.exact:
        if c.similarity == "exact configuration" or (etype == "base_reference" and c.similarity != "different identity"):
            outcome = "sold" if c.kind != "unsold" else "unsold"
            items.append((c.observed_on, f"{e(c.source)} {e(c.source_listing_id)}: {outcome} "
                                         f"{money(c.amount, c.currency) if c.amount else ''} "
                                         f"<span class='muted small'>({'used in value' if c.used else e(c.reason)})</span>"))
    for r in conn.execute("SELECT le.*, l.source_listing_id FROM listing_event le JOIN listing l ON l.id=le.listing_id "
                          "WHERE l.match_entity_type=? AND l.match_entity_id=? AND le.kind IN "
                          "('price_change','status_change','identity_change')", (etype, eid)):
        items.append((r["at"][:10], f"{e(r['source_listing_id'])}: {e(r['kind'].replace('_', ' '))} "
                                    f"{e(r['old_value'])} → {e(r['new_value'])}"))
    items.sort(key=lambda i: i[0], reverse=True)
    return '<ul class="plain">' + "".join(f"<li><strong>{e(d)}</strong> · {t}</li>" for d, t in items) + "</ul>"


def siblings(conn, etype: str, eid: int, vals: dict) -> str:
    base_id = eid if etype == "base_reference" else conn.execute(
        "SELECT base_reference_id FROM configuration WHERE id=?", (eid,)).fetchone()[0]
    rows = []
    for c in conn.execute("SELECT * FROM configuration WHERE base_reference_id=?", (base_id,)):
        v = vals.get(c["slug"])
        n = conn.execute("SELECT COUNT(*) FROM listing WHERE match_entity_type='configuration' AND match_entity_id=?",
                         (c["id"],)).fetchone()[0]
        here = " (this page)" if etype == "configuration" and c["id"] == eid else ""
        link = f'<a href="{e(c["slug"])}.html">{e(c["display_name"])}</a>{here}' if v else e(c["display_name"])
        status = f'<span class="badge {STATUS[v.status][1]}">{STATUS[v.status][0]}</span>' if v else "—"
        rows.append(tr([link, e(c["config_code"] or "to research"), e(c["dial"]), e(c["bracelet"]), e(c["bezel"]),
                        str(n), status]))
    bl = conn.execute("SELECT COUNT(*) FROM listing WHERE match_entity_type='base_reference' AND match_entity_id=?",
                      (base_id,)).fetchone()[0]
    note = (f'<p class="small muted">{bl} more listing(s) are attached only to the base reference because the '
            'evidence does not establish their configuration. They are shown on the base reference page and are '
            'never assigned to a configuration by guesswork.</p>') if bl else ""
    return table(["Configuration", "Code", "Dial", "Bracelet", "Bezel", "Listings", "Valuation"], rows) + note


def deal_block(v: valuation.Valuation) -> str:
    if v.status != "ok":
        return ('<p class="muted">The deal calculator needs a published value. This page has none, so the '
                'calculator is not pre-filled.</p>')
    counted = sorted((a for a in v.asks if a["counted"] and a["verified"]), key=lambda a: a["usd"])
    if not counted:
        return '<p class="muted">No verified listing to pre-fill the calculator with.</p>'
    a = counted[0]
    p = calc.Purchase(price=a["usd"], shipping_in=a["shipping_usd"] or 0, authentication=150,
                      holding_cost_per_month=round(v.point_usd * 0.001, 2))
    rows = [tr([e(r["channel"]), str(r["months"]), f"{r['exit_shift_pct']:+.0f}%", usd(r["gross"]), usd(r["net_proceeds"]),
                usd(r["cash_invested"]), usd(r["profit"]), f"{r['roi_pct']:+.1f}%", usd(r["break_even_sale"])],
               numeric={3, 4, 5, 6, 7, 8}) for r in calc.scenarios(p, v.point_usd)]
    mx = calc.max_purchase_price(p, v.point_usd, calc.DEFAULT_CHANNELS[2], 500)
    return (f"<p>Pre-filled with <strong>{e(a['source'])} {e(a['source_listing_id'])}</strong> at {usd(a['usd'])} plus "
            f"{usd(a['shipping_usd'])} shipping, $150 authentication and {usd(p.holding_cost_per_month)}/month insurance "
            f"(all assumptions, editable). Exit at the comp value {usd(v.point_usd)}. Sales tax is 0% until you set it.</p>"
            + table(["Exit channel", "Months to sell", "Exit price move", "Gross", "Net proceeds", "Cash invested",
                     "Profit", "Return", "Break-even sale"], rows, numeric={3, 4, 5, 6, 7, 8})
            + f'<p class="small">Highest purchase price that still clears $500 through a marketplace sale: '
              f'<strong>{usd(mx)}</strong>. Channel fees are assumptions: '
            + "; ".join(f"{e(c.name)}: {e(c.note)}" for c in calc.DEFAULT_CHANNELS) + ".</p>")


def watch_page(conn, slug: str, vals: dict, extra: str = "") -> str:
    etype, eid = entity(conn, slug)
    v = vals[slug]
    if etype == "configuration":
        cfg = conn.execute("SELECT c.*, b.number, b.suffix, b.slug AS bslug, b.display_name AS bname, g.name AS gname, "
                           "co.name AS coname FROM configuration c JOIN base_reference b ON b.id=c.base_reference_id "
                           "JOIN generation g ON g.id=b.generation_id JOIN collection co ON co.id=g.collection_id "
                           "WHERE c.id=?", (eid,)).fetchone()
        crumbs = (f'Rolex › {e(cfg["coname"])} › {e(cfg["gname"])} › <a href="{e(cfg["bslug"])}.html">'
                  f'{e(cfg["number"] + cfg["suffix"])}</a> › {e(cfg["config_code"] or "configuration")}')
        title = cfg["display_name"]
    else:
        b = conn.execute("SELECT b.*, g.name AS gname, co.name AS coname FROM base_reference b JOIN generation g ON "
                         "g.id=b.generation_id JOIN collection co ON co.id=g.collection_id WHERE b.id=?", (eid,)).fetchone()
        crumbs = f"Rolex › {e(b['coname'])} › {e(b['gname'])} › {e(b['number'] + b['suffix'])}"
        title = b["display_name"]
    aliases = [r["alias"] for r in conn.execute(
        "SELECT alias FROM alias WHERE entity_type='base_reference' AND entity_id=?",
        (eid if etype == "base_reference" else cfg["base_reference_id"],))]

    fallback_html = ""
    if v.fallback:
        fallback_html = (f"<details{' open' if v.status == 'fallback' else ''}><summary>Family fallback comps "
                         f"({sum(c.used for c in v.fallback)} used)</summary>"
                         + comps_table(v.fallback, show_identity_rejects=False) + "</details>")
    lbl, bcls = STATUS[v.status]
    fig = usd(v.point_usd) if v.point_usd else "No value published"
    cap = (f"Supported range {usd(v.low_usd)} – {usd(v.high_usd)} · {v.n_used} confirmed sales"
           if v.point_usd else "The evidence fails the methodology, so no number is shown")
    body = f"""<section class="hero"><div class="crumbs">{crumbs}</div><h1>{e(title)}</h1>
<div class="figure">{fig}</div><div class="caption">{cap}</div><span class="badge {bcls}">{lbl}</span>
<p class="small">Stable link <code>/ref/{e(slug)}</code> · also searched as {', '.join(f'<code>{e(a)}</code>' for a in aliases)}</p></section>
{extra}
<h2 id="value">What is it worth?</h2>{valuation_card(v)}{chart(v, AS_OF)}
<h3>Comparable sales: what was used and what was rejected</h3>
<p class="small muted">Every observation the system considered for this page, with the reason it was or was not used.
Hover a point in the chart for the same reason.</p>{comps_table(v.exact)}{fallback_html}
<h2 id="buy">Where can I buy it?</h2>{sourcing_table(conn, v)}
<h2 id="deal">What could I make or lose?</h2>{deal_block(v)}
<h2 id="what">What exactly is it?</h2>{specs(conn, etype, eid)}
<h3>Configurations of this reference</h3>{siblings(conn, etype, eid, vals)}
<h3>Photographs</h3>{gallery(conn, etype, eid)}
<h2 id="how">How do we know? Timeline of evidence</h2>{timeline(conn, v, etype, eid)}
<h3>Corrections</h3><p>Collectors, dealers and researchers can submit a correction with evidence. A submission is
held for an editor and changes nothing until approved; on approval the listing is re-matched and every valuation it
touches is recomputed. {correction_note(conn, etype, eid)}</p>"""
    return page(title, body, depth=1)


def correction_note(conn, etype, eid) -> str:
    rows = conn.execute("SELECT s.*, l.source_listing_id FROM submission s JOIN listing l ON l.id=s.entity_id "
                        "WHERE s.entity_type='listing' AND l.match_entity_type=? AND l.match_entity_id=?",
                        (etype, eid)).fetchall()
    return " ".join(f"Submission #{r['id']} ({e(r['submitter'])}): {e(r['source_listing_id'])} {e(r['field'])} = "
                    f"{e(r['proposed_value'])}, {e(r['status'])} by {e(r['reviewed_by'])}." for r in rows)


# --------------------------------------------------------------------------- dedup + overview

def dedup_page(conn) -> str:
    rows = []
    for d in conn.execute("SELECT * FROM dedup_decision ORDER BY decision='distinct', id"):
        a = conn.execute("SELECT l.*, s.key FROM listing l JOIN source s ON s.id=l.source_id WHERE l.id=?",
                         (d["listing_a"],)).fetchone()
        b = conn.execute("SELECT l.*, s.key FROM listing l JOIN source s ON s.id=l.source_id WHERE l.id=?",
                         (d["listing_b"],)).fetchone()
        feats = json.loads(d["features_json"])
        badge = {"same": "b-ok", "distinct": "b-mute", "needs_review": "b-warn"}[d["decision"]]
        rows.append(tr([
            f"{e(a['key'])} {e(a['source_listing_id'])}<br><span class='muted small'>{e(a['title'])}</span>",
            f"{e(b['key'])} {e(b['source_listing_id'])}<br><span class='muted small'>{e(b['title'])}</span>",
            f'<span class="badge {badge}">{e(d["decision"].replace("_", " "))}</span>'
            + (" <span class='badge b-bad'>reversed</span>" if d["reversed_at"] else ""),
            f"{d['score']:.2f}",
            "<ul class='plain'>" + "".join(f"<li>{f['weight']:+.2f} · {e(f['why'])}</li>" for f in feats) + "</ul>",
            e(d["decided_by"]),
        ], numeric={3}))
    groups = conn.execute("SELECT watch_id, GROUP_CONCAT(s.key||' '||l.source_listing_id, ', ') AS m, COUNT(*) n "
                          "FROM listing l JOIN source s ON s.id=l.source_id GROUP BY watch_id HAVING n>1").fetchall()
    body = f"""<section class="hero"><h1>Deduplication decisions</h1>
<p>Which listings are the same physical watch, and the evidence for each decision.</p></section>
<p>Pairs are compared only across sources, within the same base reference, when at least one signal suggests they
might be the same watch. Thresholds: score ≥ 0.80 merges, ≤ 0.20 keeps apart, anything between goes to a reviewer and
<strong>stays distinct</strong> until someone decides. A conflicting serial tail or warranty-card month is decisive.
Merges are reversible: each listing keeps the watch id it was born with.</p>
{table(["Listing A", "Listing B", "Decision", "Score", "Evidence", "By"], rows, numeric={3})}
<h2>Physical watches seen on more than one channel</h2>
<ul>{''.join(f"<li>Watch #{g['watch_id']}: {e(g['m'])}</li>" for g in groups)}</ul>"""
    return page("Deduplication", body)


def coverage(conn) -> str:
    def n(sql):
        return conn.execute(sql).fetchone()[0]
    items = [
        ("Base references", n("SELECT COUNT(*) FROM base_reference")),
        ("Factory configurations", n("SELECT COUNT(*) FROM configuration")),
        ("… with configuration code still to research", n("SELECT COUNT(*) FROM configuration WHERE config_code IS NULL")),
        ("Historical variants", n("SELECT COUNT(*) FROM variant")),
        ("Special issues / commissions", n("SELECT COUNT(*) FROM special_issue")),
        ("Individual watches", n("SELECT COUNT(*) FROM watch WHERE merged_into IS NULL")),
        ("Listings (all sources)", n("SELECT COUNT(*) FROM listing")),
        ("Market observations", n("SELECT COUNT(*) FROM market_observation")),
        ("Spec claims pending capture", n("SELECT COUNT(*) FROM claim WHERE status='pending' AND entity_type!='listing'")),
        ("Configurations without a licensed exact photo", n("SELECT COUNT(*) FROM configuration")),
        ("Listings held for identity review", n("SELECT COUNT(*) FROM listing WHERE match_status='needs_review'")),
        ("Dedup pairs awaiting review", n("SELECT COUNT(*) FROM dedup_decision WHERE decision='needs_review' AND reversed_at IS NULL")),
    ]
    return table(["Record type", "Count"], [tr([e(k), str(v)], numeric={1}) for k, v in items], numeric={1})


def index_page(state: dict) -> str:
    conn, vals = state["conn"], state["valuations"]
    stale = state["stale"]
    health = "".join(tr([
        e(h["name"]), f"{h['target_h']} h", "—" if h["age_h"] is None else f"{h['age_h']:.0f} h",
        f'<span class="badge {"b-ok" if h["state"] == "healthy" else "b-warn" if h["state"] == "degraded" else "b-bad"}">'
        f'{e(h["state"])}</span>', e(h["last_error"] or "")]) for h in state["health"])
    runs = "".join(tr([e(label), e(r["status"]), str(r.get("seen", "")), str(r.get("new", "")),
                       str(r.get("changed", "")), str(r.get("withdrawn", "")), e(r.get("error", ""))],
                      numeric={2, 3, 4, 5}) for label, r in state["runs"])
    searches = []
    for q in SEARCH_EXAMPLES:
        res = search.search(conn, q, stale=stale)
        exact_b, poss_b = '<span class="badge b-ok">exact</span>', '<span class="badge b-warn">possible</span>'
        found = "".join(
            f"<li>{exact_b if w['fit'] == 'exact' else poss_b} "
            f"{e(w['best']['identity'])} · {e(w['best']['source'])} {e(w['best']['source_listing_id'])} · "
            f"{usd(w['best']['usd'])}"
            + (f" <span class='muted small'>(also {', '.join(e(i['source'] + ' ' + i['source_listing_id']) for i in w['listings'][1:])}: same watch)</span>"
               if len(w["listings"]) > 1 else "") + "</li>" for w in res["results"]) or "<li class='muted'>No results</li>"
        notes = "".join(f"<li class='muted small'>{e(x)}</li>" for x in res["notes"])
        searches.append(f"<div class='card'><strong>“{e(q)}”</strong><div class='small muted'>"
                        f"{e('; '.join(res['query'].interpretation))}</div><ul>{found}{notes}</ul></div>")
    alerts = []
    for a in SAVED_SEARCHES:
        r = search.evaluate_alert(conn, a, valuations=vals, stale=stale)
        fired = "".join(f"<li><span class='badge b-ok'>fired</span> {e(f['why'])}</li>" for f in r["fired"])
        sup = "".join(f"<li><span class='badge b-mute'>not fired</span> {e(s['why'])}</li>" for s in r["suppressed"])
        alerts.append(f"<div class='card'><strong>{e(a['name'])}</strong><ul>{fired or ''}{sup}"
                      f"{'' if fired or sup else '<li class=muted>Nothing matched</li>'}</ul></div>")
    corr = state["correction"]
    bt_rows = []
    for slug in ("126334-0021", "126334"):
        et, eid = entity(conn, slug)
        bt = valuation.backtest(conn, et, eid, AS_OF)
        bt_rows.append(tr([e(slug), str(bt["n"]), str(bt["n_valued"]), "—" if bt["mean_abs_error_pct"] is None else
                           f"{bt['mean_abs_error_pct']}%", e(bt["range_hit_rate"]),
                           e(", ".join(f"{r['on']}: {r['status']}" + (f" {r['error_pct']:+.1f}%" if r['error_pct'] is not None else "")
                                       for r in bt["rows"]))], numeric={1, 2, 3}))
    pages = "".join(
        f"<li><a href='ref/{e(s)}.html'>{e(vals[s].label)}</a> "
        f"<span class='badge {STATUS[vals[s].status][1]}'>{STATUS[vals[s].status][0]}</span> "
        f"{usd(vals[s].point_usd) if vals[s].point_usd else ''}</li>" for s in PAGES)
    rejected = next(c for c in vals["126334-0021"].exact if c.source_listing_id == "B-77013")
    audit = "".join(tr([e(r["at"]), e(r["actor"]), e(r["action"]), e(r["entity_type"]), str(r["entity_id"] or ""),
                        f"<code>{e(r['detail_json'][:140])}</code>"])
                    for r in conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 12"))
    body = f"""<section class="hero"><h1>Every watch, identified, sourced and valued on the evidence</h1>
<p>A work sample of identity, sourcing and comparable-sales valuation, starting with the Datejust 41 Wimbledon.</p></section>
<p style="margin-top:40px">One Datejust 41 Wimbledon, seen through a dealer feed, a marketplace and an auction archive, taken from
ingestion to identity, deduplication, valuation, alerts and audit. The two bracelet configurations get separate pages
and separate comps; the 126334 family appears only as a labelled fallback; the Starbucks, the 126610LN and the Hulk
never share a market.</p>
<div class="grid">
<div class="card"><div class="kpi"><div class="l">126334-0021 (Oyster)</div><div class="v">{usd(vals['126334-0021'].point_usd)}</div></div>
<span class="badge {STATUS[vals['126334-0021'].status][1]}">{STATUS[vals['126334-0021'].status][0]}</span>
<p class="small"><a href="ref/126334-0021.html">Open page</a></p></div>
<div class="card"><div class="kpi"><div class="l">126334-0022 (Jubilee)</div><div class="v">{usd(vals['126334-0022'].point_usd)}</div></div>
<span class="badge {STATUS[vals['126334-0022'].status][1]}">{STATUS[vals['126334-0022'].status][0]}</span>
<p class="small"><a href="ref/126334-0022.html">Open page</a></p></div>
<div class="card"><div class="kpi"><div class="l">126610LV (Starbucks)</div><div class="v">No value</div></div>
<span class="badge b-bad">Insufficient evidence</span>
<p class="small"><a href="ref/126610LV.html">Open page</a></p></div></div>

<h2>A comp the system rejected, and why</h2>
<div class="card"><p><strong>{e(rejected.source)} {e(rejected.source_listing_id)}</strong>, {e(rejected.observed_on)},
{money(rejected.amount, rejected.currency)}, a confirmed sale of exactly the right configuration in excellent condition
with box and papers. On its face it is the best comp in the set. It was rejected:</p>
<blockquote>{e(rejected.reason)}</blockquote>
<p class="small muted">The marketplace sale shares its serial tail, warranty-card month and photographs with Dealer A's own
sale record. It is the same transaction reported twice. Counting it would put one sale in the median twice. All {len(vals['126334-0021'].exact)}
decisions for this page, used and rejected, are in the <a href="ref/126334-0021.html#value">comps table</a>.</p></div>

<h2>A correction that changed a valuation</h2>
<div class="card"><p>Marketplace B listed sale <strong>B-77015</strong> as “Rolex Datejust 41 Wimbledon 126334” with no
bracelet, so identity stopped at the base reference and the sale could not count for either configuration.</p>
<ol><li>Before: 126334-0022 had {corr['before'].n_used} usable sale(s) →
<span class="badge {STATUS[corr['before'].status][1]}">{STATUS[corr['before'].status][0]}</span>
{usd(corr['before'].point_usd)}</li>
<li>Submission #{corr['submission']} from the seller (invoice says Jubilee) → still
<span class="badge {STATUS[corr['pending'].status][1]}">{STATUS[corr['pending'].status][0]}</span>: pending
submissions change nothing.</li>
<li>Editor approves → listing re-matched to {e(entity_label(conn, *corr['approval']['rematched_to'][:2]))} →
<span class="badge {STATUS[corr['after'].status][1]}">{STATUS[corr['after'].status][0]}</span>
{usd(corr['after'].point_usd)} from {corr['after'].n_used} exact sales.</li></ol></div>

<h2>Watch pages</h2><ul>{pages}</ul>

<h2>Search</h2><p class="small muted">Typos, missing punctuation, suffixes and nicknames. One row per physical watch.</p>
<div class="grid">{''.join(searches)}</div>

<h2>Alerts</h2><p class="small muted">Saved searches as of {e(AS_OF[:16].replace('T', ' '))} UTC. Each alert says
why it fired, or why it did not.</p><div class="grid">{''.join(alerts)}</div>

<h2>Ingestion and source health</h2>
{table(["Run", "Status", "Seen", "New", "Changed", "Withdrawn", "Error"], [runs], numeric={2, 3, 4, 5})}
<h3>Source freshness as of {e(AS_OF[:16].replace('T', ' '))} UTC</h3>
{table(["Source", "Target", "Data age", "State", "Last error"], [health])}

<h2>Backtest (event-time)</h2>
<p class="small muted">Each sale used today is valued again using only sales dated before it. With so few comps most
early points correctly return “insufficient”; that is the methodology refusing, not failing. Production runs this
point-in-time (only what Crown Index had ingested by then), which on this sample returns nothing, because all of
it was ingested in December.</p>
{table(["Page", "Sales", "Valued", "Mean abs. error", "In range", "Detail"], bt_rows, numeric={1, 2, 3})}

<h2>Coverage</h2>{coverage(conn)}

<h2>Audit log (latest)</h2><p class="small muted">Append-only: the database refuses updates and deletes on this table.</p>
{table(["At", "Actor", "Action", "Entity", "Id", "Detail"], [audit])}
<p class="small muted"><a href="dedup.html">All deduplication decisions →</a></p>"""
    return page("Work sample", body)


def write_site(state: dict, out: Path) -> list[Path]:
    out = Path(out)
    (out / "ref").mkdir(parents=True, exist_ok=True)
    conn, vals = state["conn"], state["valuations"]
    written = []
    p = out / "index.html"
    p.write_text(index_page(state))
    written.append(p)
    p = out / "dedup.html"
    p.write_text(dedup_page(conn))
    written.append(p)
    for slug in PAGES:
        p = out / "ref" / f"{slug}.html"
        p.write_text(watch_page(conn, slug, vals))
        written.append(p)
    return written
