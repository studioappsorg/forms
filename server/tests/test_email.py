"""0.5: the job queue, notification emails and auto-replies."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.forms import emails
from studioapps.forms.config import Settings
from studioapps.forms.db import connect
from studioapps.forms.providers import Outcome, ProviderUnavailable, Result
from studioapps.forms.worker import Worker

from .conftest import Browser
from .test_publish_submit import GOOD, published


class FakeProvider:
    def __init__(self, outcomes: list[Result] | None = None) -> None:
        self.sent: list[EmailMessage] = []
        self.outcomes = outcomes or []

    def send(self, message: EmailMessage) -> Result:
        self.sent.append(message)
        return self.outcomes.pop(0) if self.outcomes else Result(Outcome.SENT, message_id="m-1")

    def close(self) -> None:
        pass


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now


def worker(settings: Settings, provider: Any, clock: Clock | None = None) -> Worker:
    return Worker(settings, lambda _conn: provider, clock=clock or Clock())


def body(message: EmailMessage, kind: str = "html") -> str:
    part = message.get_body((kind,))
    assert isinstance(part, EmailMessage)
    return str(part.get_content())


def setup_sender(owner: Browser) -> None:
    assert (
        owner.patch(
            "/settings/sender", json={"from_name": "Hilltop Bakery", "from_email": "hello@hilltop.example"}
        ).status_code
        == 200
    )
    owner.patch("/settings/business", json={"name": "Hilltop Bakery"})


def send(client: TestClient, **changes: Any) -> str:
    response = client.post("/f/quotes", json={**GOOD, **changes}, headers={"Accept": "application/json"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def jobs(settings: Settings) -> list[sqlite3.Row]:
    conn = connect(settings.database_path)
    rows = conn.execute("SELECT * FROM jobs ORDER BY id").fetchall()
    conn.close()
    return rows


def test_new_forms_notify_their_maker(owner: Browser) -> None:
    form = published(owner)
    assert owner.get(f"/forms/{form['id']}/settings").json()["notifications"]["to"] == ["olive@example.com"]


def test_notification_and_autoreply(client: TestClient, owner: Browser, settings: Settings) -> None:
    setup_sender(owner)
    form = published(owner)
    owner.patch(
        f"/forms/{form['id']}/settings",
        json={
            "notifications": {"to": ["olive@example.com", "team@hilltop.example"]},
            "autoreply": {
                "enabled": True,
                "subject": "Thanks {{name}}",
                "body": "Hi **{{name}}**, about {{kind}}.",
            },
        },
    )
    sid = send(client, name="Ann <b>Lee</b>")
    assert len(jobs(settings)) == 3
    fake = FakeProvider()
    assert worker(settings, fake).tick() == 3
    assert {str(m["To"]) for m in fake.sent} == {
        "olive@example.com",
        "team@hilltop.example",
        "ann@example.com",
    }
    note = next(m for m in fake.sent if m["To"] == "olive@example.com")
    assert note["Subject"] == "New answer: Quote request"
    assert note["Reply-To"] == "ann@example.com"
    assert "Hilltop Bakery" in note["From"]
    assert f"/forms/{form['id']}/submissions?open={sid}" in body(note)
    assert "Ann &lt;b&gt;Lee&lt;/b&gt;" in body(note)  # escaped
    assert "Wedding" in body(note, "plain")
    reply = next(m for m in fake.sent if m["To"] == "ann@example.com")
    assert reply["Subject"] == "Thanks Ann <b>Lee</b>"
    assert "<strong>Ann &lt;b&gt;Lee&lt;/b&gt;</strong>" in body(reply)
    assert "about Wedding" in body(reply)
    assert "Your answers" in body(reply)  # included by default
    assert all(j["status"] == "done" for j in jobs(settings))
    detail = owner.get(f"/forms/{form['id']}/submissions/{sid}").json()
    assert sorted(j["template"] for j in detail["jobs"]) == ["autoreply", "notification", "notification"]


def test_no_autoreply_without_an_email(client: TestClient, owner: Browser, settings: Settings) -> None:
    setup_sender(owner)
    form = published(owner)
    owner.patch(
        f"/forms/{form['id']}/settings",
        json={"notifications": {"enabled": False}, "autoreply": {"enabled": True}},
    )
    definition = owner.get(f"/forms/{form['id']}").json()["definition"]
    for f in definition["fields"]:
        if f["key"] == "email":
            f["required"], f["contact"] = False, ""
    owner.patch(f"/forms/{form['id']}", json={"definition": definition})
    owner.post(f"/forms/{form['id']}/publish")
    send(client)
    assert jobs(settings) == []


def test_retries_then_fails_and_can_be_retried(
    client: TestClient, owner: Browser, settings: Settings
) -> None:
    setup_sender(owner)
    form = published(owner)
    sid = send(client)
    clock = Clock()
    fake = FakeProvider([Result(Outcome.RETRY, error="451 try later")] * 10)
    w = worker(settings, fake, clock)
    w.tick()
    [job] = jobs(settings)
    assert job["status"] == "queued" and job["last_error"] == "451 try later"
    assert w.tick() == 0  # not due yet
    for _ in range(6):
        clock.now += timedelta(hours=13)
        w.tick()
    [job] = jobs(settings)
    assert job["status"] == "failed" and job["attempts"] == 7
    retried = owner.post(f"/forms/{form['id']}/submissions/{sid}/jobs/{job['id']}/retry").json()
    assert retried["status"] == "queued"
    fake.outcomes = []
    w.tick()
    assert jobs(settings)[0]["status"] == "done"


def test_permanent_failure_and_missing_provider(
    client: TestClient, owner: Browser, settings: Settings
) -> None:
    setup_sender(owner)
    published(owner)
    send(client)
    worker(settings, FakeProvider([Result(Outcome.FAILED, error="550 no such user")])).tick()
    assert jobs(settings)[0]["status"] == "failed"

    class Broken:
        def send(self, message: EmailMessage) -> Result:
            raise ProviderUnavailable("No email service is connected.")

        def close(self) -> None:
            pass

    send(client)
    worker(settings, Broken()).tick()
    assert jobs(settings)[1]["status"] == "queued"
    assert "No email service" in jobs(settings)[1]["last_error"]


def test_no_sender_waits(client: TestClient, owner: Browser, settings: Settings) -> None:
    published(owner)
    send(client)
    fake = FakeProvider()
    worker(settings, fake).tick()
    assert fake.sent == []
    assert "Add the address emails come from" in jobs(settings)[0]["last_error"]


def test_expired_lease_runs_again(client: TestClient, owner: Browser, settings: Settings) -> None:
    setup_sender(owner)
    published(owner)
    send(client)
    conn = connect(settings.database_path)
    conn.execute("UPDATE jobs SET status = 'running', lease_until = '2000-01-01T00:00:00.000Z'")
    conn.close()
    fake = FakeProvider()
    worker(settings, fake).tick()
    assert len(fake.sent) == 1


def test_sending_status_and_test(owner: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    status = owner.get("/sending").json()
    assert status["ready"] is False and len(status["problems"]) == 2
    setup_sender(owner)
    owner.patch("/settings/provider", json={"active": "postmark"})
    owner.patch("/settings/postmark", json={"server_token": "secret-token"})
    settings = owner.get("/settings").json()
    assert settings["postmark"] == {"message_stream": "outbound", "server_token_set": True}
    assert owner.get("/sending").json()["ready"] is True
    owner.patch("/settings/postmark", json={"message_stream": "outbound"})  # the token is kept
    assert owner.get("/settings").json()["postmark"]["server_token_set"] is True

    fake = FakeProvider()
    monkeypatch.setattr("studioapps.forms.api.sending.configured_provider", lambda _conn: fake)
    assert owner.post("/sending/test", json={"to": "olive@example.com"}).json()["sent"] is True
    assert fake.sent[0]["Subject"] == "Forms test email"


def test_merge_fields() -> None:
    table = emails.Answers([("Name", "Ann"), ("Notes", "a < b")])
    html, text = emails.fill("Hi {{name}}\n\n{{answers}}\n\n{{missing}}!", {"name": "Ann & co"}, table)
    assert "Hi Ann &amp; co" in html and "<table" in html and "a &lt; b" in html
    assert "<p><table" not in html
    assert "Notes:\n  a < b" in text and text.endswith("!")
    assert emails.fill_line("New: {{form}}\nnow", {"form": "Quotes"}) == "New: Quotes now"


def test_settings_validation(owner: Browser) -> None:
    form = published(owner)
    bad = owner.patch(f"/forms/{form['id']}/settings", json={"notifications": {"to": ["not-an-email"]}})
    assert bad.status_code == 422
    unknown = owner.patch(f"/forms/{form['id']}/settings", json={"autoreply": {"colour": "red"}})
    assert unknown.status_code == 422
