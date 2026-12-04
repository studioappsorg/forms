"""/api/v1/forms/{form_id}/submissions: the answers people sent.

Lists are newest first and filter by status, star, date and words in any answer. The CSV
export takes the same filters. Opening a submission doesn't change its status: the web
app marks it read, and scripts can choose.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import Field

from .. import jobs, uploads
from ..db import now, transaction
from ..definition import Definition
from ..deps import Db, Paging, ReadKey, WriteKey
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..repositories import forms, submissions
from ..repositories import settings as settings_repo
from ..repositories.settings import Business
from ..schemas import Strict
from ..validate import display

router = APIRouter(prefix="/forms/{form_id}/submissions", tags=["Submissions"])

Status = Literal["new", "read", "done", "spam"]
View = Literal["inbox", "new", "read", "done", "spam", "starred", "all"]
"""inbox: everything but spam (the default). all: spam too."""


class SubmissionUpdate(Strict):
    status: Status | None = None
    starred: bool | None = None


class Bulk(Strict):
    ids: Annotated[list[str], Field(min_length=1, max_length=500)]
    action: Literal["new", "read", "done", "spam", "star", "unstar", "delete"]


class NoteCreate(Strict):
    body: Annotated[str, Field(min_length=1, max_length=5000)]


class DeleteOlder(Strict):
    days: Annotated[int, Field(ge=1, le=36500)]
    """Delete everything sent more than this many days ago."""


# ---------------------------------------------------------------------------
# Filters


class Filters:
    def __init__(
        self,
        view: View = "inbox",
        q: Annotated[str | None, Query(max_length=200, description="Words in any answer")] = None,
        sent_from: Annotated[
            date | None, Query(alias="from", description="Sent on or after (local date)")
        ] = None,
        sent_to: Annotated[
            date | None, Query(alias="to", description="Sent on or before (local date)")
        ] = None,
    ) -> None:
        self.view, self.q, self.sent_from, self.sent_to = view, q, sent_from, sent_to

    def where(self, conn: sqlite3.Connection, form_id: str) -> tuple[str, list[Any]]:
        sql, args = "form_id = ?", [form_id]
        if self.view == "inbox":
            sql += " AND status != 'spam'"
        elif self.view == "starred":
            sql += " AND starred = 1 AND status != 'spam'"
        elif self.view != "all":
            sql += " AND status = ?"
            args.append(self.view)
        if self.q:
            for word in self.q.lower().split()[:10]:
                sql += " AND search LIKE ? ESCAPE '\\'"
                args.append("%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        zone = local_zone(conn)
        if self.sent_from:
            sql += " AND created_at >= ?"
            args.append(_utc(datetime.combine(self.sent_from, time.min, zone)))
        if self.sent_to:
            sql += " AND created_at < ?"
            args.append(_utc(datetime.combine(self.sent_to + timedelta(days=1), time.min, zone)))
        return sql, args


def local_zone(conn: sqlite3.Connection) -> ZoneInfo:
    return ZoneInfo(settings_repo.get_group(conn, "business", Business).time_zone)


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Reading


def _fields(conn: sqlite3.Connection, form_id: str, version: int) -> list[dict[str, str]]:
    definition = forms.version(conn, form_id, version)
    return [{"key": f.key, "label": f.label or f.key, "type": f.type} for f in definition.inputs()]


def _detail(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    notes = conn.execute(
        "SELECT id, author, body, created_at FROM submission_notes WHERE submission_id = ? ORDER BY id",
        (row["id"],),
    ).fetchall()
    sent = conn.execute(
        "SELECT * FROM jobs WHERE submission_id = ? ORDER BY created_at, id", (row["id"],)
    ).fetchall()
    consents = conn.execute(
        "SELECT field_key, wording, created_at FROM consent_records WHERE submission_id = ? ORDER BY id",
        (row["id"],),
    ).fetchall()
    files = conn.execute(
        "SELECT id, field_key, name, content_type, size FROM files WHERE submission_id = ? ORDER BY id",
        (row["id"],),
    ).fetchall()
    return {
        **submissions.summary(row),
        "files": [dict(f) for f in files],
        "consents": [dict(c) for c in consents],
        "fields": _fields(conn, row["form_id"], row["version"]),
        "notes": [dict(n) for n in notes],
        "jobs": [jobs.public(j) for j in sent],
        "ip": row["ip"],
        "user_agent": row["user_agent"],
        "referrer": row["referrer"],
    }


@router.get("", summary="List submissions")
def list_submissions(
    form_id: str, conn: Db, _: ReadKey, page: Paging, filters: Annotated[Filters, Depends()]
) -> dict[str, Any]:
    forms.get_row(conn, form_id)
    where, args = filters.where(conn, form_id)
    if page.after:
        where += " AND id < ?"
        args.append(page.after)
    rows = conn.execute(
        f"SELECT * FROM submissions WHERE {where} ORDER BY id DESC LIMIT ?", (*args, page.limit + 1)
    ).fetchall()
    result = page.result([submissions.summary(r) for r in rows])
    counts = conn.execute(
        "SELECT status, starred, COUNT(*) AS n FROM submissions WHERE form_id = ? GROUP BY status, starred",
        (form_id,),
    ).fetchall()
    tally = {"inbox": 0, "new": 0, "read": 0, "done": 0, "spam": 0, "starred": 0}
    for c in counts:
        tally[c["status"]] += c["n"]
        if c["status"] != "spam":
            tally["inbox"] += c["n"]
            if c["starred"]:
                tally["starred"] += c["n"]
    result["counts"] = tally
    return result


@router.get("/{submission_id}", summary="One submission, with its notes and the questions it answered")
def get_submission(form_id: str, submission_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return _detail(conn, submissions.get_row(conn, submission_id, form_id))


# ---------------------------------------------------------------------------
# Changing


@router.patch("/{submission_id}", summary="Change status or star")
def update_submission(
    form_id: str, submission_id: str, body: SubmissionUpdate, conn: Db, _: WriteKey
) -> dict[str, Any]:
    with transaction(conn):
        submissions.get_row(conn, submission_id, form_id)
        if body.status is not None:
            conn.execute("UPDATE submissions SET status = ? WHERE id = ?", (body.status, submission_id))
        if body.starred is not None:
            conn.execute(
                "UPDATE submissions SET starred = ? WHERE id = ?", (int(body.starred), submission_id)
            )
        conn.execute("UPDATE submissions SET updated_at = ? WHERE id = ?", (now(), submission_id))
    return _detail(conn, submissions.get_row(conn, submission_id, form_id))


@router.post("/bulk", summary="Change or delete several at once")
def bulk(form_id: str, body: Bulk, request: Request, conn: Db, _: WriteKey) -> dict[str, int]:
    marks = ",".join("?" * len(body.ids))
    scope = f"form_id = ? AND id IN ({marks})"
    args = (form_id, *body.ids)
    with transaction(conn):
        forms.get_row(conn, form_id)
        if body.action == "delete":
            changed = conn.execute(f"DELETE FROM submissions WHERE {scope}", args).rowcount
            uploads.sweep(conn, request.app.state.settings)
        elif body.action in ("star", "unstar"):
            changed = conn.execute(
                f"UPDATE submissions SET starred = ?, updated_at = ? WHERE {scope}",
                (int(body.action == "star"), now(), *args),
            ).rowcount
        else:
            changed = conn.execute(
                f"UPDATE submissions SET status = ?, updated_at = ? WHERE {scope}",
                (body.action, now(), *args),
            ).rowcount
    return {"changed": changed}


@router.delete("/{submission_id}", status_code=204, summary="Delete a submission")
def delete_submission(form_id: str, submission_id: str, request: Request, conn: Db, _: WriteKey) -> Response:
    with transaction(conn):
        submissions.get_row(conn, submission_id, form_id)
        conn.execute("DELETE FROM submissions WHERE id = ?", (submission_id,))
    uploads.sweep(conn, request.app.state.settings)
    return Response(status_code=204)


@router.post("/delete-older", summary="Delete everything older than a number of days")
def delete_older(form_id: str, body: DeleteOlder, request: Request, conn: Db, _: WriteKey) -> dict[str, int]:
    cutoff = _utc(datetime.now(UTC) - timedelta(days=body.days))
    with transaction(conn):
        forms.get_row(conn, form_id)
        deleted = conn.execute(
            "DELETE FROM submissions WHERE form_id = ? AND created_at < ?", (form_id, cutoff)
        ).rowcount
    uploads.sweep(conn, request.app.state.settings)
    return {"deleted": deleted}


@router.post("/{submission_id}/jobs/{job_id}/retry", summary="Try a failed email (or webhook) again")
def retry_job(form_id: str, submission_id: str, job_id: str, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        submissions.get_row(conn, submission_id, form_id)
        job = conn.execute(
            "SELECT * FROM jobs WHERE id = ? AND submission_id = ?", (job_id, submission_id)
        ).fetchone()
        if job is None:
            raise not_found("Job", job_id)
        jobs.retry_now(conn, job_id)
    return jobs.public(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())


@router.get("/{submission_id}/files/{file_id}", summary="Download an attached file")
def download(
    form_id: str, submission_id: str, file_id: str, request: Request, conn: Db, _: ReadKey
) -> Response:
    """Always as a download, never shown in the browser: files come from strangers."""
    submissions.get_row(conn, submission_id, form_id)
    row = conn.execute(
        "SELECT * FROM files WHERE id = ? AND submission_id = ?", (file_id, submission_id)
    ).fetchone()
    if row is None:
        raise not_found("File", file_id)
    path = uploads.path_of(request.app.state.settings, row)
    if not path.is_file():
        raise ProblemError(410, "file-missing", "File missing", "The file is no longer on the server.")
    return FileResponse(
        path,
        filename=row["name"],
        media_type="application/octet-stream",
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"},
    )


# ---------------------------------------------------------------------------
# Notes


@router.post("/{submission_id}/notes", status_code=201, summary="Add a note")
def add_note(form_id: str, submission_id: str, body: NoteCreate, conn: Db, key: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        submissions.get_row(conn, submission_id, form_id)
        note_id = new_id("note")
        conn.execute(
            "INSERT INTO submission_notes (id, submission_id, author, body, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (note_id, submission_id, key.name, body.body, now()),
        )
    return dict(
        conn.execute(
            "SELECT id, author, body, created_at FROM submission_notes WHERE id = ?", (note_id,)
        ).fetchone()
    )


@router.delete("/{submission_id}/notes/{note_id}", status_code=204, summary="Delete a note")
def delete_note(form_id: str, submission_id: str, note_id: str, conn: Db, _: WriteKey) -> Response:
    with transaction(conn):
        submissions.get_row(conn, submission_id, form_id)
        if not conn.execute(
            "DELETE FROM submission_notes WHERE id = ? AND submission_id = ?", (note_id, submission_id)
        ).rowcount:
            raise not_found("Note", note_id)
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Export

csv_router = APIRouter(tags=["Submissions"])
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: str) -> str:
    """Spreadsheets run cells starting with = + - @ as formulas; a leading ' stops that."""
    return "'" + value if value.startswith(_FORMULA) else value


