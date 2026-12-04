"""0.2: building forms through the API."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.forms import markdown, render
from studioapps.forms.definition import Definition, starter

from .conftest import Browser


def make(owner: Browser, name: str = "Contact us", **extra: Any) -> dict[str, Any]:
    response = owner.post("/forms", json={"name": name, **extra})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def test_create_list_and_get(owner: Browser) -> None:
    form = make(owner)
    assert form["slug"] == "contact-us"
    assert form["status"] == "draft"
    assert form["url"] == "https://forms.example.com/f/contact-us"
    assert [f["key"] for f in form["definition"]["fields"]] == ["name", "email", "phone", "message"]
    second = make(owner)
    assert second["slug"] == "contact-us-2"
    blank = make(owner, "Feedback", starter="blank")
    assert blank["definition"]["fields"] == []
    listed = owner.get("/forms").json()
    assert [f["id"] for f in listed["data"]] == [blank["id"], second["id"], form["id"]]
    assert owner.get("/forms?q=feed").json()["data"][0]["id"] == blank["id"]
    assert owner.get(f"/forms/{form['id']}").json()["definition"]["title"] == "Contact us"


def test_paging(owner: Browser) -> None:
    for i in range(5):
        make(owner, f"Form {i}")
    first = owner.get("/forms?limit=2").json()
    second = owner.get(f"/forms?limit=2&cursor={first['next_cursor']}").json()
    assert len(first["data"]) == 2 and len(second["data"]) == 2
    assert not {f["id"] for f in first["data"]} & {f["id"] for f in second["data"]}


def test_save_definition_with_revision(owner: Browser) -> None:
    form = make(owner)
    definition = form["definition"]
    definition["title"] = "Get in touch"
    saved = owner.patch(f"/forms/{form['id']}", json={"definition": definition, "revision": form["revision"]})
    assert saved.status_code == 200
    assert saved.json()["revision"] == form["revision"] + 1
    stale = owner.patch(f"/forms/{form['id']}", json={"definition": definition, "revision": form["revision"]})
    assert stale.status_code == 409
    assert stale.json()["revision"] == form["revision"] + 1


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ({"key": "Bad Key", "type": "short_text"}, "lower-case"),
        ({"key": "pick", "type": "single_choice", "options": []}, "at least one option"),
        ({"key": "pick", "type": "single_choice", "options": ["A", "a"]}, "different"),
        ({"key": "n", "type": "number", "min": 5, "max": 1}, "smallest"),
        ({"key": "c", "type": "consent"}, "wording"),
        ({"key": "h", "type": "heading"}, "words"),
        ({"key": "x", "type": "long_text", "contact": "email"}, "can't be the contact"),
        ({"key": "x", "type": "rating"}, "Input should be"),
    ],
)
def test_field_rules(owner: Browser, field: dict[str, Any], message: str) -> None:
    form = make(owner, starter="blank")
    definition = {**form["definition"], "fields": [field]}
    response = owner.patch(f"/forms/{form['id']}", json={"definition": definition})
    assert response.status_code == 422
    assert message in " ".join(e["message"] for e in response.json()["errors"])


def test_duplicate_keys_refused(owner: Browser) -> None:
    form = make(owner)
    definition = form["definition"]
    definition["fields"].append({"key": "email", "type": "short_text"})
    response = owner.patch(f"/forms/{form['id']}", json={"definition": definition})
    assert response.status_code == 422


def test_field_endpoints(owner: Browser) -> None:
    form = make(owner)
    fid = form["id"]
    added = owner.post(
        f"/forms/{fid}/fields",
        json={
            "field": {"type": "single_choice", "label": "Budget", "options": ["Under $1k", "$1k+"]},
            "position": 1,
        },
    )
    assert added.status_code == 201
    keys = [f["key"] for f in added.json()["definition"]["fields"]]
    assert keys == ["name", "budget", "email", "phone", "message"]
    again = owner.post(f"/forms/{fid}/fields", json={"field": {"type": "short_text", "label": "Budget"}})
    assert again.json()["definition"]["fields"][-1]["key"] == "budget_2"
    changed = owner.patch(f"/forms/{fid}/fields/budget", json={"required": True, "display": "dropdown"})
    assert changed.json()["definition"]["fields"][1]["required"] is True
    assert owner.patch(f"/forms/{fid}/fields/budget", json={"key": "money"}).status_code == 422
    order = ["message", "name", "email", "phone", "budget", "budget_2"]
    assert [
        f["key"]
        for f in owner.put(f"/forms/{fid}/fields/order", json={"keys": order}).json()["definition"]["fields"]
    ] == order
    assert owner.put(f"/forms/{fid}/fields/order", json={"keys": ["name"]}).status_code == 422
    removed = owner.delete(f"/forms/{fid}/fields/budget_2")
    assert "budget_2" not in [f["key"] for f in removed.json()["definition"]["fields"]]
    assert owner.delete(f"/forms/{fid}/fields/nope").status_code == 404


def test_rename_slug_duplicate_delete(owner: Browser) -> None:
    a, b = make(owner, "A"), make(owner, "B")
    assert owner.patch(f"/forms/{a['id']}", json={"slug": b["slug"]}).status_code == 409
    assert owner.patch(f"/forms/{a['id']}", json={"slug": "-bad"}).status_code == 422
    renamed = owner.patch(f"/forms/{a['id']}", json={"name": "Quotes", "slug": "quotes"}).json()
    assert (renamed["name"], renamed["slug"]) == ("Quotes", "quotes")
    copy = owner.post(f"/forms/{a['id']}/duplicate").json()
    assert copy["name"] == "Quotes (copy)" and copy["slug"] == "quotes-copy"
    assert owner.delete(f"/forms/{a['id']}").status_code == 204
    assert owner.get(f"/forms/{a['id']}").status_code == 404


def test_api_key_and_idempotency(api: TestClient) -> None:
    headers = {"Idempotency-Key": "abc-123"}
    first = api.post("/api/v1/forms", json={"name": "Quote request"}, headers=headers)
    again = api.post("/api/v1/forms", json={"name": "Quote request"}, headers=headers)
    assert first.status_code == again.status_code == 201
    assert first.json()["id"] == again.json()["id"]
    assert again.headers["Idempotent-Replayed"] == "true"
    different = api.post("/api/v1/forms", json={"name": "Other"}, headers=headers)
    assert different.status_code == 422


def test_preview_renders_unsaved_changes(owner: Browser) -> None:
    form = make(owner)
    definition = {**form["definition"], "title": "Unsaved <title>"}
    html = owner.post(f"/forms/{form['id']}/preview", json={"definition": definition}).json()["html"]
    assert "Unsaved &lt;title&gt;" in html
    assert "<script" not in html
    assert "disabled" in html


def test_render_every_type_and_escaping() -> None:
    definition = Definition.model_validate(
        {
            "title": "All <b>types</b>",
            "intro": "Hello **there** <script>alert(1)</script> [x](javascript:alert(1))",
            "fields": [
                {"key": "t", "type": "short_text", "label": "Name", "required": True, "help": "Full name"},
                {"key": "l", "type": "long_text", "label": "Message", "max_length": 500},
                {"key": "e", "type": "email", "label": "Email"},
                {"key": "p", "type": "phone", "label": "Phone"},
                {"key": "n", "type": "number", "label": "Qty", "min": 1, "max": 10},
                {"key": "d", "type": "date", "label": "When", "min_date": "2026-01-01"},
                {"key": "s", "type": "single_choice", "label": "Size", "options": ["S", "M"]},
                {
                    "key": "sd",
                    "type": "single_choice",
                    "label": "Colour",
                    "options": ["Red"],
                    "display": "dropdown",
                },
                {"key": "m", "type": "multiple_choice", "label": "Extras", "options": ["A", "B"]},
                {"key": "y", "type": "yes_no", "label": "Existing customer?"},
                {
                    "key": "c",
                    "type": "consent",
                    "text": "I agree to the [terms](https://example.com)",
                    "required": True,
                },
                {"key": "h", "type": "hidden", "default": "web"},
                {"key": "hd", "type": "heading", "label": "More"},
                {"key": "pa", "type": "paragraph", "text": "Some *text*"},
                {"key": "dv", "type": "divider"},
            ],
        }
    )
    page = render.Page(
        action="/f/x", values={"t": 'Ann "A"', "m": ["B"], "s": "M"}, errors={"e": "Enter an email"}
    )
    html = render.page_html(definition, page)
    assert "<script>alert" not in html and 'href="javascript' not in html
    assert "All &lt;b&gt;types&lt;/b&gt;" in html
    assert 'value="Ann &quot;A&quot;"' in html
    assert 'value="B" checked' in html and 'value="M" checked' in html
    assert 'aria-invalid="true"' in html and "Enter an email" in html
    assert 'type="number"' in html and 'min="1"' in html and 'max="10"' in html
    assert '<input type="hidden" name="h" value="web">' in html
    assert 'target="_blank"' in html
    assert '<option value="Red">' in html


def test_markdown_text() -> None:
    assert markdown.to_text("**Thanks** [site](https://x.com)") == "Thanks site (https://x.com)"
    assert "<em>" in markdown.to_inline_html("an *idea*")


def test_starter_is_valid() -> None:
    assert starter("X").inputs()[1].contact == "email"
