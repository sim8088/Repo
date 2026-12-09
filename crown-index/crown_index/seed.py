"""Reference data for the work sample: identities, aliases, sources, methodology.

Specification values below were entered from reference knowledge, not from a captured manufacturer
page. They are stored as *pending* claims and render with a "pending capture" badge until an editor
attaches the manufacturer evidence and accepts them. That is the intended workflow, not a shortcut.
"""

from __future__ import annotations

import json

from .valuation import METHODOLOGY_V1

NOW = "2026-12-01T00:00:00Z"

SOURCES = [
    # key, name, kind, tier, license, may_publish_prices, may_publish_photos, freshness_hours
    ("manufacturer", "Manufacturer catalogue (capture pending)", "manufacturer", 1,
     "Public product pages; specs may be cited, renders need permission", 0, 0, 24 * 30),
    ("editorial", "Crown Index editorial entry (unverified)", "reference_guide", 3,
     "Internal", 0, 0, 24 * 365),
    ("dealer_a", "Sample Dealer A (fictitious)", "dealer_feed", 2,
     "SAMPLE pilot data agreement: prices publishable, photos publishable with credit", 1, 1, 24),
    ("market_b", "Sample Marketplace B (fictitious)", "marketplace", 3,
     "SAMPLE approved API: prices publishable with link-back, photos not publishable", 1, 0, 12),
    ("auction_c", "Sample Auction House C (fictitious)", "auction_house", 2,
     "SAMPLE results licence: results usable for valuation, lot photos not publishable", 1, 0, 24 * 7),
    ("submissions", "Collector and dealer submissions", "user_submission", 4,
     "Contributor terms", 0, 0, 24 * 365),
]

# (number, suffix, display_name, slug, collection, generation, start, end, spec claims)
BASE_REFERENCES = [
    ("126334", "", "Datejust 41 126334", "126334", "Datejust", "Datejust 41 (calibre 3235)", 2017, None, {
        "case_diameter": "41 mm",
        "case_material": "Oystersteel with 18 ct white gold fluted bezel (White Rolesor)",
        "bezel": "Fluted, 18 ct white gold",
        "caliber": "3235",
        "winding": "Self-winding (Perpetual)",
        "power_reserve": "Approximately 70 hours",
        "crystal": "Sapphire with Cyclops lens over the date",
        "crown": "Twinlock",
        "water_resistance": "100 m",
        "introduced": "2017",
    }),
    ("126610", "LV", "Submariner Date 126610LV (\"Starbucks\")", "126610LV", "Submariner",
     "Submariner Date 41 (calibre 3235)", 2020, None, {
        "case_diameter": "41 mm",
        "case_material": "Oystersteel",
        "bezel": "Unidirectional, green Cerachrom insert",
        "dial": "Black",
        "caliber": "3235",
        "water_resistance": "300 m",
        "introduced": "2020",
    }),
    ("126610", "LN", "Submariner Date 126610LN", "126610LN", "Submariner",
     "Submariner Date 41 (calibre 3235)", 2020, None, {
        "case_diameter": "41 mm",
        "case_material": "Oystersteel",
        "bezel": "Unidirectional, black Cerachrom insert",
        "dial": "Black",
        "caliber": "3235",
        "water_resistance": "300 m",
        "introduced": "2020",
    }),
    ("116610", "LV", "Submariner Date 116610LV (\"Hulk\")", "116610LV", "Submariner",
     "Submariner Date 40 (calibre 3135, ceramic)", 2010, 2020, {
        "case_diameter": "40 mm",
        "case_material": "Oystersteel",
        "bezel": "Unidirectional, green Cerachrom insert",
        "dial": "Green",
        "caliber": "3135",
        "water_resistance": "300 m",
        "production": "2010 to 2020",
    }),
]

# (base slug, config_code, dial, bracelet, bezel, display_name, slug, spec claims)
CONFIGURATIONS = [
    ("126334", "0021", "wimbledon", "oyster", "fluted",
     "Datejust 41 126334-0021, Wimbledon dial, Oyster bracelet", "126334-0021", {
         "dial": "Slate with green Roman numerals (\"Wimbledon\")",
         "bracelet": "Oyster, three-piece solid links",
         "clasp": "Oysterclasp with Easylink comfort extension",
     }),
    ("126334", "0022", "wimbledon", "jubilee", "fluted",
     "Datejust 41 126334-0022, Wimbledon dial, Jubilee bracelet", "126334-0022", {
         "dial": "Slate with green Roman numerals (\"Wimbledon\")",
         "bracelet": "Jubilee, five-piece links",
         "clasp": "Oysterclasp with Easylink comfort extension",
     }),
    # Kept deliberately incomplete: the configuration code has not been researched yet.
    ("126334", None, "blue", "jubilee", "fluted",
     "Datejust 41 126334, blue dial, Jubilee bracelet (code to be researched)", "126334-blue-jubilee", {
         "dial": "Blue",
         "bracelet": "Jubilee",
     }),
    ("126610LV", None, "black", "oyster", "green",
     "Submariner Date 126610LV, black dial, green bezel", "126610LV-std", {}),
    ("126610LN", None, "black", "oyster", "black",
     "Submariner Date 126610LN, black dial, black bezel", "126610LN-std", {}),
    ("116610LV", None, "green", "oyster", "green",
     "Submariner Date 116610LV, green dial, green bezel", "116610LV-std", {}),
]

