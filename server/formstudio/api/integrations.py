"""/api/v1/integrations: connecting MailStudio and LedgerStudio, and each form's webhooks."""

from __future__ import annotations

import json
import secrets
import time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import Field

from .. import esp, formsettings, integrations
from ..db import now, transaction
from ..deps import Db, ReadKey, WriteKey
from ..errors import ProblemError
from ..repositories import forms
from ..repositories import settings as settings_repo
from ..repositories.settings import LedgerStudioSettings, MailStudioSettings, StudioApp
from ..schemas import Strict

router = APIRouter(tags=["Integrations"])
App = Literal["mailstudio", "ledgerstudio"]
NAMES = {"mailstudio": "MailStudio", "ledgerstudio": "LedgerStudio"}


class WebhookAdd(Strict):
    url: Annotated[str, Field(min_length=8, max_length=2000, pattern=r"^https?://\S+$")]


def _app(conn: Db, name: App) -> StudioApp:
    model = MailStudioSettings if name == "mailstudio" else LedgerStudioSettings
    return settings_repo.get_group(conn, name, model)


@router.get("/integrations", summary="Which Studio apps are connected")
def status(conn: Db, _: ReadKey) -> dict[str, Any]:
    out: dict[str, Any] = {}
    names: tuple[App, ...] = ("mailstudio", "ledgerstudio")
    for name in names:
        app = _app(conn, name)
        check = settings_repo.get_value(conn, f"{name}_check")
        out[name] = {"configured": app.configured, "url": app.url, "last_check": check}
    return out


@router.post("/integrations/{name}/check", summary="Check the connection to a Studio app")
def check(name: App, conn: Db, _: WriteKey) -> dict[str, Any]:
    app = _app(conn, name)
    label = NAMES[name]
    if not app.configured:
        raise ProblemError(
            409, "not-connected", f"{label} isn't set up", "Add its address and an API key first."
        )
    try:
        reply = esp.request(
            "GET", f"{app.url}/api/v1/me", headers={"Authorization": f"Bearer {app.api_key}"}, timeout=15
        )
        if reply.status == 200 and isinstance(reply.body, dict):
            scopes = reply.body.get("scopes", [])
            ok = "write" in scopes
            message = (
                f"Connected to {label} as “{reply.body.get('name', 'API key')}”."
                if ok
                else f"Connected, but this {label} key can't make changes. Create one with write access."
            )
        elif reply.status == 401:
            ok, message = False, f"{label} didn't accept the API key."
        else:
            ok, message = False, f"{label} answered {reply.status}. Is the address right?"
    except (esp.Unreachable, esp.NoAnswer) as exc:
        ok, message = False, f"Couldn't reach {app.url}: {exc}"
    result = {"ok": ok, "message": message, "checked_at": now()}
    with transaction(conn):
        settings_repo.put_value(conn, f"{name}_check", result)
    return result


@router.get("/integrations/mailstudio/lists", summary="MailStudio's mailing lists, to choose from")
def mailstudio_lists(conn: Db, _: ReadKey) -> dict[str, Any]:
    app = _app(conn, "mailstudio")
    if not app.configured:
        raise ProblemError(
            409, "not-connected", "MailStudio isn't set up", "Connect it in Settings → Studio Apps."
        )
    try:
        reply = esp.request(
            "GET",
            f"{app.url}/api/v1/lists?limit=200",
            headers={"Authorization": f"Bearer {app.api_key}"},
            timeout=15,
        )
    except (esp.Unreachable, esp.NoAnswer) as exc:
        raise ProblemError(502, "unreachable", "Couldn't reach MailStudio", str(exc)) from None
    if reply.status != 200 or not isinstance(reply.body, dict):
        raise ProblemError(
            502, "mailstudio-error", "MailStudio didn't send its lists", f"It answered {reply.status}."
        )
    lists = [
        {"id": r.get("id"), "name": r.get("name"), "double_opt_in": r.get("double_opt_in", False)}
        for r in reply.body.get("data", [])
    ]
    return {"data": lists}


# ---------------------------------------------------------------------------
# Webhooks (the secret is made here, so it's never something guessable)


def _save_routing(conn: Db, form_id: str, edit: Any) -> dict[str, Any]:
    with transaction(conn):
        row = forms.get_row(conn, form_id)
        settings = formsettings.load(row["settings"])
        edit(settings.routing)
        conn.execute(
            "UPDATE forms SET settings = ?, updated_at = ? WHERE id = ?",
            (settings.model_dump_json(), now(), form_id),
        )
    return settings.routing.model_dump(mode="json")


