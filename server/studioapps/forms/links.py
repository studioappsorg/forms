"""Forms' own links that a StudioHub recipe can do instead (hub F7, design §6.8).

Each form's "Add people to a Campaign list" is one link, `campaign:<form id>`, matching the hub's
*Form answer to contact* recipe for that form. The hub lists them, and when the owner switches the
recipe on it tells the link which automation does the same job (`covered_by`), and switches it
off if the owner agreed. The form's settings say so beside the link, so nothing runs twice by
accident. Standalone, none of this is used and the link works as before.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import formsettings
from .db import now, transaction
from .errors import ProblemError

RECIPE = "form_answer_to_contact"


def _link(row: sqlite3.Row, route: formsettings.ToCampaign) -> dict[str, Any]:
    where = f" “{route.list_name}”" if route.list_name else ""
    return {
        "id": f"campaign:{row['id']}",
        "name": f"{row['name']} → Campaign list{where}",
        "recipe": RECIPE,
        "on": route.enabled,
        "match": {"form_id": row["id"]},
        "covered_by": route.covered_by or None,
    }


def listing(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every form whose Campaign link is on, or that a hub automation covers."""
    found = []
    for row in conn.execute("SELECT id, name, settings FROM forms ORDER BY name"):
        route = formsettings.load(row["settings"]).routing.campaign
        if route.enabled or route.covered_by:
            found.append(_link(row, route))
    return found


def change(conn: sqlite3.Connection, link_id: str, on: bool, covered_by: str | None) -> dict[str, Any]:
    kind, _, form_id = link_id.partition(":")
    with transaction(conn):
        row = conn.execute("SELECT id, name, settings FROM forms WHERE id = ?", (form_id,)).fetchone()
        if kind != "campaign" or row is None:
            raise ProblemError(404, "no-link", f"Forms has no link {link_id!r}", None)
        settings = formsettings.load(row["settings"])
        route = settings.routing.campaign
        route.enabled = bool(on)
        route.covered_by = (covered_by or "").strip()[:100]
        conn.execute(
            "UPDATE forms SET settings = ?, updated_at = ? WHERE id = ?",
            (settings.model_dump_json(), now(), form_id),
        )
    return _link(row, route)
