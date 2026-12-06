"""Finding things in Forms: forms by name or title, and answers by any word in them. StudioHub's
search everywhere asks through `/_studio/.../search` (contract 2, design §7.4), using the same
word match as the answers screen's search box. Owners and members alike read every form's
answers; spam is left out.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

FORMS = (
    "SELECT id, name, status, draft FROM forms"
    " WHERE lower(name) LIKE ? ESCAPE '\\' OR lower(json_extract(draft, '$.title')) LIKE ? ESCAPE '\\'"
    " ORDER BY updated_at DESC LIMIT ?"
)
STATUS = {"draft": "Draft", "open": "Open", "closed": "Closed"}


def _joined(*parts: object) -> str:
    return " · ".join(str(p) for p in parts if p)


def like(word: str) -> str:
    """A LIKE pattern for one word, its wildcards taken literally (as the answers screen does)."""
    return "%" + word.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def find(conn: sqlite3.Connection, q: str, limit: int = 8) -> list[dict[str, Any]]:
    """Forms, then answers, matching `q`."""
    words = q.lower().split()[:10]
    if not words:
        return []
    found: list[dict[str, Any]] = []
    for row in conn.execute(FORMS, (like(q.strip()), like(q.strip()), limit)).fetchall():
        title = (json.loads(row["draft"]) or {}).get("title") or ""
        answers = conn.execute(
            "SELECT COUNT(*) FROM submissions WHERE form_id = ? AND status != 'spam'", (row["id"],)
        ).fetchone()[0]
        shown_title = title if title != row["name"] else ""
        count = f"{answers} answer{'s' if answers != 1 else ''}"
        subtitle = _joined(STATUS.get(row["status"]), shown_title, count)
        found.append(
            {
                "type": "form",
                "title": row["name"],
                "subtitle": subtitle,
                "link": f"/forms/{row['id']}/submissions",
            }
        )
    sql = (
        "SELECT s.id, s.form_id, s.name, s.email, s.created_at, f.name AS form_name FROM submissions s"
        " JOIN forms f ON f.id = s.form_id WHERE s.status != 'spam'"
        + " AND s.search LIKE ? ESCAPE '\\'" * len(words)
        + " ORDER BY s.created_at DESC LIMIT ?"
    )
    for row in conn.execute(sql, (*[like(w) for w in words], limit)).fetchall():
        when = row["created_at"][:10]
        found.append(
            {"type": "answer", "title": row["name"] or row["email"] or "An answer",
             "subtitle": _joined(row["form_name"], row["email"] if row["name"] else "", when),
             "link": f"/forms/{row['form_id']}/submissions?open={row['id']}"}
        )  # fmt: skip
    return found[:limit]
