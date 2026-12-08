"""/api/v1/setup: the getting-started checklist shown to new owners."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from ..deps import Db, ReadKey
from ..repositories import settings
from ..repositories.settings import Business, CampaignSettings, LedgerSettings
from . import sending

router = APIRouter(prefix="/setup", tags=["Setup"])


@router.get("", summary="What's set up so far")
def setup_status(request: Request, conn: Db, _: ReadKey) -> dict[str, Any]:
    business = settings.get_group(conn, "business", Business)
    send = sending.status(conn)
    first = conn.execute("SELECT id, slug FROM forms ORDER BY id LIMIT 1").fetchone()
    published = conn.execute(
        "SELECT id, slug FROM forms WHERE published_version IS NOT NULL ORDER BY id LIMIT 1"
    ).fetchone()
    answered = conn.execute("SELECT 1 FROM submissions WHERE status != 'spam' LIMIT 1").fetchone()
    done = {
        "business": bool(business.name),
        # Behind StudioHub, emails go through the hub: nothing to set up here.
        "sending": bool(
            request.app.state.settings.hub
            or (send["ready"] and send["last_check"] and send["last_check"].get("ok"))
        ),
        "form": first is not None,
        "publish": published is not None,
        "answer": answered is not None,
    }
    apps = (
        settings.get_group(conn, "campaign", CampaignSettings).configured
        or settings.get_group(conn, "ledger", LedgerSettings).configured
    )
    return {
        "steps": [{"key": key, "done": value} for key, value in done.items()],
        "complete": all(done.values()),
        "studio_apps": apps,
        "first_form": dict(first) if first else None,
        "published_form": dict(published) if published else None,
    }
