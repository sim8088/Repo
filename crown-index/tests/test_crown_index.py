"""Acceptance tests for the work sample. Each test names the brief requirement it covers."""

from functools import partial

import pytest

from crown_index import calc, corrections, dedup, search, valuation
from crown_index.db import connect, init, listing_by_source_id
from crown_index.identity import resolve
from crown_index.ingest import ingest, load_dealer_a, load_market_b, source_health
from crown_index.normalize import edit_distance, parse_budget, parse_references
from crown_index.pipeline import AS_OF, DATA, build, entity
from crown_index.seed import seed


@pytest.fixture(scope="module")
def state():
    return build()


@pytest.fixture()
def fresh():
    conn = connect()
    init(conn)
    seed(conn)
    return conn


def L(conn, src, sid):
    return listing_by_source_id(conn, src, sid)


# --------------------------------------------------------------------- normalization

@pytest.mark.parametrize("text,base,code", [
    ("126334-0021", "126334", "0021"), ("126334 0021", "126334", "0021"), ("M126334-0021", "126334", "0021"),
    ("126334/0022", "126334", "0022"), ("126610LV", "126610LV", None), ("126610 LV", "126610LV", None),
    ("Rolex 126334 Wimbledon", "126334", None), ("126334 blue dial", "126334", None),
])
def test_reference_formats(text, base, code):
    tok = parse_references(text)[0]
    assert (tok.base, tok.config_code) == (base, code)


def test_years_are_not_references():
    assert parse_references("Rolex 5513 from 1967") [0].base == "5513"
    assert len(parse_references("Rolex 5513 from 1967")) == 1


def test_typos_and_budget():
    assert edit_distance("wimbeldon", "wimbledon") == 1
    assert parse_budget("Wimbledon Oyster under $14k")[0] == 14_000
    assert parse_budget("below 15,000")[0] == 15_000


# --------------------------------------------------------------------- identity

def test_exact_and_inferred_configurations(fresh):
    m = resolve(fresh, ref_text="126334-0021", title="DJ41")
    assert (m.level, m.status) == ("configuration", "auto")
    m = resolve(fresh, ref_text="126334", title="x", dial="wimbeldon", bracelet="oyster")
    assert m.level == "configuration" and "inferred" in m.notes[0]
    m = resolve(fresh, ref_text="126334", title="Rolex DJ41 Wimbledon")
    assert m.level == "base_reference", "bracelet unknown: must not guess Oyster or Jubilee"


def test_code_contradicting_bracelet_is_held(fresh):
    m = resolve(fresh, ref_text="126334-0021", title="Wimbledon Jubilee")
    assert m.status == "needs_review"


def test_starbucks_ln_hulk_never_merge(fresh):
    lv = resolve(fresh, ref_text="126610LV", title="Starbucks")
    ln = resolve(fresh, ref_text="126610LN", title="black")
    hulk = resolve(fresh, ref_text="116610LV", title="Hulk")
    assert len({lv.entity_id, ln.entity_id, hulk.entity_id}) == 3
    assert resolve(fresh, ref_text="126610", title="green bezel", bezel="green").entity_id == lv.entity_id
    assert resolve(fresh, ref_text="126610", title="Submariner").level == "unresolved"
    assert resolve(fresh, ref_text=None, title="Starbucks sub").entity_id == lv.entity_id
    conflict = resolve(fresh, ref_text="126610LV", title="Submariner 'Hulk' green")
    assert conflict.status == "needs_review"


# --------------------------------------------------------------------- ingestion

