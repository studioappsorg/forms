"""The Demo module's sample business (StudioHub README "Demo accounts"; the format is
studioappsorg/demo docs/formats/forms.md, format 1).

StudioHub calls `GET /_studio/accounts/{a}/demo` (is the account empty?) and
`POST /_studio/accounts/{a}/demo/load`. Loading writes straight to the account's database in one
transaction, with the dates it's given: each form (checked like a form saved in the app), published
and open, its visits by day, and its answers with their notes. Nothing is emailed or passed on to
Campaign, Ledger, webhooks or the hub, because what it loads is the past.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from pydantic import ValidationError

from .db import now
from .definition import Definition
from .formsettings import FormSettings
from .ids import new_id
from .validate import contact_details, display

FORMAT = 1

DATA_TABLES = (
    # Children before parents. The account's settings and people stay.
    "consent_records",
    "submission_notes",
    "files",
    "submissions",
    "form_views",
    "form_versions",
    "forms",
    "jobs",
    "hub_actions",
)


class DemoError(ValueError):
    """The document can't be loaded; the message says why."""


def is_empty(conn: sqlite3.Connection) -> bool:
    for table in ("forms", "submissions"):
        if conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            return False
    return True


def clear(conn: sqlite3.Connection) -> None:
    """Empty the account's records, for a reset. Call inside a transaction."""
    have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    for table in DATA_TABLES:
        if table in have:
            conn.execute(f"DELETE FROM {table}")


def _ms(moment: str | None) -> str | None:
    """The format's `…:00Z` as Forms stores moments (milliseconds)."""
    if not moment:
        return None
    return moment[:-1] + ".000Z" if moment.endswith("Z") and "." not in moment else moment


def load(conn: sqlite3.Connection, doc: dict[str, Any]) -> dict[str, Any]:
    """Load the document. Call inside a transaction. Returns {ids, counts, warnings}."""
    if doc.get("format") != FORMAT:
        raise DemoError(f"Forms loads format {FORMAT}, not {doc.get('format')}")
    records: dict[str, Any] = doc.get("records") or {}
    stamp = now()
    ids: dict[str, str] = {}
    warnings: list[str] = []
    answered = 0

    for f in records.get("forms", []):
        try:
            definition = Definition.model_validate(f["definition"])
            settings = FormSettings.model_validate(f.get("settings") or {})
        except ValidationError as exc:
            raise DemoError(f"Form {f['key']}: {exc.errors()[0]['msg']} at {exc.errors()[0]['loc']}") from exc
        form_id = new_id("form")
        published = _ms(f.get("published_at")) or stamp
        draft = definition.model_dump_json()
        conn.execute(
            "INSERT INTO forms (id, name, slug, status, draft, revision, settings, published_version,"
            " published_revision, created_at, updated_at) VALUES (?, ?, ?, 'open', ?, 1, ?, 1, 1, ?, ?)",
            (form_id, f["name"], f["slug"], draft, settings.model_dump_json(), published, published),
        )
        conn.execute(
            "INSERT INTO form_versions (form_id, version, definition, published_at, published_by)"
            " VALUES (?, 1, ?, ?, 'Priya Nair')",
            (form_id, draft, published),
        )
        for view in f.get("views", []):
            conn.execute(
                "INSERT INTO form_views (form_id, day, views) VALUES (?, ?, ?)"
                " ON CONFLICT (form_id, day) DO UPDATE SET views = views + excluded.views",
                (form_id, view["day"], int(view["views"])),
            )
        consents = {field.key: field.text for field in definition.fields if field.type == "consent"}
        for s in f.get("submissions", []):
            answers: dict[str, Any] = s.get("answers") or {}
            submission_id = new_id("submission")
            created = _ms(s.get("created_at")) or stamp
            contact = contact_details(definition, answers)
            search = " ".join(display(v) for v in answers.values() if v not in (None, "", [])).lower()
            conn.execute(
                "INSERT INTO submissions (id, form_id, version, status, starred, answers, name, email,"
                " search, spam_reason, created_at, updated_at) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    submission_id,
                    form_id,
                    s.get("status", "new"),
                    int(bool(s.get("starred"))),
                    json.dumps(answers),
                    s.get("name") or contact.get("name", ""),
                    (s.get("email") or contact.get("email", "")).lower(),
                    search,
                    "Looked like spam" if s.get("status") == "spam" else "",
                    created,
                    created,
                ),
            )
            for key, wording in consents.items():
                if answers.get(key) is True:
                    conn.execute(
                        "INSERT INTO consent_records (id, submission_id, form_id, version, field_key,"
                        " wording, email, created_at) VALUES (?, ?, ?, 1, ?, ?, ?, ?)",
                        (
                            new_id("consent"),
                            submission_id,
                            form_id,
                            key,
                            wording,
                            (s.get("email") or "").lower(),
                            created,
                        ),
                    )
            for note in s.get("notes", []):
                conn.execute(
                    "INSERT INTO submission_notes (id, submission_id, author, body, created_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (
                        new_id("note"),
                        submission_id,
                        note.get("author", ""),
                        note["body"],
                        _ms(note.get("at")) or stamp,
                    ),
                )
            ids[s["key"]] = submission_id
            answered += 1
        ids[f["key"]] = form_id
    return {
        "ids": ids,
        "counts": {"forms": len(records.get("forms", [])), "submissions": answered},
        "warnings": warnings,
    }
