# Crown Index: response to the engineering brief

This answers section 10 of the brief. The work sample it refers to is in this folder (see
[`../README.md`](../README.md)). Every cost below is an **estimate to confirm**, not a quote from a
vendor or data owner. Every named data source is a **target to approach**, not access I have.

---

## 0. The existing prototype

The 599-record Crown Index prototype was not available to me; this repository holds only an
unrelated trading-desk tool. I have not audited it and will not guess at its contents. On day one I
would run it through the migration rules the work sample already implements, then publish the
result as a table per record:

| Bucket | Rule |
|---|---|
| **Usable** | Reference parses to a known base reference and suffix; configuration code present or dial and bracelet both stated; photo licence recorded; price rows have date, currency and fee basis. |
| **Needs verification** | Identity resolves only to the base reference; specs have no cited source; photos lack a licence or show "representative" images as if exact; estimates have no inputs. |
| **Rebuild** | Identity conflicts (nickname vs reference, code vs bracelet); AI-written history with no evidence; prices with no date or currency; any record merging two suffixes. |

Each record keeps its prototype id as an alias, so existing links survive.

## 1. Architecture and the first 90 days

**Stack I would maintain**

| Concern | Choice | Why / what I'd buy |
|---|---|---|
| System of record | PostgreSQL (managed: RDS, Cloud SQL or Neon) | The identity model is relational and needs constraints, transactions and point-in-time recovery. The schema here ports directly. |
| Application | TypeScript (Next.js) for the web, Python for ingestion, matching and pricing | Server-rendered pages for SEO and deep links; Python for data work. One repo, two deployables. |
| Search | Typesense or Elasticsearch / OpenSearch, fed from Postgres | Typo tolerance, facets and aliases out of the box. Postgres stays the truth; search is a projection that can be rebuilt. |
| Jobs | A durable queue (e.g. Temporal Cloud, or Postgres-backed with a library like Procrastinate) | Ingestion needs retries, idempotency and visible failures more than it needs throughput. |
| Images | Object storage (S3 / R2) + an image CDN (Cloudflare Images, imgix) | Buy, don't build. Strip EXIF on upload, keep originals private, and serve only licensed derivatives. |
| Auth | A vendor (Clerk, Auth0 or WorkOS) | MFA, team accounts, SSO for dealers and recovery are not worth building. |
| Ops console | Internal app on the same stack, or Retool for v1 | Review queues for identity, dedup and submissions; source health. |
| Observability | Sentry + a metrics/logs vendor; uptime checks | |
| Infra | Terraform; separate dev, staging and prod accounts owned by your company | You own the accounts, domain, repo and billing from day one. |

Beyond Rolex: brand is already a column on `base_reference`; collection, generation, configuration
and variant are brand-neutral. A new brand needs a reference parser, alias tables and suffix rules.
The model itself does not change.

**First 90 days, building myself**

| Weeks | Deliverable | Demo you can verify |
|---|---|---|
| 1–2 | Prototype audit; source and licence map; schema v1 in Postgres; this work sample hardened | The audit table above; five hard examples modelled (Wimbledon 0021/0022, Starbucks vs LN vs Hulk, a gilt 5513, a COMEX Sea-Dweller, a retailer-signed dial) |
| 3–5 | Editorial tooling: claims, evidence upload, review queue, corrections, merge and unmerge | An editor disputes one dial attribution while the movement stays verified |
| 4–8 | Archive for 3–4 collections (Submariner, Datejust, GMT, Daytona, modern first), with coverage dashboard | Blind identification review on 50 listings |
| 6–10 | Two or three licensed or partner sources live; dedup review queue; price history | Live ingestion, a staged outage, an exact-dial comp set |
| 9–13 | Pricing v1 with point-in-time backtest; watch pages, search, sourcing table; alerts | Backtest report by reference and liquidity band; "insufficient" results shown on purpose |

**Deferred:** marketplace and payments, fractional products, photo-assisted identification, dealer
workspace beyond CSV import, vintage references before 1960, a public index.