def test_ingest_is_idempotent_and_tracks_changes(fresh):
    first = partial(load_dealer_a, DATA / "dealer_a_2026-11-20.json")
    assert ingest(fresh, "dealer_a", first)["new"] == 5
    events = fresh.execute("SELECT COUNT(*) FROM listing_event").fetchone()[0]
    again = ingest(fresh, "dealer_a", first)
    assert (again["new"], again["changed"]) == (0, 0)
    assert fresh.execute("SELECT COUNT(*) FROM listing_event").fetchone()[0] == events

    r = ingest(fresh, "dealer_a", partial(load_dealer_a, DATA / "dealer_a_2026-12-09.json"))
    assert (r["changed"], r["withdrawn"]) == (2, 1)
    a1001 = L(fresh, "dealer_a", "A-1001")
    kinds = [e["kind"] for e in fresh.execute("SELECT kind FROM listing_event WHERE listing_id=?", (a1001["id"],))]
    assert "price_change" in kinds and a1001["ask_amount"] == 14500
    assert L(fresh, "dealer_a", "A-1004")["status"] == "withdrawn"
    assert L(fresh, "dealer_a", "A-1002")["status"] == "sold"


def test_outage_is_recorded_and_touches_nothing(fresh):
    ingest(fresh, "market_b", partial(load_market_b, DATA / "market_b_2026-12-09.csv", "2026-12-09T06:00:00Z"))
    before = fresh.execute("SELECT COUNT(*) FROM listing WHERE status='active'").fetchone()[0]
    r = ingest(fresh, "market_b", partial(load_market_b, DATA / "nope.csv", "x"), attempted_at="2026-12-09T09:00:00Z")
    assert r["status"] == "failed"
    assert fresh.execute("SELECT COUNT(*) FROM listing WHERE status='active'").fetchone()[0] == before
    h = {x["key"]: x for x in source_health(fresh, "2026-12-09T12:00:00Z")}
    assert h["market_b"]["state"] == "degraded"
    h = {x["key"]: x for x in source_health(fresh, "2026-12-10T12:00:00Z")}
    assert h["market_b"]["state"] == "stale"


# --------------------------------------------------------------------- deduplication

def test_dedup_decisions(state):
    c = state["conn"]
    assert L(c, "dealer_a", "A-1001")["watch_id"] == L(c, "market_b", "B-77001")["watch_id"]
    assert L(c, "dealer_a", "A-0990")["watch_id"] == L(c, "market_b", "B-77013")["watch_id"]
    assert L(c, "market_b", "B-77002")["watch_id"] != L(c, "dealer_a", "A-1001")["watch_id"]
    # Similar photos, same card month, different seller: inconclusive, so kept apart pending review.
    b3 = L(c, "market_b", "B-77003")
    assert b3["watch_id"] != L(c, "dealer_a", "A-1001")["watch_id"]
    d = c.execute("SELECT decision FROM dedup_decision WHERE ? IN (listing_a, listing_b)", (b3["id"],)).fetchone()
    assert d["decision"] == "needs_review"


def test_merge_is_reversible_and_keeps_ids():
    st = build()
    c = st["conn"]
    a, b = L(c, "dealer_a", "A-1001"), L(c, "market_b", "B-77001")
    d = c.execute("SELECT id FROM dedup_decision WHERE decision='same' AND listing_a=? AND listing_b=?",
                  (a["id"], b["id"])).fetchone()
    dedup.reverse(c, d["id"], "editor:test", "2026-12-10T00:00:00Z", "test")
    a2, b2 = L(c, "dealer_a", "A-1001"), L(c, "market_b", "B-77001")
    assert a2["watch_id"] == a["origin_watch_id"] and b2["watch_id"] == b["origin_watch_id"]
    assert c.execute("SELECT merged_into FROM watch WHERE id=?", (b["origin_watch_id"],)).fetchone()[0] is None
    dedup.run(c, at="2026-12-10T01:00:00Z")  # automation must not re-merge a reversed pair
    assert L(c, "market_b", "B-77001")["watch_id"] != L(c, "dealer_a", "A-1001")["watch_id"]


def test_audit_log_is_append_only(state):
    with pytest.raises(Exception):
        state["conn"].execute("DELETE FROM audit_log")


# --------------------------------------------------------------------- valuation

