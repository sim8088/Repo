-- Crown Index identity and market schema (SQLite for the work sample; maps 1:1 to PostgreSQL).
--
-- The layers are kept separate on purpose:
--   collection > generation > base_reference > configuration      (what the manufacturer made)
--   variant / special_issue                                          (documented deviations)
--   watch                                                            (one physical object)
--   listing > market_observation                                     (what the market said)
--   source > evidence > claim                                        (how we know)
-- A listing or observation is attached to the most specific identity the evidence supports,
-- never to a guess. Similar names never share a row: 126610LV, 126610LN and 116610LV are three
-- base references and their markets are never pooled.

PRAGMA foreign_keys = ON;

CREATE TABLE brand (
  id   INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

CREATE TABLE collection (
  id       INTEGER PRIMARY KEY,
  brand_id INTEGER NOT NULL REFERENCES brand(id),
  name     TEXT NOT NULL,
  UNIQUE (brand_id, name)
);

-- A meaningful design or movement change within a collection (e.g. Daytona manual / Zenith / in-house).
CREATE TABLE generation (
  id            INTEGER PRIMARY KEY,
  collection_id INTEGER NOT NULL REFERENCES collection(id),
  name          TEXT NOT NULL,
  start_year    INTEGER,
  end_year      INTEGER,
  UNIQUE (collection_id, name)
);

-- Manufacturer reference. The letter suffix is part of identity: 126610LV and 126610LN are different rows.
CREATE TABLE base_reference (
  id            INTEGER PRIMARY KEY,
  brand_id      INTEGER NOT NULL REFERENCES brand(id),
  generation_id INTEGER REFERENCES generation(id),
  number        TEXT NOT NULL,              -- "126610"
  suffix        TEXT NOT NULL DEFAULT '',   -- "LV"
  display_name  TEXT NOT NULL,
  slug          TEXT NOT NULL UNIQUE,       -- stable deep link, never reused
  UNIQUE (brand_id, number, suffix)
);

-- Exact factory configuration. config_code is NULL until it has been researched and captured.
CREATE TABLE configuration (
  id                INTEGER PRIMARY KEY,
  base_reference_id INTEGER NOT NULL REFERENCES base_reference(id),
  config_code       TEXT,                   -- "0021"
  dial              TEXT NOT NULL,          -- normalized attribute key, e.g. "wimbledon"
  bracelet          TEXT NOT NULL,          -- "oyster", "jubilee"
  bezel             TEXT,
  metal             TEXT,
  gem_setting       TEXT,
  display_name      TEXT NOT NULL,
  slug              TEXT NOT NULL UNIQUE,
  UNIQUE (base_reference_id, config_code)
);

-- Documented production change that may share a base reference (dial mark, lume, case, insert, ...).
CREATE TABLE variant (
  id                INTEGER PRIMARY KEY,
  base_reference_id INTEGER NOT NULL REFERENCES base_reference(id),
  configuration_id  INTEGER REFERENCES configuration(id),
  kind              TEXT NOT NULL,          -- dial_mark | lume | case | bezel_insert | bracelet | signature
  name              TEXT NOT NULL,
  origin            TEXT NOT NULL DEFAULT 'factory'
                    CHECK (origin IN ('factory','rolex_service','retailer_signed','aftermarket','modified','disputed'))
);

CREATE TABLE special_issue (
  id                INTEGER PRIMARY KEY,
  base_reference_id INTEGER NOT NULL REFERENCES base_reference(id),
  configuration_id  INTEGER REFERENCES configuration(id),
  kind              TEXT NOT NULL CHECK (kind IN ('military','professional','retailer_signed','corporate_award',
                                                  'government','royal','prototype','unique')),
  name              TEXT NOT NULL
);

-- One physical watch. Every listing creates an origin watch; deduplication merges them with
-- merged_into, which is cleared again if the merge is reversed, so watch ids are permanent links.
CREATE TABLE watch (
  id               INTEGER PRIMARY KEY,
  merged_into      INTEGER REFERENCES watch(id),
  special_issue_id INTEGER REFERENCES special_issue(id),
  created_at       TEXT NOT NULL
);

-- Aliases, nicknames and alternate formats. entity_type: base_reference | configuration | attribute.
CREATE TABLE alias (
  id          INTEGER PRIMARY KEY,
  alias       TEXT NOT NULL,                -- lower case
  kind        TEXT NOT NULL CHECK (kind IN ('nickname','alt_format','attribute')),
  entity_type TEXT NOT NULL,
  entity_id   INTEGER,                      -- NULL for attribute aliases
  attr_field  TEXT,                         -- for attribute aliases: dial | bracelet | bezel
  attr_value  TEXT,
  UNIQUE (alias, entity_type, entity_id, attr_field)
);

CREATE TABLE source (
  id                     INTEGER PRIMARY KEY,
  key                    TEXT NOT NULL UNIQUE,
  name                   TEXT NOT NULL,
  kind                   TEXT NOT NULL CHECK (kind IN ('manufacturer','dealer_feed','marketplace','auction_house',
                                                       'reference_guide','user_submission','fx')),
  tier                   INTEGER NOT NULL,  -- 1 = strongest evidence
  license                TEXT NOT NULL,     -- what the agreement allows; enforced at publish time
  may_publish_prices     INTEGER NOT NULL DEFAULT 0,
  may_publish_photos     INTEGER NOT NULL DEFAULT 0,
  freshness_target_hours INTEGER NOT NULL
);

CREATE TABLE ingestion_run (
  id          INTEGER PRIMARY KEY,
  source_id   INTEGER NOT NULL REFERENCES source(id),
  fetched_at  TEXT NOT NULL,
  status      TEXT NOT NULL CHECK (status IN ('running','ok','failed')),
  n_seen      INTEGER NOT NULL DEFAULT 0,
  n_new       INTEGER NOT NULL DEFAULT 0,
  n_changed   INTEGER NOT NULL DEFAULT 0,
  n_withdrawn INTEGER NOT NULL DEFAULT 0,
  error       TEXT
);

CREATE TABLE evidence (
  id               INTEGER PRIMARY KEY,
  source_id        INTEGER NOT NULL REFERENCES source(id),
  kind             TEXT NOT NULL CHECK (kind IN ('manufacturer_page','catalog','auction_lot','listing','photograph',
                                                 'document','reference_knowledge','submission')),
  url              TEXT,
  source_record_id TEXT,
  captured_at      TEXT,
  note             TEXT
);

-- Field-level provenance. A movement claim can be accepted while a dial claim is disputed.
CREATE TABLE claim (
  id            INTEGER PRIMARY KEY,
  entity_type   TEXT NOT NULL,              -- base_reference | configuration | listing | watch
  entity_id     INTEGER NOT NULL,
  field         TEXT NOT NULL,
  value         TEXT NOT NULL,
  evidence_id   INTEGER NOT NULL REFERENCES evidence(id),
  observed_at   TEXT NOT NULL,
  confidence    TEXT NOT NULL CHECK (confidence IN ('high','medium','low')),
  status        TEXT NOT NULL CHECK (status IN ('pending','accepted','disputed','rejected','superseded')),
  supersedes_id INTEGER REFERENCES claim(id),
  reviewed_by   TEXT,
  reviewed_at   TEXT,
  note          TEXT
);

-- Every record from every source (dealer stock, marketplace ad, auction lot) is a listing.
CREATE TABLE listing (
  id                INTEGER PRIMARY KEY,
  source_id         INTEGER NOT NULL REFERENCES source(id),
  source_listing_id TEXT NOT NULL,          -- preserved forever, even after merges
  url               TEXT,
  title             TEXT NOT NULL,
  raw_json          TEXT NOT NULL,
  content_hash      TEXT NOT NULL,
  -- descriptive fields as normalized by the adapter (raw stays in raw_json)
  ref_text          TEXT,
  dial_text         TEXT,
  bracelet_text     TEXT,
  bezel_text        TEXT,
  seller_name       TEXT,
  seller_type       TEXT CHECK (seller_type IN ('dealer','private','auction_house')),
  seller_verified   INTEGER NOT NULL DEFAULT 0,
  country           TEXT,
  condition         TEXT,
  box               INTEGER,
  papers            INTEGER,
  papers_date       TEXT,                   -- warranty card month, YYYY-MM
  serial_last4      TEXT,                   -- only the tail is ever stored; full serials are not collected
  photo_hash        TEXT,                   -- 64-bit perceptual hash, never the photo itself
  provenance_flag   TEXT,                   -- non-empty => unusual provenance
  original_flag     TEXT,                   -- non-empty => modified / aftermarket / service parts
  status            TEXT NOT NULL CHECK (status IN ('active','sold','unsold','withdrawn')),
  ask_amount        REAL,
  ask_currency      TEXT,
  shipping_usd      REAL,
  first_seen_at     TEXT NOT NULL,
  last_seen_at      TEXT NOT NULL,
  -- identity resolution
  match_entity_type TEXT,                   -- configuration | base_reference | NULL
  match_entity_id   INTEGER,
  match_level       TEXT,                   -- configuration | base_reference | unresolved
  match_confidence  TEXT,
  match_status      TEXT,                   -- auto | needs_review | confirmed
  match_notes       TEXT,
  origin_watch_id   INTEGER NOT NULL REFERENCES watch(id),
  watch_id          INTEGER NOT NULL REFERENCES watch(id),
  UNIQUE (source_id, source_listing_id)
);

CREATE TABLE listing_event (
  id         INTEGER PRIMARY KEY,
  listing_id INTEGER NOT NULL REFERENCES listing(id),
  at         TEXT NOT NULL,
  kind       TEXT NOT NULL CHECK (kind IN ('created','price_change','status_change','identity_change')),
  old_value  TEXT,
  new_value  TEXT
);

-- Asks, sales, hammer results and unsold lots, kept apart by kind. Identity comes from the listing,
-- so a correction to the listing's identity moves its observations with it.
CREATE TABLE market_observation (
  id                INTEGER PRIMARY KEY,
  listing_id        INTEGER NOT NULL REFERENCES listing(id),
  kind              TEXT NOT NULL CHECK (kind IN ('ask','sale','auction_hammer','unsold','dealer_quote','estimate')),
  observed_on       TEXT NOT NULL,          -- YYYY-MM-DD, the date of the event
  known_at          TEXT NOT NULL,          -- when Crown Index learned it (for point-in-time backtests)
  amount            REAL,                   -- original amount, never overwritten
  currency          TEXT,                   -- original currency
  buyer_premium_pct REAL,                   -- auction only; NULL = unknown
  low_estimate      REAL,
  high_estimate     REAL,
  UNIQUE (listing_id, kind, observed_on, amount)
);

CREATE TABLE fx_rate (
  on_date      TEXT NOT NULL,
  currency     TEXT NOT NULL,
  usd_per_unit REAL NOT NULL,
  source       TEXT NOT NULL,
  PRIMARY KEY (on_date, currency)
);

CREATE TABLE dedup_decision (
  id              INTEGER PRIMARY KEY,
  listing_a       INTEGER NOT NULL REFERENCES listing(id),
  listing_b       INTEGER NOT NULL REFERENCES listing(id),
  decision        TEXT NOT NULL CHECK (decision IN ('same','distinct','needs_review')),
  score           REAL NOT NULL,
  features_json   TEXT NOT NULL,
  decided_by      TEXT NOT NULL,            -- "auto:v1" or a reviewer
  decided_at      TEXT NOT NULL,
  reversed_at     TEXT,
  reversed_by     TEXT,
  reversal_reason TEXT
);

CREATE TABLE methodology (
  version        TEXT PRIMARY KEY,
  effective_from TEXT NOT NULL,
  params_json    TEXT NOT NULL,
  description    TEXT NOT NULL
);

-- Stored valuations are reproducible: inputs and methodology version are frozen with the result.
CREATE TABLE valuation (
  id                  INTEGER PRIMARY KEY,
  entity_type         TEXT NOT NULL,
  entity_id           INTEGER NOT NULL,
  methodology_version TEXT NOT NULL REFERENCES methodology(version),
  as_of               TEXT NOT NULL,
  status              TEXT NOT NULL CHECK (status IN ('ok','fallback','insufficient')),
  level               TEXT,
  point_usd           REAL,
  low_usd             REAL,
  high_usd            REAL,
  n_used              INTEGER NOT NULL,
  inputs_json         TEXT NOT NULL,
  inputs_hash         TEXT NOT NULL,
  created_at          TEXT NOT NULL
);

CREATE TABLE submission (
  id             INTEGER PRIMARY KEY,
  submitter      TEXT NOT NULL,
  entity_type    TEXT NOT NULL,
  entity_id      INTEGER NOT NULL,
  field          TEXT NOT NULL,
  proposed_value TEXT NOT NULL,
  evidence_note  TEXT NOT NULL,
  status         TEXT NOT NULL CHECK (status IN ('pending','approved','rejected')),
  created_at     TEXT NOT NULL,
  reviewed_by    TEXT,
  reviewed_at    TEXT
);

-- Append-only. In production this table gets no UPDATE/DELETE grants.
CREATE TABLE audit_log (
  id          INTEGER PRIMARY KEY,
  at          TEXT NOT NULL,
  actor       TEXT NOT NULL,
  action      TEXT NOT NULL,
  entity_type TEXT,
  entity_id   INTEGER,
  detail_json TEXT
);

CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;

CREATE INDEX listing_match ON listing (match_entity_type, match_entity_id);
CREATE INDEX listing_watch ON listing (watch_id);
CREATE INDEX obs_listing ON market_observation (listing_id);
CREATE INDEX claim_entity ON claim (entity_type, entity_id, field);
