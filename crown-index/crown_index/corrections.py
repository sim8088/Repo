"""Submissions and review. Nothing a contributor sends touches the archive until a reviewer approves it."""

from __future__ import annotations

from .db import audit, source_id
from .ingest import rematch

LISTING_FIELDS = {"dial": "dial_text", "bracelet": "bracelet_text", "bezel": "bezel_text", "reference": "ref_text"}


def submit(conn, submitter: str, entity_type: str, entity_id: int, field: str, value: str, evidence_note: str,
           at: str) -> int:
    sid = conn.execute(
        "INSERT INTO submission (submitter, entity_type, entity_id, field, proposed_value, evidence_note, status,"
        " created_at) VALUES (?,?,?,?,?,?,?,?)",
        (submitter, entity_type, entity_id, field, value, evidence_note, "pending", at)).lastrowid
    audit(conn, at, submitter, "submission_received", entity_type, entity_id, field=field, value=value)
    conn.commit()
    return sid


def approve(conn, submission_id: int, reviewer: str, at: str) -> dict:
    s = conn.execute("SELECT * FROM submission WHERE id=?", (submission_id,)).fetchone()
    if s["status"] != "pending":
        raise ValueError(f"submission {submission_id} is already {s['status']}")
    ev = conn.execute("INSERT INTO evidence (source_id, kind, captured_at, note) VALUES (?,?,?,?)",
                      (source_id(conn, "submissions"), "submission", at, s["evidence_note"])).lastrowid
    prior = conn.execute("SELECT id FROM claim WHERE entity_type=? AND entity_id=? AND field=? AND status='accepted'",
                         (s["entity_type"], s["entity_id"], s["field"])).fetchone()
    if prior:
        conn.execute("UPDATE claim SET status='superseded' WHERE id=?", (prior["id"],))
    conn.execute(
        "INSERT INTO claim (entity_type, entity_id, field, value, evidence_id, observed_at, confidence, status,"
        " supersedes_id, reviewed_by, reviewed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (s["entity_type"], s["entity_id"], s["field"], s["proposed_value"], ev, at, "medium", "accepted",
         prior["id"] if prior else None, reviewer, at))
    conn.execute("UPDATE submission SET status='approved', reviewed_by=?, reviewed_at=? WHERE id=?",
                 (reviewer, at, submission_id))
    result = {"submission": submission_id}
    if s["entity_type"] == "listing" and s["field"] in LISTING_FIELDS:
        conn.execute(f"UPDATE listing SET {LISTING_FIELDS[s['field']]}=? WHERE id=?",
                     (s["proposed_value"], s["entity_id"]))
        m = rematch(conn, s["entity_id"], at, actor=reviewer)
        result["rematched_to"] = (m.entity_type, m.entity_id, m.level)
    audit(conn, at, reviewer, "submission_approved", s["entity_type"], s["entity_id"], field=s["field"],
          value=s["proposed_value"], **result)
    conn.commit()
    return result


def reject(conn, submission_id: int, reviewer: str, at: str, reason: str) -> None:
    conn.execute("UPDATE submission SET status='rejected', reviewed_by=?, reviewed_at=? WHERE id=?",
                 (reviewer, at, submission_id))
    audit(conn, at, reviewer, "submission_rejected", "submission", submission_id, reason=reason)
    conn.commit()
