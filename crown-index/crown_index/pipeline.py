"""The work-sample scenario, end to end, as one reproducible function."""

from __future__ import annotations

import csv
from functools import partial
from pathlib import Path

from . import corrections, dedup, valuation
from .db import connect, init, listing_by_source_id
from .ingest import ingest, load_auction_c, load_dealer_a, load_market_b, source_health, stale_sources
from .seed import seed

DATA = Path(__file__).with_name("sample_data")
AS_OF = "2026-12-09T12:00:00Z"

PAGES = ["126334-0021", "126334-0022", "126334-blue-jubilee", "126334", "126610LV", "126610LN", "116610LV"]

SAVED_SEARCHES = [
    {"name": "Wimbledon Oyster under $15,000", "query": "Wimbledon Oyster under $15k"},
    {"name": "126334-0021: verified listing at least 8% below comparable sales",
     "entity_slug": "126334-0021", "below_comps_pct": 8, "verified_only": True},
    {"name": "126334-0022: any listing at least 8% below comparable sales",
     "entity_slug": "126334-0022", "below_comps_pct": 8},
]

SEARCH_EXAMPLES = ["Wimbledon Oyster under $14k", "wimbeldon jubilee", "126334 0021", "starbucks",
                   "126610 green", "M126334-0022 under 16000", "hulk"]


def load_fx(conn, path: Path) -> None:
    with open(path) as f:
        for r in csv.DictReader(f):
            conn.execute("INSERT OR REPLACE INTO fx_rate (on_date, currency, usd_per_unit, source) VALUES (?,?,?,?)",
                         (r["on_date"], r["currency"], float(r["usd_per_unit"]), "SAMPLE rates"))
    conn.commit()


def entity(conn, slug: str) -> tuple[str, int]:
    r = conn.execute("SELECT id FROM configuration WHERE slug=?", (slug,)).fetchone()
    if r:
        return "configuration", r["id"]
    r = conn.execute("SELECT id FROM base_reference WHERE slug=?", (slug,)).fetchone()
    if r:
        return "base_reference", r["id"]
    raise KeyError(slug)


def build(db_path=":memory:", data: Path = DATA) -> dict:
    conn = connect(db_path)
    init(conn)
    seed(conn)
    load_fx(conn, data / "fx_rates.csv")
    runs = []

    def run(label, *args, **kw):
        runs.append((label, ingest(conn, *args, **kw)))

    run("Dealer A, 20 Nov", "dealer_a", partial(load_dealer_a, data / "dealer_a_2026-11-20.json"))
    run("Auction C results", "auction_c", partial(load_auction_c, data / "auction_c_results.json"))
    run("Dealer A, 20 Nov (re-run, must change nothing)", "dealer_a",
        partial(load_dealer_a, data / "dealer_a_2026-11-20.json"))
    run("Marketplace B, 9 Dec 06:00", "market_b",
        partial(load_market_b, data / "market_b_2026-12-09.csv", "2026-12-09T06:00:00Z"))
    run("Dealer A, 9 Dec", "dealer_a", partial(load_dealer_a, data / "dealer_a_2026-12-09.json"))
    run("Marketplace B, 9 Dec 09:00 (outage)", "market_b",
        partial(load_market_b, data / "missing_export.csv", "2026-12-09T09:00:00Z"),
        attempted_at="2026-12-09T09:00:00Z")

    dedup.run(conn, at="2026-12-09T09:30:00Z")
    stale = stale_sources(conn, AS_OF)

    before = {s: valuation.value(conn, *entity(conn, s), AS_OF, stale=stale) for s in ("126334-0022",)}

    # A dealer writes in: B-77015 was a Jubilee. Nothing changes until a reviewer approves it.
    b15 = listing_by_source_id(conn, "market_b", "B-77015")
    sub = corrections.submit(conn, "dealer:sample-dealer-h", "listing", b15["id"], "bracelet", "Jubilee",
                             "Seller supplied the original sale invoice listing a Jubilee bracelet (sample).",
                             "2026-12-09T10:00:00Z")
    after_submit = valuation.value(conn, *entity(conn, "126334-0022"), AS_OF, stale=stale, store=False)
    approval = corrections.approve(conn, sub, "editor:demo", "2026-12-09T10:30:00Z")
    dedup.run(conn, at="2026-12-09T10:31:00Z")

    vals = {s: valuation.value(conn, *entity(conn, s), AS_OF, stale=stale) for s in PAGES}
    return {
        "conn": conn, "runs": runs, "stale": stale, "health": source_health(conn, AS_OF),
        "valuations": vals,
        "correction": {"submission": sub, "listing": "market_b B-77015", "before": before["126334-0022"],
                       "pending": after_submit, "after": vals["126334-0022"], "approval": approval},
    }
