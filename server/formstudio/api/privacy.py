"""/api/v1/privacy: answering someone who asks what you hold about them, or asks you to
delete it (the Australian and New Zealand Privacy Acts and the GDPR all give people
that right).

Finds every answer with their email address, whether in a field marked as their email or
anywhere in the answers, across every form.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from pydantic import EmailStr

from .. import uploads
from ..db import now, transaction
from ..deps import Db, ReadKey, WriteKey
from ..repositories import submissions
from ..schemas import Strict, normalise_email

router = APIRouter(prefix="/privacy", tags=["Privacy"])


class Erase(Strict):
    email: EmailStr


def _matching(conn: sqlite3.Connection, email: str) -> list[sqlite3.Row]:
    like = "%" + email.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows: list[sqlite3.Row] = conn.execute(
        "SELECT s.*, f.name AS form_name FROM submissions s JOIN forms f ON f.id = s.form_id"
        " WHERE s.email = ? OR s.search LIKE ? ESCAPE '\\' ORDER BY s.id",
        (email, like),
    ).fetchall()
    return rows


@router.get("/search", summary="How many answers hold an email address")
def search(conn: Db, _: ReadKey, email: Annotated[EmailStr, Query()]) -> dict[str, Any]:
    rows = _matching(conn, normalise_email(email))
    by_form: dict[str, int] = {}
    for r in rows:
        by_form[r["form_name"]] = by_form.get(r["form_name"], 0) + 1
    return {"email": normalise_email(email), "answers": len(rows), "forms": by_form}


@router.get("/export", summary="Everything held about an email address, as JSON")
def export(conn: Db, _: ReadKey, email: Annotated[EmailStr, Query()]) -> JSONResponse:
    address = normalise_email(email)
    out = []
    for r in _matching(conn, address):
        notes = conn.execute(
            "SELECT author, body, created_at FROM submission_notes WHERE submission_id = ? ORDER BY id",
            (r["id"],),
        ).fetchall()
        consents = conn.execute(
            "SELECT field_key, wording, created_at FROM consent_records WHERE submission_id = ? ORDER BY id",
            (r["id"],),
        ).fetchall()
        out.append(
            {
                "form": r["form_name"],
                **submissions.summary(r),
                "ip": r["ip"],
                "consents": [dict(c) for c in consents],
                "notes": [dict(n) for n in notes],
            }
        )
    body = {"email": address, "exported_at": now(), "answers": out}
    return JSONResponse(
        json.loads(json.dumps(body)),
        headers={"Content-Disposition": f'attachment; filename="formstudio-{address}.json"'},
    )


@router.post("/erase", summary="Delete every answer holding an email address")
def erase(body: Erase, request: Request, conn: Db, _: WriteKey) -> dict[str, int]:
    """Their answers, notes, consent records and queued emails are all deleted. This can't be undone."""
    address = normalise_email(body.email)
    with transaction(conn):
        ids = [r["id"] for r in _matching(conn, address)]
        for start in range(0, len(ids), 500):
            chunk = ids[start : start + 500]
            conn.execute(f"DELETE FROM submissions WHERE id IN ({','.join('?' * len(chunk))})", chunk)
        conn.execute("DELETE FROM consent_records WHERE email = ?", (address,))
    uploads.sweep(conn, request.app.state.settings)
    return {"deleted": len(ids)}