@router.post("/forms/{form_id}/webhooks", status_code=201, summary="Add a webhook")
def add_webhook(form_id: str, body: WebhookAdd, conn: Db, _: WriteKey) -> dict[str, Any]:
    def edit(routing: formsettings.Routing) -> None:
        if len(routing.webhooks) >= 5:
            raise ProblemError(409, "too-many", "Five webhooks at most", "Remove one first.")
        routing.webhooks.append(
            formsettings.Webhook(url=body.url, secret="whsec_" + secrets.token_urlsafe(24))
        )

    return _save_routing(conn, form_id, edit)


@router.delete("/forms/{form_id}/webhooks/{index}", summary="Remove a webhook")
def remove_webhook(form_id: str, index: int, conn: Db, _: WriteKey) -> dict[str, Any]:
    def edit(routing: formsettings.Routing) -> None:
        if not 0 <= index < len(routing.webhooks):
            raise ProblemError(404, "not-found", "No such webhook", f"This form has {len(routing.webhooks)}.")
        del routing.webhooks[index]

    return _save_routing(conn, form_id, edit)


@router.post("/forms/{form_id}/webhooks/{index}/test", summary="Send a test delivery to a webhook")
def test_webhook(form_id: str, index: int, request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    row = forms.get_row(conn, form_id)
    hooks = formsettings.load(row["settings"]).routing.webhooks
    if not 0 <= index < len(hooks):
        raise ProblemError(404, "not-found", "No such webhook", f"This form has {len(hooks)}.")
    hook = hooks[index]
    definition = forms.draft(row)
    body = {
        "event": "test",
        "form": {"id": row["id"], "name": row["name"], "slug": row["slug"], "title": definition.title},
        "submission": {
            "id": "sub_TEST",
            "created_at": now(),
            "answers": {f.key: f"(example {f.type.replace('_', ' ')})" for f in definition.inputs()},
        },
    }
    raw = json.dumps(body, separators=(",", ":")).encode()
    headers = {
        "User-Agent": integrations.USER_AGENT,
        "X-FormStudio-Event": "test",
        "X-FormStudio-Delivery": "test",
        "X-FormStudio-Signature": integrations.signature(hook.secret, int(time.time()), raw),
    }
    try:
        reply = esp.request("POST", hook.url, headers=headers, raw_json=raw, timeout=15)
    except (esp.Unreachable, esp.NoAnswer) as exc:
        return {"ok": False, "message": f"Couldn't reach it: {exc}"}
    ok = 200 <= reply.status < 300
    return {
        "ok": ok,
        "message": f"It answered {reply.status}." + ("" if ok else " Anything but 2xx counts as failed."),
    }


# ---------------------------------------------------------------------------
# Stats


@router.get("/forms/{form_id}/stats", summary="Views and answers per day")
def stats(
    form_id: str, conn: Db, _: ReadKey, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> dict[str, Any]:
    """Counts only. Views are counted when the form's page (or embed) is opened."""
    from datetime import datetime, timedelta

    from .submissions import local_zone

    forms.get_row(conn, form_id)
    zone = local_zone(conn)
    today = datetime.now(zone).date()
    first = today - timedelta(days=days - 1)
    views = {
        r["day"]: r["views"]
        for r in conn.execute(
            "SELECT day, views FROM form_views WHERE form_id = ? AND day >= ?", (form_id, first.isoformat())
        )
    }
    answers: dict[str, int] = {}
    for r in conn.execute(
        "SELECT created_at FROM submissions WHERE form_id = ? AND status != 'spam' AND created_at >= ?",
        (form_id, (datetime.combine(first, datetime.min.time(), zone) - timedelta(days=1)).isoformat()),
    ):
        day = datetime.fromisoformat(r["created_at"]).astimezone(zone).date()
        if day >= first:
            answers[day.isoformat()] = answers.get(day.isoformat(), 0) + 1
    series = []
    for offset in range(days):
        key = (first + timedelta(days=offset)).isoformat()
        series.append({"day": key, "views": views.get(key, 0), "answers": answers.get(key, 0)})
    total_views = sum(d["views"] for d in series)
    total_answers = sum(d["answers"] for d in series)
    return {
        "days": series,
        "views": total_views,
        "answers": total_answers,
        "completion": round(total_answers / total_views, 3) if total_views else None,
    }
