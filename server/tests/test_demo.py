"""The Demo module's sample business (demo.py): Swan River Yoga's forms and six months of answers.

`tests/demo/forms-demo.json` is Demo's document for Forms, made with
`studio-demo build --app forms --now 2026-12-12T07:30:00Z` (studioappsorg/demo). Make it again
when the format or the sample business changes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from studioapps.forms.config import Settings
from studioapps.forms.db import connect

from .test_hub import BASE, IDS, _fresh, app, behind, person, signed

__all__ = ["_fresh", "app", "behind"]

DOC: dict[str, Any] = json.loads((Path(__file__).parent / "demo" / "forms-demo.json").read_text())
LOAD = "/_studio/accounts/acme/demo/load"


def body(**changes: Any) -> dict[str, Any]:
    return {
        **DOC,
        "business": {"name": "Swan River Yoga"},
        "people": {},
        "refs": {},
        "replace": False,
        **changes,
    }


def provision(app: TestClient) -> None:
    app.post(
        "/_studio/accounts/acme/provision", json={"account_id": IDS["acme"]}, headers=signed()
    ).raise_for_status()


def count(behind: Settings, sql: str) -> int:
    conn = connect(behind.data_dir / "acme" / "forms" / "forms.db")
    try:
        return int(conn.execute(sql).fetchone()[0])
    finally:
        conn.close()


def test_loads_the_forms_and_their_answers(app: TestClient, behind: Settings) -> None:
    provision(app)
    assert app.get("/_studio/manifest").json()["demo"] == {"format": 1}
    assert app.get("/_studio/accounts/acme/demo", headers=signed()).json() == {"empty": True, "format": 1}
    r = app.post(LOAD, json=body(), headers=signed())
    assert r.status_code == 200, r.text
    result = r.json()
    forms = DOC["records"]["forms"]
    assert result["counts"] == {"forms": 4, "submissions": sum(len(f["submissions"]) for f in forms)}
    assert app.get("/_studio/accounts/acme/demo", headers=signed()).json()["empty"] is False
    assert count(behind, "SELECT COUNT(*) FROM jobs") == 0  # nothing emailed or passed on
    # The owner sees them like any others: open, with answers, Sarah's note on hers.
    listed = app.get(f"{BASE}/forms", headers=person()).json()["data"]
    assert {f["slug"] for f in listed} == {"new-student", "workplace-yoga", "newsletter", "feedback"}
    assert all(f["status"] == "open" for f in listed)
    assert count(behind, "SELECT COUNT(*) FROM submission_notes") == 1
    assert count(behind, "SELECT COUNT(*) FROM consent_records") > 0
    # And the public form still takes new answers.
    page = app.get(
        "/forms/f/new-student", headers={"X-Studio-Account": "acme", "X-Studio-Account-Id": IDS["acme"]}
    )
    assert page.status_code == 200 and "Welcome to Swan River Yoga" in page.text


def test_only_into_an_empty_account_unless_replacing(app: TestClient, behind: Settings) -> None:
    provision(app)
    assert app.post(LOAD, json=body(), headers=signed()).status_code == 200
    assert app.post(LOAD, json=body(), headers=signed()).status_code == 409
    again = app.post(LOAD, json=body(replace=True), headers=signed())
    assert again.status_code == 200, again.text
    assert count(behind, "SELECT COUNT(*) FROM forms") == 4
    assert app.post(LOAD, json=body()).status_code == 401
    assert app.post(LOAD, json=body(format=2, replace=True), headers=signed()).status_code == 422
    bad = json.loads(json.dumps(DOC))
    bad["records"]["forms"][0]["definition"]["fields"][0]["type"] = "nonsense"
    assert (
        app.post(LOAD, json=body(records=bad["records"], replace=True), headers=signed()).status_code == 422
    )
