"""Forms: their records and draft definitions.

Writes happen inside the caller's transaction (see db.transaction)."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from pydantic import ValidationError

from ..db import now
from ..definition import Definition
from ..errors import ProblemError, not_found
from ..ids import new_id

SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")


def validation_problem(exc: ValidationError, prefix: str = "definition") -> ProblemError:
    errors = []
    for err in exc.errors():
        location = ".".join(str(p) for p in (prefix, *err["loc"]))
        message = err["msg"].removeprefix("Value error, ")
        errors.append({"location": location, "message": message})
    return ProblemError(
        422, "validation", "The form isn't valid", "See `errors` for each problem.", errors=errors
    )


def parse_definition(data: Any) -> Definition:
    try:
        return Definition.model_validate(data)
    except ValidationError as exc:
        raise validation_problem(exc) from None


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:64].strip("-")
    return slug or "form"


def free_slug(conn: sqlite3.Connection, wanted: str, exclude_id: str | None = None) -> str:
    base, n = slugify(wanted), 2
    slug = base
    while conn.execute("SELECT 1 FROM forms WHERE slug = ? AND id IS NOT ?", (slug, exclude_id)).fetchone():
        slug, n = f"{base[:60]}-{n}", n + 1
    return slug


def check_slug(conn: sqlite3.Connection, slug: str, form_id: str) -> str:
    slug = slug.strip().lower()
    if not SLUG.match(slug):
        raise ProblemError(
            422,
            "bad-slug",
            "Choose a different address",
            "Use 1-64 lower-case letters, digits and hyphens, not starting or ending with a hyphen.",
        )
    if conn.execute("SELECT 1 FROM forms WHERE slug = ? AND id != ?", (slug, form_id)).fetchone():
        raise ProblemError(409, "slug-taken", "Address already used", f"Another form uses /f/{slug}.")
    return slug


def create(conn: sqlite3.Connection, name: str, definition: Definition, slug: str | None = None) -> str:
    form_id = new_id("form")
    stamp = now()
    conn.execute(
        "INSERT INTO forms (id, name, slug, draft, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        (
            form_id,
            name,
            check_slug(conn, slug, form_id) if slug else free_slug(conn, name),
            definition.model_dump_json(),
            stamp,
            stamp,
        ),
    )
    return form_id


def get_row(conn: sqlite3.Connection, form_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute("SELECT * FROM forms WHERE id = ?", (form_id,)).fetchone()
    if row is None:
        raise not_found("Form", form_id)
    return row


def draft(row: sqlite3.Row) -> Definition:
    return Definition.model_validate_json(row["draft"])


def save_draft(
    conn: sqlite3.Connection, form_id: str, definition: Definition, revision: int | None = None
) -> int:
    """Store a new draft. With `revision`, refuse if someone saved since that revision."""
    row = get_row(conn, form_id)
    if revision is not None and revision != row["revision"]:
        raise ProblemError(
            409,
            "edit-conflict",
            "Changed somewhere else",
            "This form was saved from another window or by someone else. Reload to see the latest.",
            revision=row["revision"],
        )
    new_revision: int = row["revision"] + 1
    conn.execute(
        "UPDATE forms SET draft = ?, revision = ?, updated_at = ? WHERE id = ?",
        (definition.model_dump_json(), new_revision, now(), form_id),
    )
    return new_revision


def publish(conn: sqlite3.Connection, form_id: str, by: str) -> int:
    """Freeze the draft as the next version and open the form if it was a draft."""
    row = get_row(conn, form_id)
    version: int = (row["published_version"] or 0) + 1
    stamp = now()
    conn.execute(
        "INSERT INTO form_versions (form_id, version, definition, published_at, published_by)"
        " VALUES (?, ?, ?, ?, ?)",
        (form_id, version, row["draft"], stamp, by),
    )
    status = "open" if row["status"] == "draft" else row["status"]
    conn.execute(
        "UPDATE forms SET published_version = ?, published_revision = revision, status = ?, updated_at = ?"
        " WHERE id = ?",
        (version, status, stamp, form_id),
    )
    return version


def version(conn: sqlite3.Connection, form_id: str, number: int) -> Definition:
    row = conn.execute(
        "SELECT definition FROM form_versions WHERE form_id = ? AND version = ?", (form_id, number)
    ).fetchone()
    if row is None:
        raise ProblemError(404, "not-found", "Version not found", f"This form has no version {number}.")
    return Definition.model_validate_json(row["definition"])


def by_slug(conn: sqlite3.Connection, slug: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute("SELECT * FROM forms WHERE slug = ?", (slug.lower(),)).fetchone()
    return row


def summary(row: sqlite3.Row) -> dict[str, Any]:
    definition = json.loads(row["draft"])
    columns = set(row.keys())  # submission counts are only there when the query added them
    return {
        "id": row["id"],
        "name": row["name"],
        "slug": row["slug"],
        "status": row["status"],
        "title": definition.get("title", ""),
        "fields": sum(
            1
            for f in definition.get("fields", [])
            if f.get("type") not in ("heading", "paragraph", "divider")
        ),
        "published_version": row["published_version"],
        "unpublished_changes": row["published_revision"] != row["revision"],
        "submissions": row["submissions"] if "submissions" in columns else None,
        "new_submissions": row["new_submissions"] if "new_submissions" in columns else None,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def full(row: sqlite3.Row, base_url: str) -> dict[str, Any]:
    return {
        **summary(row),
        "revision": row["revision"],
        "url": f"{base_url}/f/{row['slug']}",
        "definition": json.loads(row["draft"]),
    }
