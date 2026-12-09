"""Reference parsing, text normalization and typo-tolerant vocabulary matching."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Letter suffixes that are part of a Rolex reference. A suffix glued to the number ("126610LV") is
# always taken; one separated by a space is taken only if it is in this list, so "126334 blue"
# never becomes reference "126334BLUE".
KNOWN_SUFFIXES = {"LN", "LV", "LB", "BLNR", "BLRO", "GRNR", "CHNR", "VTNR", "DB", "TBR", "RBR",
                  "SATS", "SABR", "LNDR", "NG", "G", "RBOW"}

_REF = re.compile(
    r"(?<![A-Za-z0-9])[Mm]?(?P<num>\d{4,6})"
    r"(?:(?P<glued>[A-Za-z]{1,4})|\s+(?P<spaced>[A-Za-z]{1,4}))?"
    r"(?:\s*[-./]\s*(?P<code>\d{4})|\s+(?P<code2>\d{4}))?"
    r"(?![A-Za-z0-9])"
)


@dataclass(frozen=True)
class RefToken:
    number: str
    suffix: str
    config_code: str | None

    @property
    def base(self) -> str:
        return self.number + self.suffix


def parse_references(text: str | None) -> list[RefToken]:
    """Find reference-looking tokens: 126334-0021, 126334 0021, M126334-0021, 126610LV, 126610 LV."""
    if not text:
        return []
    out: list[RefToken] = []
    for m in _REF.finditer(text):
        num = m.group("num")
        suffix = (m.group("glued") or "").upper()
        spaced = (m.group("spaced") or "").upper()
        if spaced and spaced in KNOWN_SUFFIXES:
            suffix = spaced
        elif spaced:
            # "126334 Wimbledon" style: the word is not a suffix. Re-scan without it.
            suffix = ""
        code = m.group("code") or m.group("code2")
        if spaced and not suffix and code is None:
            code = None
        # Four-digit numbers are vintage references or years; years are not references.
        if len(num) == 4 and 1900 <= int(num) <= 2100 and not suffix and code is None:
            continue
        out.append(RefToken(num, suffix, code))
    return out


def norm_text(s: str | None) -> str:
    s = (s or "").lower()
    s = s.replace("oyster perpetual", " ").replace("oystersteel", " ").replace("oysterflex", " rubberstrap ")
    s = re.sub(r"[^a-z0-9$.,<>\s-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def edit_distance(a: str, b: str) -> int:
    """Optimal string alignment distance (Levenshtein plus adjacent transpositions)."""
    la, lb = len(a), len(b)
    d = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        d[i][0] = i
    for j in range(lb + 1):
        d[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[la][lb]


def fuzzy_equal(token: str, word: str) -> bool:
    if token == word:
        return True
    if len(word) < 5 or abs(len(token) - len(word)) > 2:
        return False
    limit = 1 if len(word) < 8 else 2
    return edit_distance(token, word) <= limit


def find_phrase(text: str, phrase: str) -> bool:
    """True if `phrase` occurs in `text`, allowing a typo in each word of five letters or more."""
    tokens = text.split()
    words = phrase.split()
    for i in range(len(tokens) - len(words) + 1):
        if all(fuzzy_equal(tokens[i + k], w) for k, w in enumerate(words)):
            return True
    return False


_COLOR = r"(black|green|blue|white|silver|slate|grey|gray|champagne)"


def extract_attributes(vocab: list[tuple[str, str, str]], title: str | None = None,
                       dial: str | None = None, bracelet: str | None = None,
                       bezel: str | None = None) -> tuple[dict[str, str], list[str]]:
    """Return ({field: value}, notes). Dedicated fields win; a disagreement with the title is noted.

    vocab: (alias text, field, normalized value), e.g. ("wimbledon", "dial", "wimbledon").
    """
    notes: list[str] = []
    found: dict[str, str] = {}

    def lookup(text: str, field: str, allow_colors: bool) -> str | None:
        text = norm_text(text)
        if not text:
            return None
        for alias, f, value in sorted(vocab, key=lambda v: -len(v[0])):
            if f != field:
                continue
            if not allow_colors and alias in {"black", "green", "blue", "slate"}:
                continue
            if find_phrase(text, alias):
                return value
        return None

    if dial:
        found["dial"] = lookup(dial, "dial", True) or norm_text(dial)
    if bracelet:
        found["bracelet"] = lookup(bracelet, "bracelet", True) or norm_text(bracelet)
    if bezel:
        m = re.search(_COLOR, norm_text(bezel))
        found["bezel"] = m.group(1) if m else norm_text(bezel)

    t = norm_text(title)
    title_attrs: dict[str, str] = {}
    if t:
        for field in ("dial", "bracelet"):
            v = lookup(t, field, allow_colors=False)
            if v:
                title_attrs[field] = v
        m = re.search(_COLOR + r"\s+(bezel|ceramic|cerachrom|insert)", t)
        if m:
            title_attrs["bezel"] = m.group(1)
        m = re.search(_COLOR + r"\s+dial", t)
        if m and "dial" not in title_attrs:
            title_attrs["dial"] = m.group(1)

    for field, value in title_attrs.items():
        if field not in found:
            found[field] = value
        elif found[field] != value:
            notes.append(f"title says {field}={value!r} but the {field} field says {found[field]!r}")
    return found, notes


_PRICE_UNITS = {"k": 1_000, "m": 1_000_000}


def parse_budget(query: str) -> tuple[float | None, str]:
    """Pull "under $14k" / "below 15,000" / "<15k" out of a query. Returns (cap, remaining text)."""
    m = re.search(r"(under|below|less than|max|<)\s*\$?\s*([\d.,]+)\s*([km])?", query, re.I)
    if not m:
        return None, query
    value = float(m.group(2).replace(",", ""))
    if m.group(3):
        value *= _PRICE_UNITS[m.group(3).lower()]
    return value, (query[: m.start()] + query[m.end():]).strip()
