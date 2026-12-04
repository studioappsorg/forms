"""/api/v1/forms: building forms.

A form's `definition` is the draft being edited: its title, intro, fields and thank-you.
Send the whole definition back to save it, with the `revision` you loaded so two people
(or two tabs) can't silently overwrite each other. The field endpoints change one field
at a time, for scripts.
"""

from __future__ import annotations

import sqlite3
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field, ValidationError

from .. import formsettings, render, templates, uploads
from ..config import Settings as AppSettings
from ..db import now, transaction
from ..definition import Definition, unique_key
from ..deps import Db, IdempotencyKey, Paging, ReadKey, WriteKey, fingerprint, run_write
from ..errors import ProblemError
from ..repositories import forms
from ..repositories import settings as settings_repo
from ..repositories.settings import Business
from ..schemas import Strict

router = APIRouter(prefix="/forms", tags=["Forms"])
templates_router = APIRouter()


class FormCreate(Strict):
    name: Annotated[str, Field(min_length=1, max_length=200)]
    starter: Literal["contact", "enquiry", "quote", "rsvp", "feedback", "blank"] = "contact"
    """What to begin with: one of the templates (see GET /templates), or blank."""
    definition: dict[str, Any] | None = None
    """A complete definition instead of a starter (e.g. copied from another install)."""
    slug: str | None = None


class FormUpdate(Strict):
    name: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    slug: str | None = None
    definition: dict[str, Any] | None = None
    revision: int | None = None
    """The revision you loaded. When given, the save is refused if the form changed since."""


class FieldAdd(Strict):
    field: dict[str, Any]
    """The field; `key` is optional and made from the label when missing."""
    position: Annotated[int, Field(ge=0)] | None = None
    """Where to put it (0 = first). Default: last."""


class FieldOrder(Strict):
    keys: list[str]


class PreviewRequest(Strict):
    definition: dict[str, Any] | None = None
    """Preview this instead of the saved draft (the builder sends unsaved changes)."""


def _base(request: Request) -> str:
    app: AppSettings = request.app.state.settings
    return app.public_url


COUNTS = (
    "(SELECT COUNT(*) FROM submissions s WHERE s.form_id = f.id AND s.status != 'spam') AS submissions,"
    " (SELECT COUNT(*) FROM submissions s WHERE s.form_id = f.id AND s.status = 'new') AS new_submissions"
)


def _form(conn: sqlite3.Connection, request: Request, form_id: str) -> dict[str, Any]:
    row = conn.execute(f"SELECT f.*, {COUNTS} FROM forms f WHERE f.id = ?", (form_id,)).fetchone()
    if row is None:
        forms.get_row(conn, form_id)  # raises not found
    out = forms.full(row, _base(request))
    published = conn.execute(
        "SELECT published_at, published_by FROM form_versions WHERE form_id = ? AND version = ?",
        (form_id, row["published_version"]),
    ).fetchone()
    out["published_at"] = published["published_at"] if published else None
    out["published_by"] = published["published_by"] if published else None
    return out


@templates_router.get("/templates", summary="Starter templates for new forms", tags=["Forms"])
def list_templates(_: ReadKey) -> dict[str, Any]:
    return {
        "data": [
            {
                "id": t.id,
                "name": t.name,
                "description": t.description,
                "definition": t.build(t.name).model_dump(),
            }
            for t in templates.TEMPLATES.values()
        ]
    }


@router.get("", summary="List forms")
def list_forms(
    conn: Db,
    _: ReadKey,
    page: Paging,
    status: Literal["draft", "open", "closed"] | None = None,
    q: Annotated[str | None, Query(max_length=200, description="Search names and titles")] = None,
) -> dict[str, Any]:
    """Newest first."""
    sql, args = f"SELECT f.*, {COUNTS} FROM forms f WHERE 1 = 1", []
    if page.after:
        sql += " AND f.id < ?"
        args.append(page.after)
    if status:
        sql += " AND f.status = ?"
        args.append(status)
    if q:
        sql += " AND (f.name LIKE ? ESCAPE '\\' OR json_extract(f.draft, '$.title') LIKE ? ESCAPE '\\')"
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        args += [like, like]
    sql += " ORDER BY f.id DESC LIMIT ?"
    rows = conn.execute(sql, (*args, page.limit + 1)).fetchall()
    return page.result([forms.summary(r) for r in rows])


