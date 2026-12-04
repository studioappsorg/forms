"""/api/v1/settings: install-wide settings, one group at a time.

Secrets (passwords, keys, tokens) are never sent back: each comes back as `<name>_set`.
When updating, leave a secret out (or send null) to keep it, or send "" to clear it."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ValidationError

from ..config import Settings as AppSettings
from ..db import transaction
from ..deps import Db, ReadKey, WriteKey
from ..errors import ProblemError
from ..repositories import settings

router = APIRouter(prefix="/settings", tags=["Settings"])


def _public(group: str, value: BaseModel) -> dict[str, Any]:
    data = value.model_dump(mode="json")
    for name in settings.SECRETS.get(group, ()):
        data[f"{name}_set"] = bool(data.pop(name, ""))
    return data


def all_settings(conn: Any, app: AppSettings) -> dict[str, Any]:
    out: dict[str, Any] = {
        group: _public(group, settings.get_group(conn, group, model))
        for group, model in settings.GROUPS.items()
    }
    out["base_url"] = app.public_url
    return out


@router.get("", summary="All settings")
def get_settings(request: Request, conn: Db, _: ReadKey) -> dict[str, Any]:
    return all_settings(conn, request.app.state.settings)


@router.patch("/{group}", summary="Change one group of settings")
def update_group(group: str, body: dict[str, Any], request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    """Send the fields to change; others keep their current values."""
    model = settings.GROUPS.get(group)
    if model is None:
        raise ProblemError(
            404, "not-found", "No such settings group", f"Groups: {', '.join(settings.GROUPS)}."
        )
    with transaction(conn):
        current = settings.get_group(conn, group, model).model_dump(mode="json")
        for name in settings.SECRETS.get(group, ()):
            if body.get(name) is None:
                body.pop(name, None)  # keep the stored secret
        unknown = set(body) - set(model.model_fields)
        if unknown:
            raise ProblemError(
                422, "validation", "Unknown settings", f"Not part of {group}: {', '.join(sorted(unknown))}."
            )
        try:
            updated = model.model_validate({**current, **body})
        except ValidationError as exc:
            errors = [
                {"location": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()
            ]
            raise ProblemError(
                422, "validation", "The request is not valid", "See `errors` for each problem.", errors=errors
            ) from None
        settings.put_group(conn, group, updated)
    return all_settings(conn, request.app.state.settings)
