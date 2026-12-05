"""Background jobs: work that happens after a request, with retries.

A job is claimed with a lease. If the worker stops mid-job (a crash, a restart), the
lease runs out and the job is tried again, so every job runs at least once. Handlers
return what happened: done, try again later (with increasing delays), or failed for good.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from .db import now
from .formsettings import load as load_settings
from .ids import new_id

RETRY_DELAYS = (
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
    timedelta(hours=6),
    timedelta(hours=12),
)
LEASE = timedelta(minutes=5)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class Outcome:
    kind: str  # "done", "retry" or "failed"
    detail: str = ""

    @classmethod
    def done(cls, detail: str = "") -> Outcome:
        return cls("done", detail)

    @classmethod
    def retry(cls, error: str) -> Outcome:
        return cls("retry", error)

    @classmethod
    def failed(cls, error: str) -> Outcome:
        return cls("failed", error)


Handler = Callable[[sqlite3.Connection, dict[str, Any]], Outcome]


def enqueue(
    conn: sqlite3.Connection,
    kind: str,
    payload: dict[str, Any],
    *,
    submission_id: str | None = None,
    run_at: datetime | None = None,
) -> str:
    job_id = new_id("job")
    stamp = now()
    conn.execute(
        "INSERT INTO jobs (id, kind, payload, submission_id, run_at, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (job_id, kind, json.dumps(payload), submission_id, iso(run_at) if run_at else stamp, stamp, stamp),
    )
    return job_id


def after_submission(
    conn: sqlite3.Connection,
    form: sqlite3.Row,
    submission_id: str,
    email: str,
    answers: Mapping[str, object] | None = None,
    *,
    hub: bool = False,
) -> None:
    """Queue what a new answer sets off: the notification, the auto-reply, and passing it on
    to Campaign, Ledger and webhooks. Each is its own job. Behind StudioHub, the hub hears of it
    too, for its activity feed."""
    if hub:
        enqueue(conn, "hub", {}, submission_id=submission_id)
    settings = load_settings(form["settings"])
    answers = answers or {}
    routing = settings.routing
    to_mail = routing.campaign
    if to_mail.enabled and to_mail.list_id and email and answers.get(to_mail.consent_field) is True:
        enqueue(conn, "campaign", {"list": to_mail.list_name or to_mail.list_id}, submission_id=submission_id)
    if routing.ledger.enabled:
        enqueue(conn, "ledger", {}, submission_id=submission_id)
    for hook in routing.webhooks:
        if hook.enabled:
            enqueue(conn, "webhook", {"url": hook.url, "secret": hook.secret}, submission_id=submission_id)
    if settings.notifications.enabled:
        for to in dict.fromkeys(str(a).lower() for a in settings.notifications.to):
            enqueue(conn, "email", {"template": "notification", "to": to}, submission_id=submission_id)
    if settings.autoreply.enabled and email:
        enqueue(conn, "email", {"template": "autoreply", "to": email}, submission_id=submission_id)


def public(row: sqlite3.Row) -> dict[str, Any]:
    payload = json.loads(row["payload"])
    return {
        "id": row["id"],
        "kind": row["kind"],
        "template": payload.get("template"),
        "to": payload.get("to") or payload.get("url") or payload.get("list"),
        "status": row["status"],
        "attempts": row["attempts"],
        "last_error": row["last_error"],
        "run_at": row["run_at"],
        "updated_at": row["updated_at"],
    }


def retry_now(conn: sqlite3.Connection, job_id: str) -> None:
    """Put a failed job back in the queue, with a fresh set of attempts."""
    conn.execute(
        "UPDATE jobs SET status = 'queued', attempts = 0, run_at = ?, lease_until = NULL, updated_at = ?"
        " WHERE id = ? AND status IN ('failed', 'queued')",
        (now(), now(), job_id),
    )
