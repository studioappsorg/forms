"""The background worker: runs queued jobs in the web process (or alone, with
`forms worker`).

Each `tick()`:

1. puts jobs whose lease ran out back in the queue (the worker stopped mid-job);
2. claims a batch of due jobs and runs each one's handler;
3. records the outcome: done, retry later (1 minute, then 5, 30, 2 hours, 6, 12), or
   failed once the retries are used up.

Once an hour it also does the housekeeping: answers past their form's retention period,
spam older than 30 days and old finished jobs are deleted.

Every change is its own short transaction, so the API stays responsive.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from . import emails, esp, integrations, mailer, uploads
from .config import Settings
from .db import connect, transaction
from .formsettings import load as load_settings
from .jobs import LEASE, RETRY_DELAYS, Handler, Outcome, iso
from .providers import Outcome as SendOutcome
from .providers import Provider, ProviderUnavailable

log = logging.getLogger("studioapps.forms.worker")
HOUSEKEEPING_EVERY = timedelta(hours=1)
SPAM_KEPT = timedelta(days=30)


class Worker:
    def __init__(
        self,
        app: Settings,
        provider_factory: Callable[[sqlite3.Connection], Provider],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        batch_size: int = 20,
        http: integrations.Requester = esp.request,
    ) -> None:
        self.http = http
        self.app = app
        self.provider_factory = provider_factory
        self.clock = clock
        self.batch_size = batch_size
        self.conn = connect(app.database_path)
        self._provider: Provider | None = None
        self.handlers: dict[str, Handler] = {
            "email": self.send_email,
            "campaign": lambda conn, payload: integrations.to_campaign(conn, payload, self.http),
            "ledger": lambda conn, payload: integrations.to_ledger(conn, payload, app.public_url, self.http),
            "webhook": lambda conn, payload: integrations.to_webhook(conn, payload, self.http),
            "hub": lambda conn, payload: integrations.to_hub(conn, payload, app, self.http),
        }
        self._housekept: datetime | None = None

    def close(self) -> None:
        self._close_provider()
        self.conn.close()

    def _close_provider(self) -> None:
        if self._provider is not None:
            self._provider.close()
            self._provider = None

    # ------------------------------------------------------------------ loop

    def tick(self) -> int:
        """Run what's due. Returns how many jobs ran."""
        if self._housekept is None or self.clock() - self._housekept >= HOUSEKEEPING_EVERY:
            self.housekeeping()
        moment = iso(self.clock())
        with transaction(self.conn):
            self.conn.execute(
                "UPDATE jobs SET status = 'queued', lease_until = NULL"
                " WHERE status = 'running' AND lease_until < ?",
                (moment,),
            )
            rows = self.conn.execute(
                "SELECT * FROM jobs WHERE status = 'queued' AND run_at <= ? ORDER BY run_at, id LIMIT ?",
                (moment, self.batch_size),
            ).fetchall()
            lease = iso(self.clock() + LEASE)
            for row in rows:
                self.conn.execute(
                    "UPDATE jobs SET status = 'running', lease_until = ?, attempts = attempts + 1"
                    " WHERE id = ?",
                    (lease, row["id"]),
                )
        try:
            for row in rows:
                self._run(row)
        finally:
            self._close_provider()  # one connection per batch at most
        return len(rows)

    def _run(self, row: sqlite3.Row) -> None:
        handler = self.handlers.get(row["kind"])
        payload = json.loads(row["payload"]) | {"_job": row["id"], "_submission": row["submission_id"]}
        try:
            outcome = (
                handler(self.conn, payload) if handler else Outcome.failed(f"No handler for {row['kind']}")
            )
        except Exception as exc:  # a bug in a handler mustn't stop the worker
            log.exception("Job %s failed", row["id"])
            outcome = Outcome.retry(f"{type(exc).__name__}: {exc}")
        attempts = row["attempts"] + 1
        stamp = iso(self.clock())
        with transaction(self.conn):
            if outcome.kind == "done":
                self.conn.execute(
                    "UPDATE jobs SET status = 'done', result = ?, last_error = '', lease_until = NULL,"
                    " updated_at = ? WHERE id = ?",
                    (outcome.detail, stamp, row["id"]),
                )
            elif outcome.kind == "retry" and attempts <= len(RETRY_DELAYS):
                self.conn.execute(
                    "UPDATE jobs SET status = 'queued', run_at = ?, last_error = ?, lease_until = NULL,"
                    " updated_at = ? WHERE id = ?",
                    (iso(self.clock() + RETRY_DELAYS[attempts - 1]), outcome.detail[:1000], stamp, row["id"]),
                )
            else:
                self.conn.execute(
                    "UPDATE jobs SET status = 'failed', last_error = ?, lease_until = NULL, updated_at = ?"
                    " WHERE id = ?",
                    (outcome.detail[:1000], stamp, row["id"]),
                )
                log.warning("Job %s failed: %s", row["id"], outcome.detail)

    def run(self, stop: threading.Event, idle_seconds: float = 2.0) -> None:
        log.info("Worker started")
        while not stop.is_set():
            try:
                ran = self.tick()
            except Exception:
                log.exception("Worker tick failed")
                ran = 0
            if not ran:
                stop.wait(idle_seconds)
        self.close()
        log.info("Worker stopped")

    def housekeeping(self) -> dict[str, int]:
        """Hourly: delete answers past their form's retention period, spam after 30 days,
        and finished jobs and stored API responses nobody needs any more."""
        moment = self.clock()
        self._housekept = moment
        deleted = {"answers": 0, "spam": 0, "jobs": 0}
        with transaction(self.conn):
            for form in self.conn.execute("SELECT id, settings FROM forms").fetchall():
                days = load_settings(form["settings"]).privacy.retention_days
                if days:
                    deleted["answers"] += self.conn.execute(
                        "DELETE FROM submissions WHERE form_id = ? AND created_at < ?",
                        (form["id"], iso(moment - timedelta(days=days))),
                    ).rowcount
            deleted["spam"] = self.conn.execute(
                "DELETE FROM submissions WHERE status = 'spam' AND updated_at < ?",
                (iso(moment - SPAM_KEPT),),
            ).rowcount
            deleted["jobs"] = self.conn.execute(
                "DELETE FROM jobs WHERE status = 'done' AND updated_at < ?",
                (iso(moment - timedelta(days=90)),),
            ).rowcount
            self.conn.execute(
                "DELETE FROM idempotency_keys WHERE created_at < ?", (iso(moment - timedelta(days=1)),)
            )
        deleted["file folders"] = uploads.sweep(self.conn, self.app)
        if any(deleted.values()):
            log.info("Housekeeping deleted %s", deleted)
        return deleted

    # ------------------------------------------------------------------ handlers

    def provider(self) -> Provider:
        if self._provider is None:
            self._provider = self.provider_factory(self.conn)
        return self._provider

    def send_email(self, conn: sqlite3.Connection, payload: dict[str, Any]) -> Outcome:
        try:
            ctx = emails.context(conn, payload["_submission"], own_sender=not self.app.hub)
        except emails.CantSend as exc:
            return Outcome.retry(str(exc))
        if ctx is None:
            return Outcome.done("submission deleted")
        if payload["template"] == "notification":
            message = emails.notification(ctx, payload["to"], self.app.public_url)
        else:
            message = emails.autoreply(ctx)
        if self.app.hub:  # the hub sends it, with the account's sending setup (design §5.3)
            from .integrations import mail_to_hub

            return mail_to_hub(message, self.app)
        try:
            result = self.provider().send(mailer.build(message))
        except ProviderUnavailable as exc:
            self._close_provider()
            return Outcome.retry(str(exc))
        if result.outcome is SendOutcome.SENT:
            return Outcome.done(result.message_id or "")
        if result.outcome is SendOutcome.RETRY:
            return Outcome.retry(result.error or "Try again later")
        return Outcome.failed(result.error or "The email service refused it")
