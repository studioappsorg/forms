"""0.8: steps, conditional questions, file uploads, limits and templates."""

from __future__ import annotations

import html
import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from studioapps.forms.config import Settings
from studioapps.forms.definition import Definition
from studioapps.forms.validate import check

from .conftest import Browser
from .test_publish_submit import stored


def from_template(owner: Browser, template: str, name: str = "Form") -> dict[str, Any]:
    form = owner.post("/forms", json={"name": name, "starter": template}).json()
    published = owner.post(f"/forms/{form['id']}/publish")
    assert published.status_code == 200, published.text
    return published.json()  # type: ignore[no-any-return]


def token_for(client: TestClient, slug: str) -> str:
    match = re.search(r'name="fs_t" value="([^"]+)"', client.get(f"/f/{slug}").text)
    assert match
    return match.group(1)


def test_templates(owner: Browser) -> None:
    listed = owner.get("/templates").json()["data"]
    assert [t["id"] for t in listed] == ["contact", "enquiry", "quote", "rsvp", "feedback", "blank"]
    quote = from_template(owner, "quote", "Quote")
    assert quote["definition"]["submit_label"] == "Request a quote"


def test_steps_render(client: TestClient, owner: Browser) -> None:
    form = from_template(owner, "quote", "Quote")
    page = client.get(f"/f/{form['slug']}").text
    assert page.count('class="fs-step"') == 3
    assert 'data-title="The job"' in page
    assert 'enctype="multipart/form-data"' in page
    assert 'type="file"' in page and "multiple" in page and 'accept=".jpg' in page
    assert "fs-next" in page and "form.fs-fs" not in page
    assert 'data-if="heard" data-if-value="Other"' in page


def test_conditions_on_the_server() -> None:
    definition = Definition.model_validate(
        {
            "title": "RSVP",
            "fields": [
                {"key": "attending", "type": "yes_no", "required": True},
                {
                    "key": "guests",
                    "type": "number",
                    "required": True,
                    "show_if": {"field": "attending", "value": "Yes"},
                },
                {
                    "key": "why",
                    "type": "short_text",
                    "required": True,
                    "show_if": {"field": "attending", "value": "No"},
                },
            ],
        }
    )
    coming = check(definition, {"attending": ["Yes"], "why": ["busy"]})
    assert coming.errors == {"guests": "This needs an answer."}
    assert coming.answers["why"] is None  # hidden: not kept
    away = check(definition, {"attending": ["No"], "guests": ["4"], "why": ["Away"]})
    assert away.ok and away.answers["guests"] is None and away.answers["why"] == "Away"


def test_conditions_must_point_back(owner: Browser) -> None:
    form = owner.post("/forms", json={"name": "x", "starter": "blank"}).json()
    later = {
        "title": "x",
        "fields": [
            {"key": "a", "type": "short_text", "show_if": {"field": "b", "value": "Yes"}},
            {"key": "b", "type": "yes_no"},
        ],
    }
    assert owner.patch(f"/forms/{form['id']}", json={"definition": later}).status_code == 422
    text = {
        "title": "x",
        "fields": [
            {"key": "b", "type": "short_text"},
            {"key": "a", "type": "short_text", "show_if": {"field": "b", "value": "x"}},
        ],
    }
    assert owner.patch(f"/forms/{form['id']}", json={"definition": text}).status_code == 422


QUOTE_ANSWERS = {
    "name": "Ann Lee",
    "email": "ann@example.com",
    "service": "A new project",
    "details": "A deck out the back",
    "contact_ok": "yes",
}