## 2. Data acquisition plan

| Priority | Source | Records expected | Path | If declined |
|---|---|---|---|---|
| 1 | Manufacturer product pages and press material | Current configurations, codes, specs, retail prices where shown | Public pages, cited and captured with a date; images only with permission | Cite specs only; use licensed or commissioned photography |
| 1 | 3–5 pilot dealers | Stock, asks, sold prices, real photos | Data agreement; import their existing feed or CSV unchanged | Plenty of dealers exist; this is the most replaceable input |
| 1 | Major auction houses (e.g. Phillips, Christie's, Sotheby's, Bonhams, Antiquorum) | Hammer, premium, estimates, condition and provenance for vintage | Licence results for valuation use; check each site's terms before any automated collection | Manual research entry with citations for high-value lots; smaller houses; aggregators |
| 2 | Large marketplaces (e.g. Chrono24, eBay) | Asks volume, some sold data | Partner or affiliate programmes; eBay's public APIs for active listings (sold-data access is restricted and needs approval) | Link-out cards from user-supplied URLs; dealer feeds carry the asks |
| 2 | Price-data vendors (e.g. WatchCharts) | Historical price series | Licence | Build history from our own observations over time |
| 3 | Reference books and collector archives | Vintage variants, dial marks, production ranges | License excerpts or commission researchers; cite rather than copy | Editorial research with primary-source citations |
| 3 | User submissions | Corrections, provenance documents | Contributor terms; review queue | — |

Every source gets a row with its licence, what may be published, and a freshness target. Those
flags are enforced at render time; the sample already does this for photos.

## 3. Sample schema and data flow: a Wimbledon listing

The schema is [`crown_index/schema.sql`](../crown_index/schema.sql). One listing, as the demo runs it:

1. **Ingest.** Marketplace B sends `B-77001 "ROLEX DATEJUST 41 WIMBLEDON 126334 OYSTER BRACELET"`, dial
   typed as "wimbeldon". The adapter normalizes it. `listing` is upserted by (source, id) with a
   content hash, so a re-run changes nothing. An `ask` observation and a `created` event are written.
2. **Identity.** `126334` has three configurations. The dial fuzzy-matches "wimbledon" and the
   bracelet is "oyster". Exactly one configuration fits, so the listing resolves to **126334-0021**
   at medium confidence, and the note says it was inferred. Without the bracelet it would stop at
   the base reference.
3. **Dedup.** Paired with Dealer A `A-1001` (same base reference, compatible configuration): serial
   tail A7Q2 in both (+0.50), identical photo hash (+0.40), same card month (+0.15), same seller
   (+0.10), prices within 5% (+0.05) gives 1.20, so **same**. Both listings now point to one `watch`;
   the merged watch row keeps `merged_into` and can be restored.
4. **Valuation.** The 0021 page counts this watch's asks once. Six confirmed sales pass the
   methodology, so the value is $15,950 (range $15,880–16,200; sample figures). A Dealer A sale
   reported again on Marketplace B is rejected as the same transaction.
5. **Alert.** "Verified 0021 listing ≥ 8% below comps" fires: the $14,500 ask is 9.1% below $15,950.
   The text gives the comp count and methodology version. The private UK listing at 13% below is
   suppressed with the reason "seller not verified".
6. **Audit.** Ingestion runs, dedup decisions, identity changes, submissions and approvals are
   written to an append-only `audit_log`. The stored valuation keeps its inputs hash and
   methodology version, so it can be reproduced later.

## 4. Pricing methodology

**Common modern watch with ample sales (126334-0021).** Confirmed transactions only, within 365
days, for the exact configuration. Exclude unsold lots, modified or non-original watches, unusual
provenance, poor condition, hammer prices with an unknown premium, and observations with no FX rate
for their own date. Remove duplicate reports of one transaction using the physical-watch link.
Convert to USD at the observation date and keep the original amount. Take a recency-weighted median
(180-day half-life) and a weighted P20–P80 range. Show asks, liquidity and the ask/value gap beside
it, never inside it. Next versions: condition and full-set adjustments learned from paired data,
dealer vs private and auction vs marketplace splits, and a range calibrated so roughly 60% of
backtest sales land inside it.

