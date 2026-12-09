# Crown Index: work sample

This builds the paid work sample from the Crown Index engineering brief. It takes the same watch
from several sources, shows the deduplication decision, builds exact pages for the two Wimbledon
bracelet configurations, and produces a comps table that explains when it can and cannot support a
valuation. It runs on the identity database the brief calls the foundation of the product.

The written answers the brief asks for (architecture, first 90 days, data plan, pricing
methodology, phased quote, risks) are in [`docs/RESPONSE.md`](docs/RESPONSE.md).

> **Sample data is fictitious.** Dealers, the marketplace, the auction house, listings, prices,
> serial tails and FX rates are invented to exercise the method. Reference numbers are real; their
> specifications are stored as *pending* claims until checked against captured manufacturer pages.

## Run it

Python 3.11+, standard library only (SQLite). `pytest` for the tests.

```bash
cd crown-index
python -m crown_index demo --out site        # ingest, dedupe, value, write site/index.html
python -m crown_index search "Wimbledon Oyster under \$14k"
python -m crown_index search "wimbeldon jubilee"
python -m crown_index search "126610 green"
python -m pytest -q                          # 27 acceptance tests
```

Open `site/index.html`. The pages are static, need no server, and work on a phone.

## What the demo shows

| Brief requirement | Where to see it |
|---|---|
| Same watch from several sources, deduplication decision | `site/dedup.html`: Dealer A `A-1001` = Marketplace B `B-77001` (serial tail, photos, card month all agree, score 1.20). `B-77003` has near-identical photos and the same card month but a different seller and no serial, so it goes to **review and stays distinct** (score 0.40). |
| Exact pages for 126334-0021 (Oyster) and 126334-0022 (Jubilee) | `site/ref/126334-0021.html`, `site/ref/126334-0022.html`. Separate comps; a Jubilee sale is rejected on the Oyster page as "different factory configuration", and the reverse. |
| 126334 family as a labelled fallback | Before the correction, 0022 has 4 exact sales (minimum 5), so it shows a **Family fallback estimate** badge, the fallback comps, and a note that the number is not a price for this configuration. |
| Comps table that says when it can't support a value | Every page lists every observation considered, with a decision and reason. Rejections in the sample: different configuration, base-reference-only identity, unsold lot, outside window, unknown buyer's premium, no FX rate for that date, aftermarket dial, worn condition, celebrity-style provenance, and a duplicate report of one sale. |
| An honest insufficient-evidence result | `site/ref/126610LV.html`: one sale. The page refuses to widen to "126610" because that would pool the Starbucks with the 126610LN. |
| Starbucks vs 126610LN vs Hulk | Three base references, never pooled. A dealer listing that says "126610LV" and "Hulk" is held for review instead of being guessed into either market. "126610 green" resolves to LV; bare "126610" stays unresolved. |
| Corrections propagate | A seller submits "B-77015 was a Jubilee". While pending, nothing changes. On approval the listing is re-matched and 0022 moves from fallback to an exact valuation (5 sales). The audit log records each step. |
| Field-level provenance and conflicts | Spec sheets show each field's status, evidence and confidence. Marketplace B claims "300 m" water resistance for a 126334; it shows as an unaccepted conflict next to the 100 m entry. |
| Live ingestion, refresh failures, staleness | Six runs: first pull, an identical re-run that changes nothing, a later pull with a price drop, a sale and a withdrawal, and a failed fetch that is recorded but touches no listing. Source health shows each feed against its freshness target. |
| Alerts that explain themselves | "Under $15,000" fires once per physical watch, not once per listing. "Verified listing ≥ 8% below comps" fires for A-1001 and is suppressed for B-77002 (unverified private seller), with the reason. |
| Reproducible, versioned valuations; backtest | Each stored valuation keeps its methodology version, as-of date and an inputs hash; `reproduce()` recomputes and compares. Event-time backtest on the overview page; the point-in-time version correctly sees nothing, because all the sample was ingested in December. |
| Deal calculator | On exact-valued pages: four exit channels, 0 and 6 months to sell, a 10% price drop, break-even sale price, and the highest purchase price that still clears a target profit. |

## Layout

```
crown_index/
  schema.sql       identity, provenance, market, dedup, valuation and audit tables
  seed.py          reference identities, aliases, sources and licences, methodology v1
  normalize.py     reference parsing (126334-0021, 126334 0021, M126334-0021, 126610 LV), typo matching
  identity.py      resolve a listing to the most specific identity the evidence supports
  ingest.py        three source adapters, idempotent upsert, events, source health
  dedup.py         candidate pairs, scored decisions, reversible merges
  valuation.py     comps evaluation, fallback rules, weighted range, reproduce, backtest
  corrections.py   submission and review
  search.py        query parsing, one-row-per-watch search, explained alerts
  calc.py          deal calculator
  render.py        static pages
  pipeline.py      the scenario end to end
  sample_data/     fictitious source files (see its README)
tests/             acceptance tests, one per requirement above
```

## What would break at production scale

- **Pairwise dedup.** Scoring is O(n²) within a base reference. Production needs blocking keys
  (reference + card year + serial tail), an ANN index over photo embeddings, and a review queue
  with SLAs. Perceptual hashes are also fooled by crops and re-encoding; use learned embeddings, kept
  private where the licence says so.
- **Same-source duplicates** (one dealer listing a watch twice) are not compared at all here.
- **Rule-based identity.** Regexes and a small vocabulary are enough for four references. Thousands
  of vintage references need a curated alias table, per-source mapping rules, and a model that
  proposes matches for a person to confirm, never one that writes identity on its own.
- **Recomputed valuations.** Every page recomputes from raw observations. Production materializes
  comp sets per identity, invalidates them on identity, dedup or FX changes, and recomputes in a
  job queue.
- **FX** must come from a licensed daily source with its own history and corrections.
- **Event time and knowledge time.** Backtests must use `known_at` (point-in-time). The
  event-time result shown is optimistic, and the demo says so.
- **SQLite and static pages** stand in for PostgreSQL, a search index and a web app. The schema
  carries over unchanged; triggers that block audit-log updates become database grants.
- **Thresholds** (5 exact sales, 8 for fallback, 365 days, 180-day half-life) are starting values.
  They need calibrating against a real backtest per liquidity band before anyone relies on the range.
- **No condition adjustment.** v1 excludes fair and poor condition instead of adjusting for it.
  Adjusting needs far more data than this sample.
