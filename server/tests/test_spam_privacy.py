"""0.6: spam checks, consent records, retention, and answering privacy requests."""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.forms import spam
from studioapps.forms.app import create_app
from studioapps.forms.config import Settings
from studioapps.forms.db import connect, transaction

from .conftest import Browser, post_form
from .test_email import FakeProvider, jobs, worker
from .test_publish_submit import GOOD, QUOTE, published, stored


def test_honeypot_goes_to_spam_quietly(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    response = post_form(
        client, "quotes", {**GOOD, spam.HONEYPOT: "http://cheap.example"}, follow_redirects=False
    )
    assert response.status_code == 303 and response.headers["location"] == "/f/quotes/thanks"
    [row] = stored(settings)
    assert row["status"] == "spam" and row["spam_reason"] == "filled in the hidden field"
    assert jobs(settings) == []  # no emails for spam
    counts = owner.get(f"/forms/{form['id']}/submissions").json()["counts"]
    assert counts["spam"] == 1 and counts["inbox"] == 0


def test_timing_token(
    client: TestClient, owner: Browser, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    published(owner)
    client.post("/f/quotes", data=GOOD)  # no token at all: not from our page
    client.post("/f/quotes", data={**GOOD, "fs_t": "123.forged"})
    monkeypatch.setattr("studioapps.forms.spam.MIN_SECONDS", 3)
    post_form(client, "quotes", GOOD)  # instantly
    reasons = [r["spam_reason"] for r in stored(settings)]
    assert reasons[0] == reasons[1] == "forged or missing timing token"
    assert re.match(r"sent [0-2]s after", reasons[2])
    # Scripts posting JSON without a page are fine.
    ok = client.post("/f/quotes", json=GOOD, headers={"Accept": "application/json"})
    assert ok.json()["id"]
    assert stored(settings)[-1]["status"] == "new"


def test_token_rules() -> None:
    secret = b"k" * 32
    token = spam.make_token(secret, "quotes", now=1000)
    assert spam.token_problem(secret, "quotes", token, now=1010) == ""
    assert spam.token_problem(secret, "other", token, now=1010) != ""
    assert spam.token_problem(secret, "quotes", token, now=1000 + 2 * 86400) != ""


@pytest.fixture
def visitor(settings: Settings) -> Iterator[TestClient]:
    """A browser with a real IP address, so rate limits apply."""
    with TestClient(
        create_app(settings), base_url="https://forms.example.com", client=("203.0.113.9", 4000)
    ) as c:
        yield c


def test_rate_limit(visitor: TestClient, owner: Browser) -> None:
    published(owner)
    codes = [
        visitor.post("/f/quotes", json=GOOD, headers={"Accept": "application/json"}).status_code
        for _ in range(12)
    ]
    assert codes[:10] == [201] * 10 and codes[10:] == [429, 429]


def solve(challenge: dict[str, Any]) -> str:
    for n in range(challenge["maxnumber"] + 1):
        if hashlib.sha256(f"{challenge['salt']}{n}".encode()).hexdigest() == challenge["challenge"]:
            fields = ("algorithm", "challenge", "salt", "signature")
            return base64.b64encode(
                json.dumps({**{k: challenge[k] for k in fields}, "number": n}).encode()
            ).decode()
    raise AssertionError("unsolved")


def test_proof_of_work(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    owner.patch(f"/forms/{form['id']}/settings", json={"spam": {"challenge": "proof_of_work"}})
    page = client.get("/f/quotes")
    nonce = re.search(r"script-src 'nonce-([^']+)'", page.headers["content-security-policy"])
    assert nonce and f'nonce="{nonce.group(1)}"' in page.text
    assert 'data-pow="/f/quotes/challenge"' in page.text
    missing = post_form(client, "quotes", GOOD)
    assert missing.status_code == 422 and "a person" in missing.text
    answer = solve(client.get("/f/quotes/challenge").json())
    ok = post_form(client, "quotes", {**GOOD, spam.POW: answer}, follow_redirects=False)
    assert ok.status_code == 303
    reused = post_form(client, "quotes", {**GOOD, spam.POW: answer})
    assert reused.status_code == 422
    assert [r["status"] for r in stored(settings)] == ["new"]


def test_captcha(
    client: TestClient, owner: Browser, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    form = published(owner)
    owner.patch(
        "/settings/captcha", json={"provider": "turnstile", "site_key": "0xSITE", "secret": "0xSECRET"}
    )
    assert owner.get("/settings").json()["captcha"] == {
        "provider": "turnstile",
        "site_key": "0xSITE",
        "secret_set": True,
    }
    owner.patch(f"/forms/{form['id']}/settings", json={"spam": {"challenge": "captcha"}})
    page = client.get("/f/quotes")
    assert 'class="fs-captcha cf-turnstile" data-sitekey="0xSITE"' in page.text
    assert "challenges.cloudflare.com" in page.headers["content-security-policy"]
    calls: list[tuple[str, str]] = []

    def fake(kind: str, secret: str, response: str, ip: str | None) -> str:
        calls.append((secret, response))
        return "" if response == "good" else "captcha failed"

    monkeypatch.setattr("studioapps.forms.spam.captcha_problem", fake)
    assert post_form(client, "quotes", {**GOOD, "cf-turnstile-response": "bad"}).status_code == 422
    assert (
        post_form(
            client, "quotes", {**GOOD, "cf-turnstile-response": "good"}, follow_redirects=False
        ).status_code
        == 303
    )
    assert calls == [("0xSECRET", "bad"), ("0xSECRET", "good")]


def test_reserved_keys(owner: Browser) -> None:
    form = owner.post("/forms", json={"name": "x", "starter": "blank"}).json()
    bad = owner.patch(
        f"/forms/{form['id']}",
        json={"definition": {"title": "x", "fields": [{"key": "fs_t", "type": "short_text"}]}},
    )
    assert bad.status_code == 422


def test_consent_is_recorded(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    sid = client.post("/f/quotes", json=GOOD, headers={"Accept": "application/json"}).json()["id"]
    client.post("/f/quotes", json={**GOOD, "news": False}, headers={"Accept": "application/json"})
    detail = owner.get(f"/forms/{form['id']}/submissions/{sid}").json()
    assert [(c["field_key"], c["wording"]) for c in detail["consents"]] == [("news", "Send me news")]
    conn = connect(settings.database_path)
    assert conn.execute("SELECT COUNT(*) FROM consent_records").fetchone()[0] == 1
    conn.close()


def test_housekeeping(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    owner.patch(f"/forms/{form['id']}/settings", json={"privacy": {"retention_days": 30}})
    old, recent = (
        client.post("/f/quotes", json=GOOD, headers={"Accept": "application/json"}).json()["id"]
        for _ in range(2)
    )
    post_form(client, "quotes", {**GOOD, spam.HONEYPOT: "x"})
    long_ago = (datetime.now(UTC) - timedelta(days=45)).isoformat().replace("+00:00", "Z")
    conn = connect(settings.database_path)
    with transaction(conn):
        conn.execute("UPDATE submissions SET created_at = ? WHERE id = ?", (long_ago, old))
        conn.execute("UPDATE submissions SET updated_at = ? WHERE status = 'spam'", (long_ago,))
    conn.close()
    deleted = worker(settings, FakeProvider()).housekeeping()
    assert deleted["answers"] == 1 and deleted["spam"] == 1
    assert [r["id"] for r in stored(settings)] == [recent]


def test_privacy_search_export_erase(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    sid = client.post("/f/quotes", json=GOOD, headers={"Accept": "application/json"}).json()["id"]
    owner.post(f"/forms/{form['id']}/submissions/{sid}/notes", json={"body": "Rang her"})
    # Mentioned in another person's answer: found too.
    other = {**QUOTE, "fields": [{"key": "msg", "type": "long_text", "label": "Message"}]}
    second = owner.post("/forms", json={"name": "Other", "definition": other}).json()
    owner.post(f"/forms/{second['id']}/publish")
    client.post(
        "/f/other", json={"msg": "Please copy in ann@example.com"}, headers={"Accept": "application/json"}
    )
    client.post(
        "/f/quotes", json={**GOOD, "email": "bob@example.com"}, headers={"Accept": "application/json"}
    )

    found = owner.get("/privacy/search?email=Ann@Example.com").json()
    assert found["answers"] == 2 and found["forms"] == {"Quotes": 1, "Other": 1}
    exported = owner.get("/privacy/export?email=ann@example.com")
    assert "attachment" in exported.headers["content-disposition"]
    data = exported.json()
    assert len(data["answers"]) == 2 and data["answers"][0]["notes"][0]["body"] == "Rang her"
    assert data["answers"][0]["consents"][0]["wording"] == "Send me news"
    assert owner.post("/privacy/erase", json={"email": "ann@example.com"}).json() == {"deleted": 2}
    assert [r["email"] for r in stored(settings)] == ["bob@example.com"]
    conn = connect(settings.database_path)
    assert (
        conn.execute("SELECT COUNT(*) FROM consent_records WHERE email = 'ann@example.com'").fetchone()[0]
        == 0
    )
    conn.close()
