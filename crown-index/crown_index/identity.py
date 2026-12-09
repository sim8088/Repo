"""Identity resolution: attach a listing to the most specific record the evidence supports.

Rules, in order:
1. An explicit reference (with suffix) beats a nickname. If they disagree ("126610LV ... Hulk"),
   the listing is held for review instead of being guessed into either market.
2. A reference number that exists with several suffixes (126610 -> LV or LN) is resolved only by an
   explicit attribute (green bezel -> LV). Otherwise it stays unresolved.
3. A configuration code (-0021) resolves the configuration, then attributes are checked against it.
4. Without a code, a configuration is inferred only when dial AND bracelet are both stated and
   exactly one configuration fits, or the reference has only one configuration on record.
   "126334 Wimbledon" with no bracelet stays at the base reference: it might be either bracelet.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .normalize import extract_attributes, find_phrase, norm_text, parse_references


@dataclass
class Match:
    entity_type: str | None
    entity_id: int | None
    level: str                       # configuration | base_reference | unresolved
    confidence: str                  # high | medium | low
    status: str                      # auto | needs_review
    notes: list[str] = field(default_factory=list)
    attributes: dict[str, str] = field(default_factory=dict)


def vocabulary(conn) -> list[tuple[str, str, str]]:
    return [(r["alias"], r["attr_field"], r["attr_value"])
            for r in conn.execute("SELECT alias, attr_field, attr_value FROM alias WHERE kind='attribute'")]


def resolve(conn, *, ref_text: str | None, title: str | None, dial: str | None = None,
            bracelet: str | None = None, bezel: str | None = None) -> Match:
    attrs, notes = extract_attributes(vocabulary(conn), title=title, dial=dial, bracelet=bracelet, bezel=bezel)
    review = bool(notes)

    # 1. References: the dedicated field first, then the title.
    tokens = parse_references(ref_text) or parse_references(title)
    text = norm_text(" ".join(x for x in (title, ref_text) if x))
    nick = _nickname(conn, text)

    base = None
    code = None
    for tok in tokens:
        rows = conn.execute("SELECT * FROM base_reference WHERE number=?", (tok.number,)).fetchall()
        if not rows:
            continue
        code = tok.config_code
        if tok.suffix:
            base = next((r for r in rows if r["suffix"] == tok.suffix), None)
            if base is None:
                notes.append(f"reference {tok.base} is not in the archive yet")
                return Match(None, None, "unresolved", "low", "needs_review", notes, attrs)
        elif len(rows) == 1:
            base = rows[0]
        else:
            base = _suffix_from_attributes(conn, rows, attrs)
            if base is None:
                if nick is not None and nick["number"] == tok.number:
                    base = nick
                    notes.append(f"suffix inferred from nickname {nick['_alias']!r}")
                else:
                    options = ", ".join(r["number"] + r["suffix"] for r in rows)
                    notes.append(f"{tok.number} without a suffix could be {options}; nothing in the listing decides it")
                    return Match(None, None, "unresolved", "low", "needs_review", notes, attrs)
            else:
                notes.append(f"suffix {base['suffix']} inferred from bezel={attrs.get('bezel')!r}")
        break

    if base is not None and nick is not None and nick["id"] != base["id"]:
        notes.append(f"nickname {nick['_alias']!r} means {nick['display_name']} but the reference says "
                     f"{base['number']}{base['suffix']}; held for review, not merged into either market")
        review = True
    if base is None and nick is not None:
        base = nick
        notes.append(f"reference taken from nickname {nick['_alias']!r} only")
        confidence_floor = "medium"
    else:
        confidence_floor = "high"

    if base is None:
        notes.append("no known reference found")
        return Match(None, None, "unresolved", "low", "needs_review", notes, attrs)

    configs = conn.execute("SELECT * FROM configuration WHERE base_reference_id=?", (base["id"],)).fetchall()
    status = "needs_review" if review else "auto"

    # 3. Explicit configuration code.
    if code:
        cfg = next((c for c in configs if c["config_code"] == code), None)
        if cfg is None:
            notes.append(f"configuration code {code} is not on record for {base['display_name']}")
            return Match("base_reference", base["id"], "base_reference", "medium", "needs_review", notes, attrs)
        clash = [f for f in ("dial", "bracelet") if f in attrs and attrs[f] != cfg[f]]
        if clash:
            notes.append(f"code -{code} is {cfg['display_name']} but the listing says "
                         + ", ".join(f"{f}={attrs[f]!r}" for f in clash))
            return Match("configuration", cfg["id"], "configuration", "low", "needs_review", notes, attrs)
        return Match("configuration", cfg["id"], "configuration", _min(confidence_floor, "high"), status,
                     notes, attrs)

    # 4. Infer from attributes.
    if len(configs) == 1:
        cfg = configs[0]
        clash = [f for f in ("dial", "bracelet", "bezel") if f in attrs and cfg[f] and attrs[f] != cfg[f]]
        if clash:
            notes.append("listing attributes disagree with the only configuration on record: "
                         + ", ".join(f"{f}={attrs[f]!r}" for f in clash))
            status = "needs_review"
        return Match("base_reference", base["id"], "base_reference", _min(confidence_floor, "high"), status,
                     notes, attrs)

    fits = [c for c in configs
            if all(attrs.get(f) in (None, c[f]) for f in ("dial", "bracelet"))]
    if "dial" in attrs and "bracelet" in attrs and len(fits) == 1:
        notes.append(f"configuration inferred from dial={attrs['dial']!r} and bracelet={attrs['bracelet']!r}")
        return Match("configuration", fits[0]["id"], "configuration", _min(confidence_floor, "medium"), status,
                     notes, attrs)
    if not fits:
        notes.append("no configuration on record matches " +
                     ", ".join(f"{k}={v!r}" for k, v in attrs.items()) + "; needs research")
    else:
        missing = [f for f in ("dial", "bracelet") if f not in attrs]
        notes.append(f"{len(fits)} configurations fit; " +
                     (f"{' and '.join(missing)} not stated" if missing else "attributes do not single one out"))
    return Match("base_reference", base["id"], "base_reference", _min(confidence_floor, "high"), status,
                 notes, attrs)


def _nickname(conn, text: str):
    for r in conn.execute(
            "SELECT a.alias, b.* FROM alias a JOIN base_reference b ON b.id = a.entity_id "
            "WHERE a.kind='nickname' AND a.entity_type='base_reference'"):
        if find_phrase(text, r["alias"]):
            d = dict(r)
            d["_alias"] = r["alias"]
            return d
    return None


def _suffix_from_attributes(conn, rows, attrs):
    """126610 + green bezel -> 126610LV. Only a stated bezel colour decides it."""
    bezel = attrs.get("bezel")
    if not bezel:
        return None
    hits = []
    for r in rows:
        cfgs = conn.execute("SELECT bezel FROM configuration WHERE base_reference_id=?", (r["id"],)).fetchall()
        if any(c["bezel"] == bezel for c in cfgs):
            hits.append(r)
    return hits[0] if len(hits) == 1 else None


_RANK = {"low": 0, "medium": 1, "high": 2}


def _min(a: str, b: str) -> str:
    return a if _RANK[a] <= _RANK[b] else b