def test_file_upload_and_download(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = from_template(owner, "quote", "Quote")
    slug = form["slug"]
    files = [
        ("attachments", ("plan.pdf", b"%PDF-1.4 plan", "application/pdf")),
        ("attachments", ("../../etc/photo.JPG", b"\xff\xd8 photo", "image/jpeg")),
    ]
    sent = client.post(
        f"/f/{slug}",
        data={**QUOTE_ANSWERS, "fs_t": token_for(client, slug)},
        files=files,
        follow_redirects=False,
    )
    assert sent.status_code == 303, sent.text
    [row] = stored(settings)
    attached = row["answers"]["attachments"]
    assert [a["name"] for a in attached] == ["plan.pdf", "photo.JPG"]
    assert all(a["id"].startswith("fil_") for a in attached)
    detail = owner.get(f"/forms/{form['id']}/submissions/{row['id']}").json()
    assert len(detail["files"]) == 2
    download = owner.get(f"/forms/{form['id']}/submissions/{row['id']}/files/{attached[0]['id']}")
    assert download.content == b"%PDF-1.4 plan"
    assert download.headers["content-disposition"].startswith("attachment")
    assert download.headers["content-type"] == "application/octet-stream"
    folder = settings.uploads_dir / form["id"] / row["id"]
    assert len(list(folder.iterdir())) == 2 and all(".." not in p.name for p in folder.iterdir())
    # Deleting the answer removes its files.
    owner.delete(f"/forms/{form['id']}/submissions/{row['id']}")
    assert not folder.exists()


def test_file_rules(client: TestClient, owner: Browser) -> None:
    form = from_template(owner, "quote", "Quote")
    slug = form["slug"]

    def send(*files: tuple[str, bytes]) -> Any:
        response = client.post(
            f"/f/{slug}",
            data={**QUOTE_ANSWERS, "fs_t": token_for(client, slug)},
            files=[("attachments", (name, data, "application/octet-stream")) for name, data in files],
        )
        response.page = html.unescape(response.text)
        return response

    assert "isn't a kind of file" in send(("run.exe", b"MZ")).page
    assert "Attach up to 3 files" in send(*[(f"{i}.png", b"x") for i in range(4)]).page
    assert "is empty" in send(("blank.pdf", b"")).page
    big = send(("big.pdf", b"x" * (10 * 1024 * 1024 + 1)))
    assert big.status_code == 422 and "bigger than 10 MB" in big.page


def test_storage_limit(client: TestClient, owner: Browser) -> None:
    form = from_template(owner, "quote", "Quote")
    assert owner.patch("/settings/storage", json={"uploads_limit_mb": 10}).status_code == 200
    slug = form["slug"]
    ok = client.post(
        f"/f/{slug}",
        data={**QUOTE_ANSWERS, "fs_t": token_for(client, slug)},
        files=[("attachments", ("a.pdf", b"x" * (9 * 1024 * 1024), "application/pdf"))],
        follow_redirects=False,
    )
    assert ok.status_code == 303
    full = client.post(
        f"/f/{slug}",
        data={**QUOTE_ANSWERS, "fs_t": token_for(client, slug)},
        files=[("attachments", ("b.pdf", b"x" * (2 * 1024 * 1024), "application/pdf"))],
    )
    assert full.status_code == 422 and "can't take files" in html.unescape(full.text)


def test_spam_files_are_not_kept(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = from_template(owner, "quote", "Quote")
    slug = form["slug"]
    client.post(
        f"/f/{slug}",
        data={**QUOTE_ANSWERS, "fs_t": token_for(client, slug), "fs_hp_website": "spam"},
        files=[("attachments", ("a.pdf", b"%PDF", "application/pdf"))],
    )
    assert stored(settings)[0]["status"] == "spam"
    assert not (settings.uploads_dir / form["id"]).exists()


def test_close_date_and_limit(client: TestClient, owner: Browser) -> None:
    form = from_template(owner, "contact", "Contact")
    slug, fid = form["slug"], form["id"]
    answer = {"name": "A", "email": "a@example.com", "message": "Hi"}
    owner.patch(
        f"/forms/{fid}/settings", json={"limits": {"max_submissions": 1, "closed_message": "All booked out!"}}
    )
    assert client.post(f"/f/{slug}", json=answer, headers={"Accept": "application/json"}).status_code == 201
    assert "All booked out!" in client.get(f"/f/{slug}").text
    full = client.post(f"/f/{slug}", json=answer, headers={"Accept": "application/json"})
    assert full.status_code == 410 and full.json()["message"] == "All booked out!"
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    owner.patch(f"/forms/{fid}/settings", json={"limits": {"max_submissions": None, "close_at": past}})
    assert client.post(f"/f/{slug}", json=answer, headers={"Accept": "application/json"}).status_code == 410
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    owner.patch(f"/forms/{fid}/settings", json={"limits": {"close_at": future}})
    assert client.post(f"/f/{slug}", json=answer, headers={"Accept": "application/json"}).status_code == 201
    assert json.loads(json.dumps(owner.get(f"/forms/{fid}/settings").json()))["limits"]["close_at"]
