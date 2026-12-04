"""/api/v1/health and /api/v1/me"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from .. import __version__
from ..config import CURRENT_ACCOUNT, Settings
from ..db import connect
from ..deps import ReadKey

router = APIRouter(tags=["System"])


@router.get("/health", summary="Health check")
def health(request: Request) -> dict[str, Any]:
    """Unauthenticated. Used by Docker and uptime monitors. Behind StudioHub, with no account
    named (Docker's check), it checks the data folder can be written instead of a database."""
    settings: Settings = request.app.state.settings
    if settings.hub and CURRENT_ACCOUNT.get() is None:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        return {"status": "ok", "version": __version__}
    conn = connect(settings.database_path)
    try:
        conn.execute("SELECT 1").fetchone()
    finally:
        conn.close()
    return {"status": "ok", "version": __version__}


@router.get("/me", summary="Describe the current API key")
def me(key: ReadKey) -> dict[str, Any]:
    return {"id": key.id, "name": key.name, "scopes": sorted(key.scopes)}