def reasons(v):
    return {c.source_listing_id: c.reason for c in v.exact}


def test_wimbledon_oyster_valuation_and_rejections(state):
    v = state["valuations"]["126334-0021"]
    assert v.status == "ok" and v.n_used == 6
    assert v.low_usd <= v.point_usd <= v.high_usd
    r = reasons(v)
    assert "provenance" in r["C-L104"]
    assert r["C-L105"].startswith("unsold")
    assert "window" in r["C-L106"]
    assert "premium unknown" in r["C-L107"]
    assert "no GBP rate" in r["C-L108"]
    assert "not original" in r["B-77012"]
    assert "condition" in r["B-77014"]
    assert "same transaction" in r["B-77013"]
    assert "different factory configuration" in r["C-L120"]   # Jubilee never prices the Oyster


def test_fx_uses_observation_date(state):
    c = next(x for x in state["valuations"]["126334-0021"].exact if x.source_listing_id == "C-L102")
    assert c.fx_date == "2026-05-19" and c.usd == pytest.approx(10000 * 1.25 * 1.27)


def test_starbucks_is_insufficient_not_widened(state):
    v = state["valuations"]["126610LV"]
    assert v.status == "insufficient" and v.point_usd is None
    r = reasons(v)
    assert "never pooled" in r["C-L142"] and "never pooled" in r["C-L141"]
    assert any("126610LN" in x for x in v.explanation)


def test_correction_propagates_only_after_approval(state):
    cr = state["correction"]
    assert cr["before"].status == "fallback"
    assert cr["pending"].status == "fallback"
    assert cr["after"].status == "ok" and cr["after"].n_used == 5


def test_valuation_reproducible(state):
    vid = state["valuations"]["126334-0021"].valuation_id
    same, _ = valuation.reproduce(state["conn"], vid)
    assert same


def test_point_in_time_backtest_sees_nothing_ingested_later(state):
    et, eid = entity(state["conn"], "126334-0021")
    bt = valuation.backtest(state["conn"], et, eid, AS_OF, point_in_time=True)
    assert bt["n_valued"] == 0


# --------------------------------------------------------------------- search, alerts, calculator

def test_search_examples(state):
    c = state["conn"]
    r = search.search(c, "Wimbledon Oyster under $14k", stale=state["stale"])
    assert [w["best"]["source_listing_id"] for w in r["results"]] == ["B-77002"]
    r = search.search(c, "starbucks")
    assert {w["best"]["identity"] for w in r["results"]} == {'Submariner Date 126610LV ("Starbucks")'}
    r = search.search(c, "126610 green")
    assert all("126610LV" in w["best"]["identity"] for w in r["results"])


def test_alerts_explain_and_dedupe(state):
    vals = state["valuations"]
    from crown_index.pipeline import SAVED_SEARCHES
    budget = search.evaluate_alert(state["conn"], SAVED_SEARCHES[0], valuations=vals, stale=state["stale"])
    assert len(budget["fired"]) == 2  # A-1001/B-77001 are one watch, plus B-77002
    comps = search.evaluate_alert(state["conn"], SAVED_SEARCHES[1], valuations=vals, stale=state["stale"])
    assert [f["listing"]["source_listing_id"] for f in comps["fired"]] == ["A-1001"]
    assert "not verified" in comps["suppressed"][0]["why"]


def test_deal_calculator():
    p = calc.Purchase(price=10_000, sales_tax_pct=10, shipping_in=100)
    ch = calc.Channel("x", 1.0, 10.0, 50, 50)
    be = calc.break_even_sale(p, ch)
    assert calc.outcome(p, be, ch)["profit"] == pytest.approx(0, abs=0.01)
    mx = calc.max_purchase_price(p, 15_000, ch, 1_000)
    assert calc.outcome(calc.Purchase(price=mx, sales_tax_pct=10, shipping_in=100), 15_000, ch)["profit"] == \
        pytest.approx(1_000, abs=0.01)
