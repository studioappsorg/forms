"""/api/v1/users: the people who can log in.

Owners manage logins and API keys; members do everything else. The first account is an
owner, and the last owner can't be removed or made a member, so there's always one.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Response
from pydantic import EmailStr, Field

from .. import accounts
from ..db import transaction
from ..deps import Db, OwnerPrincipal, UserPrincipal
from ..errors import ProblemError, not_found
from ..schemas import Strict, normalise_email

router = APIRouter(prefix="/users", tags=["Users"])
Role = Literal["owner", "member"]


class UserCreate(Strict):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=200)]
    """A starting password to pass on to them; they can change it after logging in."""
    role: Role = "member"


class UserUpdate(Strict):
    role: Role


def _owners(conn: sqlite3.Connection) -> int:
    count: int = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'owner'").fetchone()[0]
    return count


@router.get("", summary="List users")
def list_users(conn: Db, _: UserPrincipal) -> dict[str, Any]:
    rows = conn.execute("SELECT * FROM users ORDER BY created_at").fetchall()
    return {"data": [accounts.public_user(r) for r in rows]}


@router.post("", status_code=201, summary="Add a user")
def add_user(body: UserCreate, conn: Db, _: OwnerPrincipal) -> dict[str, Any]:
    email = normalise_email(body.email)
    problem = accounts.password_problem(body.password, email)
    if problem:
        raise ProblemError(422, "weak-password", "Choose a stronger password", problem)
    try:
        with transaction(conn):
            user_id = accounts.create_user(
                conn, email=email, name=body.name, password=body.password, role=body.role
            )
    except sqlite3.IntegrityError:
        raise ProblemError(409, "email-exists", "Already a user", f"{email} can already log in.") from None
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return accounts.public_user(row)


@router.patch("/{user_id}", summary="Change someone's role")
def update_user(user_id: str, body: UserUpdate, conn: Db, _: OwnerPrincipal) -> dict[str, Any]:
    with transaction(conn):
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            raise not_found("User", user_id)
        if row["role"] == "owner" and body.role != "owner" and _owners(conn) == 1:
            raise ProblemError(409, "last-owner", "Keep one owner", "Make someone else an owner first.")
        conn.execute("UPDATE users SET role = ? WHERE id = ?", (body.role, user_id))
    return accounts.public_user(conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


@router.delete("/{user_id}", status_code=204, summary="Remove a user")
def remove_user(user_id: str, conn: Db, person: OwnerPrincipal) -> Response:
    """Logs them out everywhere. You can't remove yourself, so there's always someone left."""
    if user_id == person.id:
        raise ProblemError(
            409, "cant-remove-self", "Can't remove yourself", "Ask another owner to remove you."
        )
    with transaction(conn):
        if not conn.execute("DELETE FROM users WHERE id = ?", (user_id,)).rowcount:
            raise not_found("User", user_id)
    return Response(status_code=204)