# Nicknames that point at one base reference. "Wimbledon" is a dial, not a reference, so it is an
# attribute alias: it narrows to a dial but never chooses between the Oyster and Jubilee versions.
NICKNAMES = [
    ("starbucks", "126610LV"),
    ("hulk", "116610LV"),
]

ATTRIBUTE_ALIASES = [
    ("wimbledon", "dial", "wimbledon"),
    ("slate green roman", "dial", "wimbledon"),
    ("slate", "dial", "wimbledon"),
    ("oyster", "bracelet", "oyster"),
    ("jubilee", "bracelet", "jubilee"),
    ("blue", "dial", "blue"),
    ("black", "dial", "black"),
    ("green", "dial", "green"),
]


def seed(conn) -> None:
    for key, name, kind, tier, lic, pp, ph, fresh in SOURCES:
        conn.execute(
            "INSERT INTO source (key,name,kind,tier,license,may_publish_prices,may_publish_photos,"
            "freshness_target_hours) VALUES (?,?,?,?,?,?,?,?)",
            (key, name, kind, tier, lic, pp, ph, fresh),
        )
    brand = conn.execute("INSERT INTO brand (name) VALUES ('Rolex')").lastrowid
    editorial = conn.execute("SELECT id FROM source WHERE key='editorial'").fetchone()["id"]
    ev = conn.execute(
        "INSERT INTO evidence (source_id, kind, captured_at, note) VALUES (?,?,?,?)",
        (editorial, "reference_knowledge", NOW,
         "Entered from reference knowledge. Attach the captured manufacturer page and accept before publishing."),
    ).lastrowid

    collections: dict[str, int] = {}
    generations: dict[str, int] = {}
    base_ids: dict[str, int] = {}
    for number, suffix, display, slug, coll, gen, start, end, specs in BASE_REFERENCES:
        if coll not in collections:
            collections[coll] = conn.execute(
                "INSERT INTO collection (brand_id, name) VALUES (?,?)", (brand, coll)).lastrowid
        if gen not in generations:
            generations[gen] = conn.execute(
                "INSERT INTO generation (collection_id, name, start_year, end_year) VALUES (?,?,?,?)",
                (collections[coll], gen, start, end)).lastrowid
        bid = conn.execute(
            "INSERT INTO base_reference (brand_id, generation_id, number, suffix, display_name, slug) "
            "VALUES (?,?,?,?,?,?)", (brand, generations[gen], number, suffix, display, slug)).lastrowid
        base_ids[slug] = bid
        for alt in {number + suffix, f"{number} {suffix}".strip(), f"m{number}{suffix}"}:
            conn.execute("INSERT OR IGNORE INTO alias (alias, kind, entity_type, entity_id) VALUES (?,?,?,?)",
                         (alt.lower(), "alt_format", "base_reference", bid))
        _claims(conn, "base_reference", bid, specs, ev)

    for base_slug, code, dial, bracelet, bezel, display, slug, specs in CONFIGURATIONS:
        cid = conn.execute(
            "INSERT INTO configuration (base_reference_id, config_code, dial, bracelet, bezel, display_name, slug) "
            "VALUES (?,?,?,?,?,?,?)", (base_ids[base_slug], code, dial, bracelet, bezel, display, slug)).lastrowid
        _claims(conn, "configuration", cid, specs, ev)

    for nick, slug in NICKNAMES:
        conn.execute("INSERT INTO alias (alias, kind, entity_type, entity_id) VALUES (?,?,?,?)",
                     (nick, "nickname", "base_reference", base_ids[slug]))
    for text, field, value in ATTRIBUTE_ALIASES:
        conn.execute("INSERT INTO alias (alias, kind, entity_type, attr_field, attr_value) VALUES (?,?,?,?,?)",
                     (text, "attribute", "attribute", field, value))

    conn.execute(
        "INSERT INTO methodology (version, effective_from, params_json, description) VALUES (?,?,?,?)",
        ("v1", "2026-12-01", json.dumps(METHODOLOGY_V1, sort_keys=True),
         "Confirmed transactions only, exact configuration first, labelled fallback to the base reference, "
         "never across reference suffixes. Recency-weighted median and P20-P80 range in USD at the "
         "observation-date FX rate."),
    )


def _claims(conn, entity_type: str, entity_id: int, specs: dict, evidence_id: int) -> None:
    for field, value in specs.items():
        conn.execute(
            "INSERT INTO claim (entity_type, entity_id, field, value, evidence_id, observed_at, confidence, status) "
            "VALUES (?,?,?,?,?,?,?,?)", (entity_type, entity_id, field, value, evidence_id, NOW, "medium", "pending"))
