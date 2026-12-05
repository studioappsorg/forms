"""Passing answers on: to Campaign, Ledger and any webhook.

Each runs as its own background job, so one failing (a service down, a key revoked)
never holds up the others or the answer itself, and each retries on its own.

The calls Campaign and Ledger receive are described in docs/integrations.md.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import time
import urllib.parse
from collections.abc import Callable
from typing import Any

from . import emails, esp
from .config import Settings
from .formsettings import load as load_settings
from .jobs import Outcome
from .repositories import forms
from .repositories import settings as settings_repo
from .repositories.settings import CampaignSettings, LedgerSettings, StudioApp
from .validate import contact_details, display

Requester = Callable[..., esp.Response]
USER_AGENT = "Forms"


def _call(
    http: Requester, app: StudioApp, method: str, path: str, body: Any = None, idempotency: str = ""
) -> esp.Response:
    headers = {"Authorization": f"Bearer {app.api_key}", "User-Agent": USER_AGENT}
    if idempotency:
        headers["Idempotency-Key"] = idempotency
    return http(method, f"{app.url}/api/v1{path}", headers=headers, json_body=body, timeout=20)


def _problem(name: str, response: esp.Response) -> Outcome:
    """Turn a failed reply into retry (fixable or temporary) or failed (won't ever work)."""
    detail = esp._detail(response.body, "detail", "title", "message")
    text = f"{name} answered {response.status}: {detail}"
    if response.status in (401, 403):
        return Outcome.retry(
            f"{name} didn't accept the API key. Check it in Settings → Studio Apps. ({detail})"
        )
    if response.status in (408, 409, 425, 429) or response.status >= 500:
        return Outcome.retry(text)
    return Outcome.failed(text)


def _context(conn: sqlite3.Connection, submission_id: str) -> tuple[Any, ...] | None:
    submission = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if submission is None:
        return None
    form = forms.get_row(conn, submission["form_id"])
    definition = forms.version(conn, form["id"], submission["version"])
    answers = json.loads(submission["answers"])
    return form, submission, definition, answers


def _names(contact: dict[str, str]) -> tuple[str, str]:
    first, last = contact.get("first_name", ""), contact.get("last_name", "")
    if not (first or last) and contact.get("name"):
        first, _, last = contact["name"].partition(" ")
    return first[:100], last[:100]


# ---------------------------------------------------------------------------
# Campaign


def to_campaign(conn: sqlite3.Connection, payload: dict[str, Any], http: Requester = esp.request) -> Outcome:
    app = settings_repo.get_group(conn, "campaign", CampaignSettings)
    if not app.configured:
        return Outcome.retry(
            "Campaign isn't connected. Add its address and API key in Settings → Studio Apps."
        )
    found = _context(conn, payload["_submission"])
    if found is None:
        return Outcome.done("answer deleted")
    form, submission, definition, answers = found
    route = load_settings(form["settings"]).routing.campaign
    contact = contact_details(definition, answers)
    email = contact.get("email", "")
    if not email or not route.list_id:
        return Outcome.done("nothing to add")
    field = definition.field(route.consent_field)
    wording = (field.text or field.label) if field else "consent"
    consent = {
        "source": f"Forms: {definition.title}, ticked “{wording}”"[:200],
        **({"ip": submission["ip"]} if submission["ip"] else {}),
    }
    first, last = _names(contact)
    key = payload["_job"]
    try:
        existing = _call(http, app, "GET", f"/contacts?email={urllib.parse.quote(email)}&limit=1")
        if existing.status != 200:
            return _problem("Campaign", existing)
        rows = existing.body.get("data", []) if isinstance(existing.body, dict) else []
        if rows:
            reply = _call(
                http,
                app,
                "POST",
                f"/lists/{route.list_id}/members",
                {"contact_ids": [rows[0]["id"]], "consent": consent},
                idempotency=key,
            )
        else:
            reply = _call(
                http,
                app,
                "POST",
                "/contacts",
                {
                    "email": email,
                    "first_name": first,
                    "last_name": last,
                    "lists": [route.list_id],
                    "consent": consent,
                },
                idempotency=key,
            )
    except esp.Unreachable as exc:
        return Outcome.retry(f"Couldn't reach Campaign: {exc}")
    except esp.NoAnswer as exc:
        return Outcome.retry(f"Campaign didn't answer: {exc}")  # safe: the Idempotency-Key stops doubles
    if 200 <= reply.status < 300:
        return Outcome.done(f"{email} added to {route.list_name or route.list_id}")
    if reply.status == 404:
        name = route.list_name or route.list_id
        return Outcome.failed(f"Campaign has no list {name}. Choose another in the form's settings.")
    return _problem("Campaign", reply)


# ---------------------------------------------------------------------------
# Ledger


def task_body(conn: sqlite3.Connection, submission_id: str, base_url: str) -> dict[str, Any] | None:
    found = _context(conn, submission_id)
    if found is None:
        return None
    form, submission, definition, answers = found
    route = load_settings(form["settings"]).routing.ledger
    contact = contact_details(definition, answers)
    values = {k: display(v) for k, v in answers.items()} | {
        "name": submission["name"] or submission["email"] or "someone",
        "email": submission["email"],
        "form": definition.title,
    }
    lines = [
        f"**{f.label or f.key}:** {display(answers.get(f.key)) or '—'}"
        for f in definition.inputs()
        if f.type not in ("hidden", "consent") and answers.get(f.key) not in (None, "", [])
    ]
    link = f"{base_url}/forms/{form['id']}/submissions?open={submission['id']}"
    return {
        "title": emails.fill_line(route.title, values) or f"From {definition.title}",
        "notes": "\n\n".join([f"Sent with “{definition.title}” on {submission['created_at'][:10]}.", *lines]),
        "contact": {k: contact.get(k, "") for k in ("name", "email", "phone", "company")},
        "link": link,
        "source": {"app": "Forms", "form_id": form["id"], "submission_id": submission["id"]},
    }


def to_ledger(
    conn: sqlite3.Connection, payload: dict[str, Any], base_url: str, http: Requester = esp.request
) -> Outcome:
    app = settings_repo.get_group(conn, "ledger", LedgerSettings)
    if not app.configured:
        return Outcome.retry("Ledger isn't connected. Add its address and API key in Settings → Studio Apps.")
    body = task_body(conn, payload["_submission"], base_url)
    if body is None:
        return Outcome.done("answer deleted")
    try:
        reply = _call(http, app, "POST", "/tasks", body, idempotency=payload["_job"])
    except esp.Unreachable as exc:
        return Outcome.retry(f"Couldn't reach Ledger: {exc}")
    except esp.NoAnswer as exc:
        return Outcome.retry(f"Ledger didn't answer: {exc}")
    if 200 <= reply.status < 300:
        task_id = reply.body.get("id", "") if isinstance(reply.body, dict) else ""
        return Outcome.done(f"task {task_id}".strip())
    if reply.status == 404:
        return Outcome.retry("This Ledger can't take tasks yet (no /api/v1/tasks). Update Ledger.")
    return _problem("Ledger", reply)


# ---------------------------------------------------------------------------
# Webhooks


def signature(secret: str, timestamp: int, body: bytes) -> str:
    """`t=<unix time>,v1=<hex HMAC-SHA256 of "<t>.<body>">`, so receivers can check the sender
    and refuse old replays."""
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


def webhook_body(conn: sqlite3.Connection, submission_id: str) -> dict[str, Any] | None:
    found = _context(conn, submission_id)
    if found is None:
        return None
    form, submission, definition, answers = found
    return {
        "event": "submission.created",
        "form": {"id": form["id"], "name": form["name"], "slug": form["slug"], "title": definition.title},
        "submission": {
            "id": submission["id"],
            "created_at": submission["created_at"],
            "version": submission["version"],
            "answers": answers,
            "questions": [{"key": f.key, "label": f.label, "type": f.type} for f in definition.inputs()],
            "contact": contact_details(definition, answers),
        },
    }


def to_webhook(conn: sqlite3.Connection, payload: dict[str, Any], http: Requester = esp.request) -> Outcome:
    body = webhook_body(conn, payload["_submission"])
    if body is None:
        return Outcome.done("answer deleted")
    raw = json.dumps(body, separators=(",", ":")).encode()
    headers = {
        "User-Agent": USER_AGENT,
        "X-Forms-Event": "submission.created",
        "X-Forms-Delivery": payload["_job"],
        "X-Forms-Signature": signature(payload["secret"], int(time.time()), raw),
    }
    try:
        reply = http("POST", payload["url"], headers=headers, raw_json=raw, timeout=15)
    except esp.Unreachable as exc:
        return Outcome.retry(f"Couldn't reach {payload['url']}: {exc}")
    except esp.NoAnswer as exc:
        return Outcome.retry(f"No answer from {payload['url']}: {exc}")
    if 200 <= reply.status < 300:
        return Outcome.done(f"{reply.status}")
    if reply.status in (408, 425, 429) or reply.status >= 500:
        return Outcome.retry(f"{payload['url']} answered {reply.status}")
    return Outcome.failed(f"{payload['url']} answered {reply.status}: {esp._detail(reply.body)}")


def to_hub(
    conn: sqlite3.Connection, payload: dict[str, Any], settings: Settings, http: Requester = esp.request
) -> Outcome:
    """Tell StudioHub about a new answer, for its activity feed (contract 2 events): the same
    event as the webhooks send, `submission.created`. The hub keeps an id it already has once."""
    from .config import CURRENT_ACCOUNT
    from .hub import SLUG

    name = CURRENT_ACCOUNT.get()
    if not (settings.hub and settings.hub_url and settings.app_credential and name):
        return Outcome.done("not behind StudioHub")
    found = _context(conn, payload["_submission"])
    if found is None:
        return Outcome.done("answer deleted")
    form, submission, definition, _ = found
    body = {
        "id": f"submission-{submission['id']}",
        "type": "submission.created",
        "account": name,
        "occurred_at": submission["created_at"],
        "data": {
            "form": {"id": form["id"], "name": form["name"], "title": definition.title},
            "from": submission["name"] or submission["email"] or "Someone",
            "submission_id": submission["id"],
        },
        "link": f"{settings.base_path}/forms/{form['id']}/submissions?open={submission['id']}",
    }
    raw = json.dumps(body, separators=(",", ":")).encode()
    url = f"{settings.hub_url}/_hub/api/apps/{SLUG}/events"
    try:
        auth = {"Authorization": f"Bearer {settings.app_credential}"}
        reply = http("POST", url, headers=auth, raw_json=raw, timeout=10)
    except (esp.Unreachable, esp.NoAnswer) as exc:
        return Outcome.retry(f"Couldn't reach StudioHub: {exc}")
    if 200 <= reply.status < 300:
        return Outcome.done(f"{reply.status}")
    if reply.status in (408, 425, 429) or reply.status >= 500:
        return Outcome.retry(f"StudioHub answered {reply.status}")
    return Outcome.failed(f"StudioHub answered {reply.status}: {esp._detail(reply.body)}")