**Vintage commission with two auction appearances.** No median. Two sales is not a market. The page
shows both results with full context (date, house, all-in price, condition, provenance) and, if
useful, an index-adjusted restatement of each to today, built from the most similar liquid
reference family and labelled as such. The status is "insufficient for a statistical value". If a
number is needed, it is an **expert estimate** with an author, a date and stated reasoning, stored
as a `dealer_quote` / `estimate` observation, and never mixed into ordinary comps. A celebrity-owned
Daytona follows the same path.

**Always:** versioned methodology with an effective date; stored inputs; point-in-time backtests
reporting error by reference, price band and liquidity; explicit fallback labels; and a refusal when
the evidence fails.

## 5. Three relevant products shipped

This section is about the candidate's own history, so I can't answer it. A candidate should list
what they personally designed and coded, with links or references you can check.

## 6. Phased quote

These figures are planning ranges that **must be confirmed**. Build work is separate from recurring
costs; partner-gated milestones are marked.

| Milestone | Build (people) | Duration | Gated by |
|---|---|---|---|
| Discovery and feasibility | 1 senior engineer | 2–3 wks | — |
| Rolex foundation | 1 engineer + 1 part-time designer + 1–2 researchers / editors | 2–3 months | Photo licensing |
| Market data and sourcing | 1–2 engineers | 2–3 months | **Auction and marketplace licences** |
| Portfolio and dealer tools | 1–2 engineers + designer | 2 months | Pilot dealers |
| Marketplace pilot | 2–3 engineers, ops lead, support, security review | 4–6 months | **Payments, authentication, insurance and shipping partners; counsel** |
| Fractional feasibility | Counsel, operating partners; 1 engineer for the simulator | Study 1–2 months | **Explicit approval gate** |

Recurring costs to price with vendors: cloud and database (small at launch), search hosting, image
CDN, auth, monitoring, data licences (likely the largest line, and unknown until negotiated),
editorial research, and, for the marketplace, payments fees, insurance, authentication and support
staff.

**What one strong engineer can build personally:** the identity model, ingestion framework,
editorial tools, search, pricing v1 and the core pages, i.e. milestones 1–3 minus the research
labour. **Specialists:** watch researchers and editors (the archive is mostly their work), a product
designer, a security reviewer before handling money, payments and compliance specialists, and
counsel.

## 7. The biggest risks, and where the brief is optimistic

1. **Data access is the critical path, not engineering.** Sold prices and auction archives are the
   product, and their owners have reasons to say no. Test this first: secure two licences before
   building the market terminal.
2. **"Every publicly documented Rolex"** is a research programme measured in researcher-years, not
   a feature. Scope by collection and decade, publish coverage honestly, and accept long tails of
   "needs research".
3. **Thin markets.** Most exact configurations will not have five clean sales a year. Expect
   "insufficient" or "fallback" to be the common answer outside the top references. The product
   has to make that look like rigour, not failure.
4. **Photo rights.** Exact photos for every configuration needs licensed or commissioned
   photography. Marketplace photos usually cannot be republished.
5. **Marketplace and fractional ownership** are each separate regulated businesses. Fractional
   interests in a watch may be securities. Keep both behind the approval gate the brief describes,
   and don't let the roadmap assume they launch.
6. **Liability for valuations.** Published ranges will be used in disputes, insurance and lending.
   Terms, methodology disclosure and "insufficient" results are product requirements, not legal
   footnotes.
7. **AI-generated content.** It is useful for proposing matches and drafting summaries for an
   editor. It must never publish identity, history or provenance on its own.

**Assumptions I'd test before spending heavily:** that two or three price sources will license
sold data on workable terms; that collectors will pay for (or dealers will trade data for) research
tools before a marketplace exists; and how many references actually clear the five-sale threshold,
which I would measure from the first licensed feed.
