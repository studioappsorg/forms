"""Submissions: the answers people sent. Writes happen inside the caller's transaction."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..db import now
from ..definition import Definition
from ..errors import not_found
from ..ids import new_id
from ..validate import Answer, contact_details, display


def create(
    conn: sqlite3.Connection,
    *,
    form_id: str,
    version: int,
    definition: Definition,
    answers: dict[str, Answer],
    ip: str | None = None,
    user_agent: str = "",
    referrer: str = "",
    status: str = "new",
    spam_reason: str = "",
) -> str:
    submission_id = new_id("submission")
    contact = contact_details(definition, answers)
    search = " ".join(display(v) for v in answers.values() if v not in (None, "", [])).lower()
    stamp = now()
    conn.execute(
        "INSERT INTO submissions (id, form_id, version, status, answers, name, email, search, ip, user_agent,"
        " referrer, spam_reason, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            submission_id,
            form_id,
            version,
            status,
            json.dumps(answers),
            contact.get("name", "")[:200],
            contact.get("email", "")[:320],
            search[:20_000],
            ip,
            user_agent[:500],
            referrer[:2000],
            spam_reason,
            stamp,
            stamp,
        ),
    )
    for f in definition.inputs():
        if f.type == "consent" and answers.get(f.key) is True:
            conn.execute(
                "INSERT INTO consent_records (id, submission_id, form_id, version, field_key, wording, email,"
                " ip, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_id("consent"),
                    submission_id,
                    form_id,
                    version,
                    f.key,
                    f.text or f.label,
                    contact.get("email", ""),
                    ip,
                    stamp,
                ),
            )
    return submission_id


def get_row(conn: sqlite3.Connection, submission_id: str, form_id: str | None = None) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM submissions WHERE id = ? AND (? IS NULL OR form_id = ?)",
        (submission_id, form_id, form_id),
    ).fetchone()
    if row is None:
        raise not_found("Submission", submission_id)
    return row


def summary(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "form_id": row["form_id"],
        "version": row["version"],
        "status": row["status"],
        "spam_reason": row["spam_reason"],
        "starred": bool(row["starred"]),
        "name": row["name"],
        "email": row["email"],
        "answers": json.loads(row["answers"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
