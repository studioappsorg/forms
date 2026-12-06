"""/api/v1/sending: is an email service connected, does it work, and a test email."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import EmailStr

from .. import emails, esp, mailer
from ..db import now, transaction
from ..deps import Db, ReadKey, WriteKey
from ..errors import ProblemError
from ..providers import Outcome, ProviderUnavailable, check_smtp, configured_provider
from ..repositories import settings
from ..repositories.settings import (
    PROVIDER_LABELS,
    Business,
    MailgunSettings,
    PostmarkSettings,
    ProviderChoice,
    RelaySettings,
    Sender,
    Smtp2goSettings,
)
from ..schemas import Strict

router = APIRouter(prefix="/sending", tags=["Sending email"])
CHECK_KEY = "provider_check"


class TestEmail(Strict):
    to: EmailStr


def _configured(conn: Db, provider: str) -> bool:
    if provider == "postmark":
        return settings.get_group(conn, "postmark", PostmarkSettings).configured
    if provider == "mailgun":
        return settings.get_group(conn, "mailgun", MailgunSettings).configured
    if provider == "smtp2go":
        return settings.get_group(conn, "smtp2go", Smtp2goSettings).configured
    if provider in ("authsmtp", "smtp"):
        return settings.get_group(conn, "relay", RelaySettings).configured
    return False


def status(conn: Db) -> dict[str, Any]:
    active = settings.get_group(conn, "provider", ProviderChoice).active
    sender = settings.get_group(conn, "sender", Sender)
    check = settings.get_value(conn, CHECK_KEY) or {}
    problems = []
    if not active:
        problems.append("Choose an email service, so Forms can tell you about new answers.")
    elif not _configured(conn, active):
        problems.append(f"Add your {PROVIDER_LABELS[active]} details.")
    if not sender.from_email:
        problems.append("Add the address emails come from.")
    stuck = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE kind = 'email'"
        " AND (status = 'failed' OR (status = 'queued' AND attempts > 0))"
    ).fetchone()[0]
    return {
        "provider": active or None,
        "label": PROVIDER_LABELS.get(active),
        "configured": bool(active) and _configured(conn, active),
        "ready": not problems,
        "problems": problems,
        "last_check": check if check.get("provider") == active else None,
        "unsent": stuck,
    }


@router.get("", summary="The email service and whether it's ready")
def get_status(request: Request, conn: Db, _: ReadKey) -> dict[str, Any]:
    """Behind StudioHub, emails go through the hub (StudioHub design §5.3): ready, nothing to set
    up here, `through_hub` true."""
    found = status(conn)
    if request.app.state.settings.hub:
        return {**found, "ready": True, "problems": [], "through_hub": True}
    return {**found, "through_hub": False}


@router.post("/check", summary="Check the connection to the email service")
def check(conn: Db, _: WriteKey) -> dict[str, Any]:
    """Connects with the saved details, without sending anything, and remembers the result."""
    active = settings.get_group(conn, "provider", ProviderChoice).active
    try:
        if active == "postmark":
            message = esp.check_postmark(settings.get_group(conn, "postmark", PostmarkSettings))
        elif active == "mailgun":
            message = esp.check_mailgun(settings.get_group(conn, "mailgun", MailgunSettings))
        elif active == "smtp2go":
            message = esp.check_smtp2go(settings.get_group(conn, "smtp2go", Smtp2goSettings))
        elif active in ("authsmtp", "smtp"):
            message = check_smtp(settings.get_group(conn, "relay", RelaySettings))
        else:
            raise ProblemError(409, "no-provider", "No email service chosen", "Choose one first.")
        result = {"provider": active, "ok": True, "message": message, "checked_at": now()}
    except (esp.CheckFailed, ProviderUnavailable) as exc:
        result = {"provider": active, "ok": False, "message": str(exc), "checked_at": now()}
    except (esp.Unreachable, esp.NoAnswer) as exc:
        result = {
            "provider": active,
            "ok": False,
            "message": f"Couldn't reach the service: {exc}",
            "checked_at": now(),
        }
    with transaction(conn):
        settings.put_value(conn, CHECK_KEY, result)
    return result


@router.post("/test", summary="Send a test email now")
def test(body: TestEmail, conn: Db, _: WriteKey) -> dict[str, Any]:
    sender = settings.get_group(conn, "sender", Sender)
    business = settings.get_group(conn, "business", Business)
    try:
        message = emails.test_message(sender, business, str(body.to))
        provider = configured_provider(conn)
        try:
            result = provider.send(mailer.build(message))
        finally:
            provider.close()
    except (emails.CantSend, ProviderUnavailable) as exc:
        raise ProblemError(409, "cant-send", "Couldn't send", str(exc)) from None
    if result.outcome is not Outcome.SENT:
        raise ProblemError(502, "not-sent", "The email service didn't send it", result.error)
    return {"sent": True, "message_id": result.message_id}