@router.post("", status_code=201, summary="Create a form")
def create_form(
    body: FormCreate, request: Request, conn: Db, key: WriteKey, idempotency_key: IdempotencyKey = None
) -> Any:
    def action() -> tuple[int, Any]:
        definition = (
            forms.parse_definition(body.definition)
            if body.definition
            else templates.build(body.starter, body.name)
        )
        form_id = forms.create(conn, body.name, definition, body.slug)
        if key.kind == "user":
            # New answers are emailed to whoever made the form, until they choose otherwise.
            row = conn.execute("SELECT email FROM users WHERE id = ?", (key.id,)).fetchone()
            if row:
                settings = formsettings.FormSettings()
                settings.notifications.to = [row["email"]]
                conn.execute(
                    "UPDATE forms SET settings = ? WHERE id = ?", (settings.model_dump_json(), form_id)
                )
        return 201, _form(conn, request, form_id)

    return run_write(conn, key, idempotency_key, fingerprint(request, body), action)


@router.get("/{form_id}", summary="A form, with its draft definition")
def get_form(form_id: str, request: Request, conn: Db, _: ReadKey) -> dict[str, Any]:
    return _form(conn, request, form_id)


@router.patch("/{form_id}", summary="Rename a form, change its address or save its definition")
def update_form(form_id: str, body: FormUpdate, request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        row = forms.get_row(conn, form_id)
        if body.definition is not None:
            forms.save_draft(conn, form_id, forms.parse_definition(body.definition), body.revision)
        elif body.revision is not None and body.revision != row["revision"]:
            forms.save_draft(conn, form_id, forms.draft(row), body.revision)  # raises the conflict
        if body.name is not None:
            conn.execute("UPDATE forms SET name = ? WHERE id = ?", (body.name, form_id))
        if body.slug is not None:
            conn.execute(
                "UPDATE forms SET slug = ? WHERE id = ?",
                (forms.check_slug(conn, body.slug, form_id), form_id),
            )
        if body.name is not None or body.slug is not None:
            conn.execute("UPDATE forms SET updated_at = ? WHERE id = ?", (now(), form_id))
    return _form(conn, request, form_id)


@router.delete("/{form_id}", status_code=204, summary="Delete a form and everything sent with it")
def delete_form(form_id: str, request: Request, conn: Db, _: WriteKey) -> Response:
    with transaction(conn):
        forms.get_row(conn, form_id)
        conn.execute("DELETE FROM forms WHERE id = ?", (form_id,))
    uploads.sweep(conn, request.app.state.settings)
    return Response(status_code=204)


@router.post("/{form_id}/duplicate", status_code=201, summary="Copy a form")
def duplicate_form(form_id: str, request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    """The copy starts as a draft with the same fields and settings, and no submissions."""
    with transaction(conn):
        row = forms.get_row(conn, form_id)
        new_id = forms.create(conn, f"{row['name']} (copy)", forms.draft(row))
        conn.execute("UPDATE forms SET settings = ? WHERE id = ?", (row["settings"], new_id))
    return _form(conn, request, new_id)


# ---------------------------------------------------------------------------
# Settings


@router.get("/{form_id}/settings", summary="Notifications and the auto-reply")
def get_settings(form_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return formsettings.load(forms.get_row(conn, form_id)["settings"]).model_dump(mode="json")


@router.patch("/{form_id}/settings", summary="Change notifications or the auto-reply")
def update_settings(form_id: str, body: dict[str, Any], conn: Db, _: WriteKey) -> dict[str, Any]:
    """Send only the groups and fields that change, e.g. `{"autoreply": {"enabled": true}}`.
    Changes apply to the next answer straight away; there's nothing to publish."""
    with transaction(conn):
        row = forms.get_row(conn, form_id)
        try:
            updated = formsettings.merged(formsettings.load(row["settings"]), body)
        except ValidationError as exc:
            raise forms.validation_problem(exc, "settings") from None
        conn.execute(
            "UPDATE forms SET settings = ?, updated_at = ? WHERE id = ?",
            (updated.model_dump_json(), now(), form_id),
        )
    return updated.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Publishing


@router.post("/{form_id}/publish", summary="Publish the draft")
def publish(form_id: str, request: Request, conn: Db, key: WriteKey) -> dict[str, Any]:
    """Freezes the draft as the next version: from now on visitors see it, and new answers are
    checked against it. A draft form opens; a closed form stays closed."""
    with transaction(conn):
        row = forms.get_row(conn, form_id)
        definition = forms.draft(row)
        if not definition.inputs():
            raise ProblemError(
                422, "no-questions", "Add a question first", "A form needs at least one question to publish."
            )
        forms.publish(conn, form_id, key.name)
    return _form(conn, request, form_id)


@router.post("/{form_id}/close", summary="Stop taking answers")
def close(form_id: str, request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        row = forms.get_row(conn, form_id)
        if row["published_version"] is None:
            raise ProblemError(
                409, "not-published", "Not published yet", "Publish the form before closing it."
            )
        conn.execute("UPDATE forms SET status = 'closed', updated_at = ? WHERE id = ?", (now(), form_id))
    return _form(conn, request, form_id)


@router.post("/{form_id}/open", summary="Take answers again")
def reopen(form_id: str, request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        row = forms.get_row(conn, form_id)
        if row["published_version"] is None:
            raise ProblemError(409, "not-published", "Not published yet", "Publish the form to open it.")
        conn.execute("UPDATE forms SET status = 'open', updated_at = ? WHERE id = ?", (now(), form_id))
    return _form(conn, request, form_id)


@router.get("/{form_id}/versions", summary="Published versions")
def versions(form_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    forms.get_row(conn, form_id)
    rows = conn.execute(
        "SELECT v.version, v.published_at, v.published_by,"
        " (SELECT COUNT(*) FROM submissions s WHERE s.form_id = v.form_id AND s.version = v.version)"
        " AS submissions FROM form_versions v WHERE v.form_id = ? ORDER BY v.version DESC",
        (form_id,),
    ).fetchall()
    return {"data": [dict(r) for r in rows]}


@router.get("/{form_id}/versions/{number}", summary="One published version's definition")
def get_version(form_id: str, number: int, conn: Db, _: ReadKey) -> dict[str, Any]:
    forms.get_row(conn, form_id)
    return {"version": number, "definition": forms.version(conn, form_id, number).model_dump(mode="json")}


# ---------------------------------------------------------------------------
# One field at a time


def _change(conn: sqlite3.Connection, request: Request, form_id: str, edit: Any) -> dict[str, Any]:
    with transaction(conn):
        row = forms.get_row(conn, form_id)
        data = forms.draft(row).model_dump(mode="json")
        edit(data)
        forms.save_draft(conn, form_id, forms.parse_definition(data))
    return _form(conn, request, form_id)


def _index(data: dict[str, Any], key: str) -> int:
    for i, f in enumerate(data["fields"]):
        if f["key"] == key:
            return i
    raise ProblemError(404, "not-found", "Field not found", f"This form has no field {key!r}.")


@router.post("/{form_id}/fields", status_code=201, summary="Add a field")
def add_field(form_id: str, body: FieldAdd, request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    def edit(data: dict[str, Any]) -> None:
        field = dict(body.field)
        if not field.get("key"):
            field["key"] = unique_key(
                Definition.model_validate(data), str(field.get("label") or field.get("type") or "field")
            )
        position = len(data["fields"]) if body.position is None else min(body.position, len(data["fields"]))
        data["fields"].insert(position, field)

    return _change(conn, request, form_id, edit)


@router.patch("/{form_id}/fields/{key}", summary="Change a field")
def update_field(
    form_id: str, key: str, body: dict[str, Any], request: Request, conn: Db, _: WriteKey
) -> dict[str, Any]:
    """Send only what changes. The key itself can't change: answers are stored under it."""
    if "key" in body and body["key"] != key:
        raise ProblemError(422, "key-fixed", "A field's key can't change", "Add a new field instead.")

    def edit(data: dict[str, Any]) -> None:
        i = _index(data, key)
        data["fields"][i] = {**data["fields"][i], **body, "key": key}

    return _change(conn, request, form_id, edit)


@router.delete("/{form_id}/fields/{key}", summary="Remove a field")
def remove_field(form_id: str, key: str, request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    """Answers already sent keep it; the field just stops appearing on the form."""

    def edit(data: dict[str, Any]) -> None:
        del data["fields"][_index(data, key)]

    return _change(conn, request, form_id, edit)


@router.put("/{form_id}/fields/order", summary="Reorder fields")
def order_fields(form_id: str, body: FieldOrder, request: Request, conn: Db, _: WriteKey) -> dict[str, Any]:
    """Send every field's key, in the new order."""

    def edit(data: dict[str, Any]) -> None:
        by_key = {f["key"]: f for f in data["fields"]}
        if sorted(body.keys) != sorted(by_key):
            raise ProblemError(
                422, "bad-order", "List every field once", "Send each field's key exactly once."
            )
        data["fields"] = [by_key[k] for k in body.keys]

    return _change(conn, request, form_id, edit)


# ---------------------------------------------------------------------------
# Preview


@router.post("/{form_id}/preview", summary="The form as visitors will see it")
def preview(form_id: str, body: PreviewRequest, conn: Db, _: ReadKey) -> dict[str, Any]:
    """HTML for the builder's preview. Nothing in it can be sent."""
    row = forms.get_row(conn, form_id)
    definition = forms.parse_definition(body.definition) if body.definition is not None else forms.draft(row)
    business = settings_repo.get_group(conn, "business", Business)
    page = render.Page(business=business.name, preview=True)
    return {"html": render.page_html(definition, page)}


@router.get("/{form_id}/field-key", summary="Suggest a key for a new field")
def suggest_key(
    form_id: str, conn: Db, _: ReadKey, label: Annotated[str, Query(max_length=300)] = ""
) -> dict[str, str]:
    return {"key": unique_key(forms.draft(forms.get_row(conn, form_id)), label or "field")}