def _columns(conn: sqlite3.Connection, form_id: str) -> list[tuple[str, str]]:
    """Every question ever on the form: the latest version's order, then older ones' extras."""
    rows = conn.execute(
        "SELECT definition FROM form_versions WHERE form_id = ? ORDER BY version DESC", (form_id,)
    ).fetchall()
    columns: dict[str, str] = {}
    for r in rows:
        for f in Definition.model_validate_json(r["definition"]).inputs():
            columns.setdefault(f.key, f.label or f.key)
    return list(columns.items())


@csv_router.get(
    "/forms/{form_id}/submissions.csv",
    summary="Export submissions as CSV",
    response_class=StreamingResponse,
)
def export_csv(
    form_id: str, conn: Db, _: ReadKey, filters: Annotated[Filters, Depends()]
) -> StreamingResponse:
    """Same filters as the list. Dates are in the business's time zone; opens cleanly in Excel."""
    row = forms.get_row(conn, form_id)
    columns = _columns(conn, form_id)
    zone = local_zone(conn)
    where, args = filters.where(conn, form_id)
    rows = conn.execute(f"SELECT * FROM submissions WHERE {where} ORDER BY id", args).fetchall()

    def lines() -> Iterator[str]:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Sent", "Status", "Starred", *(label for _, label in columns), "Version", "ID"])
        yield "﻿" + out.getvalue()  # the byte-order mark tells Excel it's UTF-8
        for r in rows:
            out.seek(0)
            out.truncate()
            answers = json.loads(r["answers"])
            sent = datetime.fromisoformat(r["created_at"]).astimezone(zone).strftime("%Y-%m-%d %H:%M")
            writer.writerow(
                [
                    sent,
                    r["status"],
                    "yes" if r["starred"] else "",
                    *(_cell(display(answers.get(key))) for key, _ in columns),
                    r["version"],
                    r["id"],
                ]
            )
            yield out.getvalue()

    filename = f"{row['slug']}-{datetime.now(zone).strftime('%Y-%m-%d')}.csv"
    return StreamingResponse(
        lines(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
