"""0.3: publishing, the hosted page, and sending answers."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.forms.config import Settings
from studioapps.forms.db import connect
from studioapps.forms.definition import Definition
from studioapps.forms.validate import check, check_field

from .conftest import Browser, post_form
from .test_forms import make

QUOTE = {
    "title": "Quote request",
    "fields": [
        {"key": "name", "type": "short_text", "label": "Name", "required": True, "contact": "name"},
        {"key": "email", "type": "email", "label": "Email", "required": True, "contact": "email"},
        {"key": "guests", "type": "number", "label": "Guests", "min": 1, "max": 500, "step": 1},
        {"key": "when", "type": "date", "label": "Date", "min_date": "2026-01-01"},
        {
            "key": "kind",
            "type": "single_choice",
            "label": "Kind",
            "options": ["Wedding", "Birthday"],
            "required": True,
        },
        {"key": "extras", "type": "multiple_choice", "label": "Extras", "options": ["Delivery", "Setup"]},
        {"key": "before", "type": "yes_no", "label": "Ordered before?"},
        {"key": "news", "type": "consent", "text": "Send me news"},
        {"key": "source", "type": "hidden", "default": "website"},
    ],
}

GOOD = {
    "name": "Ann Lee",
    "email": "Ann@Example.com",
    "guests": "80",
    "when": "2026-12-05",
    "kind": "Wedding",
    "extras": ["Setup", "Delivery"],
    "before": "No",
    "news": "yes",
}


def published(owner: Browser, definition: dict[str, Any] | None = None) -> dict[str, Any]:
    form = make(owner, "Quotes", definition=definition or QUOTE)
    response = owner.post(f"/forms/{form['id']}/publish")
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def stored(settings: Settings) -> list[dict[str, Any]]:
    conn = connect(settings.database_path)
    rows = conn.execute("SELECT * FROM submissions ORDER BY id").fetchall()
    conn.close()
    return [{**dict(r), "answers": json.loads(r["answers"])} for r in rows]


def test_draft_forms_are_not_public(client: TestClient, owner: Browser) -> None:
    form = make(owner)
    assert client.get(f"/f/{form['slug']}").status_code == 404
    assert client.post(f"/f/{form['slug']}", data={"name": "x"}).status_code == 404


def test_publish_opens_and_snapshots(client: TestClient, owner: Browser) -> None:
    form = published(owner)
    assert form["status"] == "open"
    assert form["published_version"] == 1
    assert form["unpublished_changes"] is False
    assert form["published_by"] == "Olive Owner"
    page = client.get("/f/quotes")
    assert page.status_code == 200
    assert "Quote request" in page.text
    assert page.headers["cache-control"] == "no-store"
    # Editing the draft doesn't change the public page until it's published again.
    draft = {**QUOTE, "title": "New title"}
    changed = owner.patch(f"/forms/{form['id']}", json={"definition": draft}).json()
    assert changed["unpublished_changes"] is True
    assert "New title" not in client.get("/f/quotes").text
    again = owner.post(f"/forms/{form['id']}/publish").json()
    assert again["published_version"] == 2
    assert "New title" in client.get("/f/quotes").text
    versions = owner.get(f"/forms/{form['id']}/versions").json()["data"]
    assert [v["version"] for v in versions] == [2, 1]
    assert owner.get(f"/forms/{form['id']}/versions/1").json()["definition"]["title"] == "Quote request"


def test_publishing_needs_a_question(owner: Browser) -> None:
    form = make(owner, starter="blank")
    response = owner.post(f"/forms/{form['id']}/publish")
    assert response.status_code == 422


def test_submit_html_flow(client: TestClient, owner: Browser, settings: Settings) -> None:
    published(owner)
    sent = post_form(
        client, "quotes", GOOD, follow_redirects=False, headers={"Referer": "https://shop.example/"}
    )
    assert sent.status_code == 303
    assert sent.headers["location"] == "/f/quotes/thanks"
    assert "Thank you" in client.get("/f/quotes/thanks").text
    [row] = stored(settings)
    assert row["answers"] == {
        "name": "Ann Lee",
        "email": "ann@example.com",
        "guests": 80,
        "when": "2026-12-05",
        "kind": "Wedding",
        "extras": ["Delivery", "Setup"],
        "before": "No",
        "news": True,
        "source": "website",
    }
    assert (row["name"], row["email"], row["version"], row["status"]) == (
        "Ann Lee",
        "ann@example.com",
        1,
        "new",
    )
    assert row["referrer"] == "https://shop.example/"
    assert "wedding" in row["search"]


def test_problems_come_back_on_the_page(client: TestClient, owner: Browser, settings: Settings) -> None:
    published(owner)
    response = post_form(client, "quotes", {**GOOD, "email": "nope", "kind": ""})
    assert response.status_code == 422
    assert "Enter an email address" in response.text
    assert "Choose an answer." in response.text
    assert 'value="Ann Lee"' in response.text  # kept
    assert stored(settings) == []


def test_json_submissions(client: TestClient, owner: Browser) -> None:
    published(owner)
    bad = client.post("/f/quotes", json={"name": "A"}, headers={"Accept": "application/json"})
    assert bad.status_code == 422
    assert set(bad.json()["errors"]) == {"email", "kind"}
    good = client.post("/f/quotes", json={**GOOD, "news": True}, headers={"Accept": "application/json"})
    assert good.status_code == 201
    assert good.json()["ok"] is True and good.json()["id"].startswith("sub_")
    form_post = post_form(client, "quotes", GOOD, headers={"Accept": "application/json"})
    assert form_post.status_code == 201


def test_redirect_after_sending(client: TestClient, owner: Browser) -> None:
    published(owner, {**QUOTE, "success": {"kind": "redirect", "redirect_url": "https://example.com/thanks"}})
    response = post_form(client, "quotes", GOOD, follow_redirects=False)
    assert response.headers["location"] == "https://example.com/thanks"


def test_closed_forms(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    assert owner.post(f"/forms/{form['id']}/close").json()["status"] == "closed"
    page = client.get("/f/quotes")
    assert "taking answers" in page.text and "<form" not in page.text
    assert post_form(client, "quotes", GOOD).status_code == 410
    assert owner.post(f"/forms/{form['id']}/open").json()["status"] == "open"
    assert post_form(client, "quotes", GOOD, follow_redirects=False).status_code == 303
    # Republishing a closed form keeps it closed.
    owner.post(f"/forms/{form['id']}/close")
    assert owner.post(f"/forms/{form['id']}/publish").json()["status"] == "closed"
    assert len(stored(settings)) == 1


def test_old_answers_keep_their_version(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    post_form(client, "quotes", GOOD)
    fields = [f for f in QUOTE["fields"] if f["key"] != "guests"]  # type: ignore[union-attr]
    owner.patch(f"/forms/{form['id']}", json={"definition": {**QUOTE, "fields": fields}})
    owner.post(f"/forms/{form['id']}/publish")
    post_form(client, "quotes", GOOD)
    first, second = stored(settings)
    assert (first["version"], second["version"]) == (1, 2)
    assert "guests" in first["answers"] and "guests" not in second["answers"]


def field(**kw: Any) -> Any:
    return Definition.model_validate({"title": "t", "fields": [{"key": "x", **kw}]}).fields[0]


@pytest.mark.parametrize(
    ("spec", "value", "answer", "problem"),
    [
        ({"type": "short_text", "required": True}, "", None, "This needs an answer."),
        ({"type": "short_text", "max_length": 3}, "abcd", None, "Use 3 characters or fewer."),
        ({"type": "phone"}, "+61 8 9123 4567", "+61 8 9123 4567", ""),
        ({"type": "phone"}, "call me", None, "Enter a phone number."),
        ({"type": "number", "step": 1}, "2.5", None, "Enter a whole number."),
        ({"type": "number", "min": 1}, "0", None, "Enter 1 or more."),
        ({"type": "number"}, "1,250.50", 1250.5, ""),
        ({"type": "number"}, "nan", None, "Enter a number."),
        (
            {"type": "date", "max_date": "2026-01-31"},
            "2026-02-01",
            None,
            "Choose 31 January 2026 or earlier.",
        ),
        ({"type": "date"}, "05/12/2026", None, "Enter a date."),
        ({"type": "single_choice", "options": ["A"]}, "B", None, "Choose from the options shown."),
        ({"type": "yes_no", "required": True}, "yes", "Yes", ""),
        ({"type": "consent", "text": "ok", "required": True}, "", False, "Tick this to continue."),
    ],
)
def test_field_checks(spec: dict[str, Any], value: str, answer: Any, problem: str) -> None:
    assert check_field(field(**spec), {"x": [value]}) == (answer, problem)


def test_unknown_keys_ignored() -> None:
    definition = Definition.model_validate({"title": "t", "fields": [{"key": "a", "type": "short_text"}]})
    assert check(definition, {"a": ["1"], "admin": ["true"]}).answers == {"a": "1"}
