"""0.15: numbered pages, for lists a window at a time."""

from __future__ import annotations

from fastapi.testclient import TestClient

from .conftest import Browser
from .test_inbox import send
from .test_publish_submit import published


def test_answers_by_number(client: TestClient, owner: Browser) -> None:
    form = published(owner)
    sent = [send(client, name=f"Person {n}") for n in range(5)]
    base = f"/forms/{form['id']}/submissions"
    seen = []
    for offset in (0, 2, 4):
        page = owner.get(f"{base}?limit=2&offset={offset}").json()
        assert page["total"] == 5 and page["next_cursor"] is None and page["counts"]["inbox"] == 5
        seen += [s["id"] for s in page["data"]]
    assert seen == sent[::-1]
    assert owner.get(f"{base}?q=person+3&limit=2&offset=0").json()["total"] == 1
    assert "total" not in owner.get(base).json()


def test_forms_by_number(owner: Browser) -> None:
    made = [owner.post("/forms", json={"name": f"Form {n}"}).json()["id"] for n in range(3)]
    page = owner.get("/forms?limit=2&offset=1").json()
    assert page["total"] == 3 and [f["id"] for f in page["data"]] == [made[1], made[0]]
    assert owner.get("/forms?q=form+2&limit=2&offset=0").json()["total"] == 1
    first = owner.get("/forms?limit=2").json()
    rest = owner.get(f"/forms?limit=2&cursor={first['next_cursor']}").json()
    assert [f["id"] for f in first["data"] + rest["data"]] == made[::-1]
