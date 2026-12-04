"""/api/v1/keys: API keys for scripts and other Studio apps. Owners only.

A new key is shown once, in the response that creates it; afterwards only its first
characters are known.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Response
from pydantic import Field

from ..auth import SCOPES, create_key
from ..db import now, transaction
from ..deps import Db, OwnerPrincipal
from ..errors import ProblemError, not_found
from ..schemas import Strict

router = APIRouter(prefix="/keys", tags=["API keys"])


class KeyCreate(Strict):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    scopes: list[str] = Field(default_factory=lambda: ["read", "write"])


def _public(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "prefix": row["prefix"],
        "scopes": row["scopes"].split(),
        "created_at": row["created_at"],
        "last_used_at": row["last_used_at"],
        "revoked_at": row["revoked_at"],
    }


@router.get("", summary="List API keys")
def list_keys(conn: Db, _: OwnerPrincipal) -> dict[str, Any]:
    rows = conn.execute("SELECT * FROM api_keys ORDER BY id DESC").fetchall()
    return {"data": [_public(r) for r in rows]}


@router.post("", status_code=201, summary="Create an API key")
def add_key(body: KeyCreate, conn: Db, _: OwnerPrincipal) -> dict[str, Any]:
    scopes = frozenset(body.scopes)
    unknown = scopes - set(SCOPES)
    if unknown or not scopes:
        raise ProblemError(
            422, "bad-scopes", "Unknown scopes", f"Choose one or more of: {', '.join(SCOPES)}."
        )
    with transaction(conn):
        key = create_key(conn, body.name, scopes)
    row = conn.execute("SELECT * FROM api_keys WHERE id = ?", (key.id,)).fetchone()
    return {**_public(row), "token": key.token}


@router.delete("/{key_id}", status_code=204, summary="Revoke an API key")
def revoke_key(key_id: str, conn: Db, _: OwnerPrincipal) -> Response:
    with transaction(conn):
        changed = conn.execute(
            "UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL", (now(), key_id)
        ).rowcount
    if not changed:
        raise not_found("API key", key_id)
    return Response(status_code=204)
