"""0.9: passing answers on to Campaign, Ledger and webhooks; stats."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.forms import esp
from studioapps.forms.config import Settings
from studioapps.forms.worker import Worker

from .conftest import Browser
from .test_email import Clock, FakeProvider, jobs
from .test_publish_submit import GOOD, published


class FakeHttp:
    """Answers requests from a table of (method, url start) -> (status, body), and records them."""

    def __init__(self, replies: dict[tuple[str, str], tuple[int, Any]]) -> None:
        self.replies = replies
        self.calls: list[dict[str, Any]] = []

    def __call__(self, method: str, url: str, **kw: Any) -> esp.Response:
        self.calls.append({"method": method, "url": url, **kw})
        for (m, start), (status, body) in self.replies.items():
            if m == method and url.startswith(start):
                if isinstance(body, Exception):
                    raise body
                return esp.Response(status, body)
        return esp.Response(404, {"title": "Not found"})


def run(settings: Settings, http: FakeHttp) -> Worker:
    w = Worker(settings, lambda _c: FakeProvider(), clock=Clock(), http=http)
    w.tick()
    return w


def by_kind(settings: Settings, kind: str) -> Any:
    return next(j for j in jobs(settings) if j["kind"] == kind)


def connect_apps(owner: Browser) -> None:
    owner.patch("/settings/campaign", json={"url": "https://mail.example.com/", "api_key": "ms_key"})
    owner.patch("/settings/ledger", json={"url": "https://books.example.com", "api_key": "ls_key"})


def send(client: TestClient, **changes: Any) -> str:
    response = client.post("/f/quotes", json={**GOOD, **changes}, headers={"Accept": "application/json"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def route(owner: Browser, form: dict[str, Any], **routing: Any) -> None:
    response = owner.patch(
        f"/forms/{form['id']}/settings", json={"notifications": {"enabled": False}, "routing": routing}
    )
    assert response.status_code == 200, response.text


MAIL = {"enabled": True, "list_id": "lst_1", "list_name": "Customers", "consent_field": "news"}


def test_campaign_new_contact(client: TestClient, owner: Browser, settings: Settings) -> None:
    connect_apps(owner)
    form = published(owner)
    route(owner, form, campaign=MAIL)
    assert owner.get("/settings").json()["campaign"] == {
        "url": "https://mail.example.com",
        "api_key_set": True,
    }
    send(client)
    send(client, news=False)  # no tick: not added
    assert [j["kind"] for j in jobs(settings)] == ["campaign"]
    http = FakeHttp(
        {
            ("GET", "https://mail.example.com/api/v1/contacts"): (200, {"data": []}),
            ("POST", "https://mail.example.com/api/v1/contacts"): (201, {"id": "ctc_1"}),
        }
    )
    run(settings, http)
    lookup, create = http.calls
    assert lookup["url"] == "https://mail.example.com/api/v1/contacts?email=ann%40example.com&limit=1"
    assert lookup["headers"]["Authorization"] == "Bearer ms_key"
    body = create["json_body"]
    assert (body["email"], body["first_name"], body["last_name"], body["lists"]) == (
        "ann@example.com",
        "Ann",
        "Lee",
        ["lst_1"],
    )
    assert body["consent"]["source"] == "Forms: Quote request, ticked “Send me news”"
    assert create["headers"]["Idempotency-Key"].startswith("job_")
    assert by_kind(settings, "campaign")["status"] == "done"


def test_campaign_existing_contact_and_problems(
    client: TestClient, owner: Browser, settings: Settings
) -> None:
    connect_apps(owner)
    form = published(owner)
    route(owner, form, campaign=MAIL)
    send(client)
    http = FakeHttp(
        {
            ("GET", "https://mail.example.com/api/v1/contacts"): (200, {"data": [{"id": "ctc_9"}]}),
            ("POST", "https://mail.example.com/api/v1/lists/lst_1/members"): (
                401,
                {"title": "Invalid API key"},
            ),
        }
    )
    run(settings, http)
    assert http.calls[1]["json_body"]["contact_ids"] == ["ctc_9"]
    job = by_kind(settings, "campaign")
    assert job["status"] == "queued" and "didn't accept the API key" in job["last_error"]


def test_ledger_task(client: TestClient, owner: Browser, settings: Settings) -> None:
    connect_apps(owner)
    form = published(owner)
    route(owner, form, ledger={"enabled": True, "title": "Quote for {{name}}: {{kind}}"})
    sid = send(client)
    http = FakeHttp({("POST", "https://books.example.com/api/v1/tasks"): (201, {"id": "tsk_1"})})
    run(settings, http)
    [call] = http.calls
    task = call["json_body"]
    assert task["title"] == "Quote for Ann Lee: Wedding"
    assert task["contact"] == {"name": "Ann Lee", "email": "ann@example.com", "phone": "", "company": ""}
    assert "**Guests:** 80" in task["notes"]
    assert task["link"] == f"https://forms.example.com/forms/{form['id']}/submissions?open={sid}"
    assert task["source"] == {"app": "Forms", "form_id": form["id"], "submission_id": sid}
    assert by_kind(settings, "ledger")["result"] == "task tsk_1"


def test_ledger_without_tasks_waits(client: TestClient, owner: Browser, settings: Settings) -> None:
    connect_apps(owner)
    form = published(owner)
    route(owner, form, ledger={"enabled": True})
    send(client)
    run(settings, FakeHttp({}))
    job = by_kind(settings, "ledger")
    assert job["status"] == "queued" and "can't take tasks yet" in job["last_error"]


def test_webhooks(client: TestClient, owner: Browser, settings: Settings) -> None:
    form = published(owner)
    owner.patch(f"/forms/{form['id']}/settings", json={"notifications": {"enabled": False}})
    added = owner.post(f"/forms/{form['id']}/webhooks", json={"url": "https://hooks.example.com/in"}).json()
    secret = added["webhooks"][0]["secret"]
    assert secret.startswith("whsec_")
    owner.post(f"/forms/{form['id']}/webhooks", json={"url": "https://broken.example.com/in"})
    sid = send(client)
    http = FakeHttp(
        {
            ("POST", "https://hooks.example.com/in"): (200, "ok"),
            ("POST", "https://broken.example.com/in"): (503, "down"),
        }
    )
    run(settings, http)
    good = next(c for c in http.calls if c["url"].startswith("https://hooks"))
    raw = good["raw_json"]
    body = json.loads(raw)
    assert body["event"] == "submission.created" and body["submission"]["id"] == sid
    assert body["submission"]["answers"]["email"] == "ann@example.com"
    # The contract 2 event, the same one StudioHub gets (design §6.8).
    assert body["type"] == "response.received" and body["id"] == f"response-{sid}"
    assert body["account"] is None and body["data"]["response_id"] == sid
    assert (
        body["data"]["email"] == "ann@example.com" and good["headers"]["X-Forms-Event"] == "response.received"
    )
    stamp, _, digest = good["headers"]["X-Forms-Signature"].partition(",v1=")
    expected = hmac.new(secret.encode(), f"{stamp[2:]}.".encode() + raw, hashlib.sha256).hexdigest()
    assert digest == expected
    statuses = {json.loads(j["payload"])["url"]: j["status"] for j in jobs(settings)}
    assert statuses == {"https://hooks.example.com/in": "done", "https://broken.example.com/in": "queued"}
    assert (
        owner.delete(f"/forms/{form['id']}/webhooks/1").json()["webhooks"][0]["url"]
        == "https://hooks.example.com/in"
    )
    assert owner.delete(f"/forms/{form['id']}/webhooks/5").status_code == 404


def test_webhook_test_button(owner: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    form = published(owner)
    owner.post(f"/forms/{form['id']}/webhooks", json={"url": "https://hooks.example.com/in"})
    http = FakeHttp({("POST", "https://hooks.example.com/in"): (204, "")})
    monkeypatch.setattr("studioapps.forms.api.integrations.esp.request", http)
    result = owner.post(f"/forms/{form['id']}/webhooks/0/test").json()
    assert result["ok"] is True and json.loads(http.calls[0]["raw_json"])["event"] == "test"


def test_connection_check_and_lists(owner: Browser, monkeypatch: pytest.MonkeyPatch) -> None:
    connect_apps(owner)
    http = FakeHttp(
        {
            ("GET", "https://mail.example.com/api/v1/me"): (
                200,
                {"name": "Forms", "scopes": ["read", "write"]},
            ),
            ("GET", "https://mail.example.com/api/v1/lists"): (
                200,
                {"data": [{"id": "lst_1", "name": "Customers", "double_opt_in": True}]},
            ),
            ("GET", "https://books.example.com/api/v1/me"): (200, {"name": "Forms", "scopes": ["read"]}),
        }
    )
    monkeypatch.setattr("studioapps.forms.api.integrations.esp.request", http)
    assert owner.post("/integrations/campaign/check").json()["ok"] is True
    ledger = owner.post("/integrations/ledger/check").json()
    assert ledger["ok"] is False and "can't make changes" in ledger["message"]
    assert owner.get("/integrations/campaign/lists").json()["data"][0]["name"] == "Customers"
    assert owner.get("/integrations").json()["campaign"]["last_check"]["ok"] is True


def test_studio_app_url_rules(owner: Browser) -> None:
    assert owner.patch("/settings/campaign", json={"url": "mail.example.com"}).status_code == 422


def test_stats(client: TestClient, owner: Browser) -> None:
    form = published(owner)
    for _ in range(4):
        client.get("/f/quotes")
    send(client)
    stats = owner.get(f"/forms/{form['id']}/stats?days=7").json()
    assert len(stats["days"]) == 7
    assert (stats["views"], stats["answers"], stats["completion"]) == (4, 1, 0.25)
    assert stats["days"][-1] == {"day": stats["days"][-1]["day"], "views": 4, "answers": 1}
