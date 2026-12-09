"""SQLite connection helpers, audit log and small shared utilities."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA.read_text())


def stable_hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def audit(conn, at: str, actor: str, action: str, entity_type: str | None = None,
          entity_id: int | None = None, **detail) -> None:
    conn.execute(
        "INSERT INTO audit_log (at, actor, action, entity_type, entity_id, detail_json) VALUES (?,?,?,?,?,?)",
        (at, actor, action, entity_type, entity_id, json.dumps(detail, sort_keys=True, default=str)),
    )


def source_id(conn, key: str) -> int:
    row = conn.execute("SELECT id FROM source WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise KeyError(f"unknown source {key!r}")
    return row["id"]


def listing_by_source_id(conn, source_key: str, source_listing_id: str):
    return conn.execute(
        "SELECT l.* FROM listing l JOIN source s ON s.id = l.source_id WHERE s.key = ? AND l.source_listing_id = ?",
        (source_key, source_listing_id),
    ).fetchone()


def entity_label(conn, entity_type: str | None, entity_id: int | None) -> str:
    if entity_type == "configuration":
        r = conn.execute("SELECT display_name FROM configuration WHERE id=?", (entity_id,)).fetchone()
        return r["display_name"] if r else "?"
    if entity_type == "base_reference":
        r = conn.execute("SELECT display_name FROM base_reference WHERE id=?", (entity_id,)).fetchone()
        return r["display_name"] if r else "?"
    return "unresolved"


def base_reference_of(conn, entity_type: str | None, entity_id: int | None) -> int | None:
    if entity_type == "base_reference":
        return entity_id
    if entity_type == "configuration":
        r = conn.execute("SELECT base_reference_id FROM configuration WHERE id=?", (entity_id,)).fetchone()
        return r["base_reference_id"] if r else None
    return None
