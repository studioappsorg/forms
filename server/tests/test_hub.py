"""Behind StudioHub: sign-in and the account come from the gateway, and only from it; each account
has its own folder (database, files) and each request sees only its own account; visitors answer
hosted forms with nobody signed in; logging in and managing people are the hub's; the worker runs
for every account; and the hub's own calls are signed."""

from __future__ import annotations

import base64
import json
import re
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from studioapps.forms import esp, hub
from studioapps.forms.app import create_app
from studioapps.forms.config import Settings, account
from studioapps.forms.db import connect, migrate, transaction

from .conftest import OWNER
from .test_publish_submit import QUOTE

KEY = Ed25519PrivateKey.generate()
KID = "kid_test"
CSRF = "hub-csrf-token"
IDS = {"acme": "acc_01JACMEBAKERY0000000000000", "zenith": "acc_01JZENITHSHOP000000000000"}
HUB_USERS: dict[str, Any] = {"users": []}
BASE = "/forms/api/v1"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def token(aud: str = "forms", exp_in: int = 120, key: Ed25519PrivateKey = KEY) -> str:
    """A token the way StudioHub signs its calls (studiohub/jws.py)."""
    issued = int(time.time())
    parts = [
        _b64(json.dumps(p, separators=(",", ":")).encode())
        for p in (
            {"alg": "EdDSA", "typ": "JWT", "kid": KID},
            {"aud": aud, "iat": issued, "exp": issued + exp_in},
        )
    ]
    signing_input = ".".join(parts)
    return f"{signing_input}.{_b64(key.sign(signing_input.encode()))}"


def signed() -> dict[str, str]:
    return {"Authorization": f"Bearer {token()}"}


def visitor(name: str = "acme") -> dict[str, str]:
    """What the gateway sends for a public page: the account, and nobody signed in."""
    return {"X-Studio-Account": name, "X-Studio-Account-Id": IDS[name]}


def person(
    name: str = "acme", user: str = "usr_ada", role: str = "owner", email: str = "Ada@Example.com"
) -> dict[str, str]:
    """The headers the gateway adds for a signed-in person, and the security token the page
    sends back on changes (which the gateway has already checked)."""
    return {
        **visitor(name),
        "X-Studio-User": user,
        "X-Studio-Email": email,
        "X-Studio-Name": "Ada%20Lovelace" if user == "usr_ada" else "Ben%20Baker",
        "X-Studio-Role": role,
        "X-Studio-Csrf": CSRF,
        "X-CSRF-Token": CSRF,
    }


@pytest.fixture(autouse=True)
def _fresh() -> Iterator[None]:
    yield
    hub._ready.clear()
    HUB_USERS["users"] = []
    esp.DESTINATION_CHECK = None


@pytest.fixture
def behind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    jwks = {
        "keys": [
            {
                "kty": "OKP",
                "crv": "Ed25519",
                "kid": KID,
                "x": _b64(KEY.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)),
            }
        ]
    }

    def fake_hub(url: str, credential: str = "") -> dict[str, Any]:
        if url == "http://hub:8090/.well-known/jwks.json":
            return jwks
        assert credential == "shc_secret"
        assert url == "http://hub:8090/_hub/api/apps/forms/accounts/acme/users"
        return HUB_USERS

    monkeypatch.setattr(hub, "_get_json", fake_hub)
    monkeypatch.setattr(hub, "report_started", lambda settings: None)
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text(
        "<!doctype html><html><head><title>Forms</title></head><body></body></html>"
    )
    return Settings(
        data_dir=tmp_path / "data",
        base_url="https://{account}.getstudioapps.test/forms",
        web_dir=web,
        hub=True,
        base_path="/forms",
        hub_url="http://hub:8090",
        app_credential="shc_secret",
        gateway_ips=("testclient",),
    )


@pytest.fixture
def app(behind: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(behind), base_url="http://forms-app:8080") as client:
        yield client


def make_form(app: TestClient, headers: dict[str, str] | None = None) -> dict[str, Any]:
    made = app.post(
        f"{BASE}/forms", json={"name": "Quotes", "definition": QUOTE}, headers=headers or person()
    )
    assert made.status_code == 201, made.text
    published = app.post(f"{BASE}/forms/{made.json()['id']}/publish", headers=headers or person())
    assert published.status_code == 200, published.text
    return published.json()  # type: ignore[no-any-return]


def answer(app: TestClient, slug: str, name: str = "acme", **kw: Any) -> Any:
    """Load the hosted form and send it, as a visitor's browser would, through the gateway."""
    page = app.get(f"/forms/f/{slug}", headers=visitor(name))
    assert page.status_code == 200, page.text
    found = re.search(r'name="fs_t" value="([^"]+)"', page.text)
    data = {
        "name": "Cara",
        "email": "cara@example.com",
        "kind": "Wedding",
        "fs_t": found.group(1) if found else "",
    }
    return app.post(f"/forms/f/{slug}", data=data, headers=visitor(name), follow_redirects=False, **kw)


def test_settings_from_the_hub(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name, value in {
        "STUDIO_HUB": "on",
        "STUDIO_BASE_PATH": "/forms",
        "STUDIO_GATEWAY_IPS": "172.31.250.2, 10.0.0.9",
        "STUDIO_HUB_URL": "http://studiohub-app:8090/",
        "STUDIO_APP_CREDENTIAL": "shc_x",
        "FORMS_BASE_URL": "https://studio.acme.test/forms",
        "FORMS_DATA_DIR": str(tmp_path),
    }.items():
        monkeypatch.setenv(name, value)
    settings = Settings.from_env()
    assert settings.hub and settings.base_path == "/forms"
    assert settings.gateway_ips == ("172.31.250.2", "10.0.0.9")
    assert settings.hub_url == "http://studiohub-app:8090" and settings.app_credential == "shc_x"
    with account("acme"):
        assert settings.database_path == tmp_path / "acme" / "forms" / "forms.db"
        assert settings.uploads_dir == tmp_path / "acme" / "forms" / "uploads"
        assert settings.public_url == "https://studio.acme.test/forms"


def test_manifest_and_health(app: TestClient) -> None:
    found = app.get("/_studio/manifest").json()
    assert found["slug"] == "forms" and found["default_role"] == "member"
    assert [r["id"] for r in found["roles"]] == ["owner", "member"]
    assert found["public_paths"] == ["/f/", "/embed/"]
    assert not any(
        p.startswith(tuple(found["public_paths"])) for p in ("/forms", "/settings", "/api/v1/forms")
    )
    assert app.get("/_studio/health").json()["status"] == "ok"
    assert app.get("/api/v1/health").status_code == 200  # Docker's check, from inside


def test_only_the_gateway_may_say_who_someone_is(behind: Settings) -> None:
    with TestClient(create_app(behind), client=("203.0.113.9", 4000)) as outsider:
        refused = outsider.get(f"{BASE}/auth/status", headers=person())
        assert refused.status_code == 403 and refused.json()["type"].endswith("not-through-gateway")
        assert outsider.get("/_studio/manifest").status_code == 200  # the hub's own calls


def test_the_hubs_calls_are_signed(app: TestClient) -> None:
    body = {"account_id": IDS["acme"]}
    assert app.post("/_studio/accounts/acme/provision", json=body).status_code == 401
    forged = {"Authorization": f"Bearer {token(key=Ed25519PrivateKey.generate())}"}
    assert app.post("/_studio/accounts/acme/provision", json=body, headers=forged).status_code == 401
    other = {"Authorization": f"Bearer {token(aud='ledger')}"}
    assert app.post("/_studio/accounts/acme/provision", json=body, headers=other).status_code == 401
    expired = {"Authorization": f"Bearer {token(exp_in=-60)}"}
    assert app.post("/_studio/accounts/acme/provision", json=body, headers=expired).status_code == 401
    made = app.post("/_studio/accounts/acme/provision", json=body, headers=signed())
    assert made.status_code == 200 and made.json()["provisioned"]


def test_provisioning_makes_the_accounts_folder_and_names_it(app: TestClient, behind: Settings) -> None:
    app.post("/_studio/accounts/acme/provision", json={"account_id": IDS["acme"]}, headers=signed())
    path = behind.data_dir / "acme" / "forms" / "forms.db"
    assert path.exists()
    business = lambda: app.get(f"{BASE}/settings", headers=person()).json()["business"]["name"]  # noqa: E731
    assert business() == "acme"
    body = {"account_id": IDS["acme"], "name": "Acme Bakery"}
    app.post("/_studio/accounts/acme/provision", json=body, headers=signed())
    assert business() == "Acme Bakery"
    app.patch(f"{BASE}/settings/business", json={"name": "Acme's", "time_zone": "UTC"}, headers=person())
    app.post("/_studio/accounts/acme/provision", json=body, headers=signed())
    assert business() == "Acme's"  # an owner's own name stays


def test_signed_in_through_the_gateway(app: TestClient) -> None:
    status = app.get(f"{BASE}/auth/status", headers=person()).json()
    assert status["hub"] and not status["setup_required"]
    me = status["user"]
    assert me["csrf_token"] == CSRF  # the hub's, so its check and ours agree
    assert me["user"]["email"] == "ada@example.com" and me["user"]["name"] == "Ada Lovelace"
    assert me["user"]["role"] == "owner" and me["user"]["signs_in_with"] == "studiohub"
    assert "set-cookie" not in {k.lower() for k in app.get(f"{BASE}/auth/status", headers=person()).headers}
    form = make_form(app)
    assert form["url"] == "https://acme.getstudioapps.test/forms/f/quotes"
    no_token = {k: v for k, v in person().items() if k != "X-CSRF-Token"}
    assert app.post(f"{BASE}/forms", json={"name": "X"}, headers=no_token).status_code == 403
    # The hub's role decides, every time: a member can't manage API keys.
    assert app.get(f"{BASE}/keys", headers=person(role="member")).status_code == 403
    assert app.get(f"{BASE}/keys", headers=person()).status_code == 200


def test_visitors_answer_with_nobody_signed_in(app: TestClient, behind: Settings) -> None:
    form = make_form(app)
    sent = answer(app, form["slug"])
    assert sent.status_code == 303, sent.text
    embed = app.get(f"/forms/embed/{form['slug']}.js", headers=visitor())
    assert embed.status_code == 200 and "https://acme.getstudioapps.test/forms" in embed.text
    listed = app.get(f"{BASE}/forms/{form['id']}/submissions", headers=person()).json()["data"]
    assert [s["answers"]["name"] for s in listed] == ["Cara"]
    assert app.get(f"{BASE}/forms", headers=visitor()).status_code == 401  # the team's API isn't public


def test_hosted_forms_can_be_framed_but_the_app_only_by_the_hub(app: TestClient) -> None:
    form = make_form(app)
    page = app.get(f"/forms/f/{form['slug']}?embed=1", headers=visitor())
    assert "frame-ancestors" not in page.headers.get("content-security-policy", "")
    team = app.get("/forms/forms", headers=person())
    assert team.headers["x-frame-options"] == "SAMEORIGIN"
    assert team.headers["content-security-policy"] == "frame-ancestors 'self'"


def test_accounts_are_separate(app: TestClient, behind: Settings) -> None:
    form = make_form(app)
    answer(app, form["slug"])
    zenith = person(name="zenith", user="usr_ben", email="ben@example.com")
    assert app.get(f"{BASE}/forms", headers=zenith).json()["data"] == []
    assert app.get(f"/forms/f/{form['slug']}", headers=visitor("zenith")).status_code == 404
    assert (behind.data_dir / "zenith" / "forms" / "forms.db").exists()
    with account("acme"):
        uploads = behind.uploads_dir
    assert uploads == behind.data_dir / "acme" / "forms" / "uploads"


def test_no_account_no_entry(app: TestClient) -> None:
    for headers in (
        {},
        {"X-Studio-Account": "acme"},
        {"X-Studio-Account": "../x", "X-Studio-Account-Id": IDS["acme"]},
    ):
        found = app.get(f"{BASE}/auth/status", headers=headers)
        assert found.status_code == 404 and found.json()["type"].endswith("no-account")


def test_the_hub_manages_logins_and_people(app: TestClient) -> None:
    for method, path in (
        ("POST", "/auth/setup"),
        ("POST", "/auth/login"),
        ("POST", "/auth/logout"),
        ("POST", "/auth/password"),
        ("POST", "/users"),
        ("PATCH", "/users/usr_x"),
        ("DELETE", "/users/usr_x"),
    ):
        found = app.request(method, f"{BASE}{path}", headers=person(), json={})
        assert found.status_code == 409, (method, path)
        assert found.json()["type"].endswith("managed-by-studiohub")
    assert app.get(f"{BASE}/users", headers=person()).status_code == 200  # to look at


def test_the_hub_adds_changes_and_removes_people(app: TestClient) -> None:
    app.post("/_studio/accounts/acme/provision", json={"account_id": IDS["acme"]}, headers=signed())
    doc = {
        "id": "usr_ben",
        "userName": "ben@example.com",
        "name": {"formatted": "Ben Baker"},
        "role": "member",
    }
    assert app.put("/_studio/accounts/acme/users/usr_ben", json=doc, headers=signed()).status_code == 200

    def team() -> dict[str, Any]:
        found = app.get(f"{BASE}/users", headers=person()).json()
        rows = found["data"] if isinstance(found, dict) else found
        return {u["email"]: u for u in rows}

    assert team()["ben@example.com"]["role"] == "member" and team()["ben@example.com"]["active"]
    app.put("/_studio/accounts/acme/users/usr_ben", json={**doc, "role": "owner"}, headers=signed())
    assert team()["ben@example.com"]["role"] == "owner"
    assert app.delete("/_studio/accounts/acme/users/usr_ben", headers=signed()).status_code == 204
    assert not team()["ben@example.com"]["active"]
    app.put("/_studio/accounts/acme/users/usr_ben", json=doc, headers=signed())
    assert team()["ben@example.com"]["active"]
    revoke = app.post("/_studio/accounts/acme/sessions/revoke", json={"user_id": "usr_ben"}, headers=signed())
    assert revoke.status_code == 204


def test_sync_follows_the_hubs_list(app: TestClient, behind: Settings) -> None:
    app.get(f"{BASE}/auth/status", headers=person())  # Ada arrives
    HUB_USERS["users"] = [
        {"id": "usr_ben", "userName": "ben@example.com", "name": {"formatted": "Ben Baker"}, "role": "member"}
    ]
    assert app.post("/_studio/accounts/acme/sync", headers=signed()).json() == {"users": 1}
    with account("acme"):
        conn = connect(behind.database_path)
    try:
        rows = {r["email"]: r["active"] for r in conn.execute("SELECT email, active FROM users")}
    finally:
        conn.close()
    assert rows == {"ada@example.com": 0, "ben@example.com": 1}


def test_existing_logins_move_to_the_hub(app: TestClient, behind: Settings) -> None:
    """An install used on its own first: its password logins are listed (never their hashes)
    for the hub to import, then each one's password goes once they have a hub password."""
    from studioapps.forms import accounts

    app.post("/_studio/accounts/acme/provision", json={"account_id": IDS["acme"]}, headers=signed())
    with account("acme"):
        conn = connect(behind.database_path)
    try:
        with transaction(conn):
            olive = accounts.create_user(
                conn, email=OWNER["email"], name="Olive", password=OWNER["password"], role="owner"
            )
    finally:
        conn.close()
    listed = app.get("/_studio/accounts/acme/local-users", headers=signed()).json()["data"]
    assert listed == [{"id": olive, "email": OWNER["email"], "name": "Olive", "role": "owner"}]
    assert app.delete(f"/_studio/accounts/acme/local-users/{olive}", headers=signed()).status_code == 204
    assert app.get("/_studio/accounts/acme/local-users", headers=signed()).json()["data"] == []
    assert app.delete(f"/_studio/accounts/acme/local-users/{olive}", headers=signed()).status_code == 404
    status = app.get(f"{BASE}/auth/status", headers=person(user="usr_olive", email=OWNER["email"])).json()
    assert status["user"]["user"]["id"] == olive  # the same person, now from the hub


def test_api_keys_work_through_the_gateway(app: TestClient) -> None:
    """How Pages lists an account's forms: an API key sent through the gateway."""
    made = app.post(f"{BASE}/keys", json={"name": "Pages", "scopes": ["read"]}, headers=person())
    assert made.status_code == 201, made.text
    key = made.json().get("key") or made.json().get("token")
    found = app.get(f"{BASE}/forms?status=open", headers={**visitor(), "Authorization": f"Bearer {key}"})
    assert found.status_code == 200, found.text


def test_stats(app: TestClient) -> None:
    form = make_form(app)
    answer(app, form["slug"])
    found = app.get("/_studio/accounts/acme/stats", headers=signed()).json()
    assert found == {"stats": {"forms": 1, "answers_week": 1, "unread": 1}}


def test_home_attention_and_activity(app: TestClient, behind: Settings) -> None:
    """Contract 2 (StudioHub's Home): unread answers form by form, and each new answer told to
    the hub, from Forms' own job queue, as the event its webhooks send."""
    from studioapps.forms import esp, integrations

    manifest = app.get("/_studio/manifest").json()
    assert manifest["contract"] == 2 and manifest["attention"] is True
    assert manifest["events"][0]["type"] == "response.received" and manifest["events"][0]["feed"] is True
    form = make_form(app)
    answer(app, form["slug"])
    answer(app, form["slug"])
    items = app.get("/_studio/accounts/acme/attention?user=usr_ada", headers=signed()).json()["items"]
    assert items == [
        {
            "key": f"unread-{form['id']}",
            "text": f"2 unread answers to {form['name']}",
            "count": 2,
            "level": "normal",
            "link": f"/forms/forms/{form['id']}/submissions",
        }
    ]
    assert app.get("/_studio/accounts/acme/attention").status_code == 401

    sent: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def hub(method: str, url: str, **kw: Any) -> esp.Response:
        assert kw["check"] is False  # the hub's own address is on the Studio network
        sent.append((url, json.loads(kw["raw_json"]), kw["headers"]))
        return esp.Response(204, None)

    with account("acme"):
        conn = connect(behind.database_path)
        try:
            queued = conn.execute("SELECT * FROM jobs WHERE kind = 'hub' ORDER BY created_at").fetchall()
            assert len(queued) == 2
            payload = {**json.loads(queued[0]["payload"]), "_submission": queued[0]["submission_id"]}
            outcome = integrations.to_hub(conn, payload, behind, hub)
        finally:
            conn.close()
    assert outcome.kind == "done"
    url, body, headers = sent[0]
    assert (
        url == "http://hub:8090/_hub/api/apps/forms/events"
        and headers["Authorization"] == "Bearer shc_secret"
    )
    assert body["type"] == "response.received" and body["account"] == "acme"
    assert body["id"] == f"response-{queued[0]['submission_id']}"
    assert (
        body["data"]["response_id"] == queued[0]["submission_id"]
        and body["data"]["email"] == "cara@example.com"
    )
    assert body["link"] == f"/forms/forms/{form['id']}/submissions?open={queued[0]['submission_id']}"
    assert body["data"]["form"]["id"] == form["id"] and body["data"]["from"]


def test_a_settled_session_writes_nothing(app: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    app.get(f"{BASE}/auth/status", headers=person())
    writes: list[str] = []
    real = hub.transaction

    def counting(conn: Any) -> Any:
        writes.append("x")
        return real(conn)

    monkeypatch.setattr(hub, "transaction", counting)
    assert app.get(f"{BASE}/auth/status", headers=person()).json()["user"]["user"]["name"] == "Ada Lovelace"
    assert writes == []
    app.get(f"{BASE}/auth/status", headers=person(role="member"))
    assert writes == ["x"]


def test_pages_know_theyre_behind_the_hub(app: TestClient) -> None:
    # The app's own pages start with its base path (/forms/forms/…): routed as themselves.
    for path in ("/forms/forms", "/forms/forms/frm_1/submissions", "/forms/settings"):
        assert app.get(path, headers=person(), follow_redirects=False).status_code == 200, path
    assert app.get("/forms", headers=person(), follow_redirects=False).headers["location"] == "/forms/"
    team = app.get("/forms/forms", headers=person()).text
    assert '<base href="/forms/">' in team and "window.__HUB__=true" in team
    assert '<script src="/_hub/bar.js" defer>' in team


def test_the_studio_network_is_never_called(behind: Settings) -> None:
    self_hosted = Settings(
        **{**{f: getattr(behind, f) for f in behind.__slots__}, "base_url": "https://studio.acme.test"}
    )
    for settings in (behind, self_hosted):
        with pytest.raises(ValueError):
            hub.check_destination(settings, "http://172.31.250.3:8090/_hub/api/apps")
    hub.check_destination(self_hosted, "https://192.168.1.10/hook")  # an office server
    with pytest.raises(ValueError):
        hub.check_destination(behind, "https://192.168.1.10/hook")  # hosted: {account} in the address
    create_app(behind)
    with pytest.raises(esp.Unreachable):
        esp.request("POST", "http://172.31.250.3:8090/x", json_body={})


def test_the_worker_runs_for_every_account(app: TestClient, behind: Settings) -> None:
    """Each account's queued work runs with that account current, so it reaches its own data."""
    for name in ("acme", "zenith"):
        app.get(f"{BASE}/auth/status", headers=person(name=name))
    seen: list[str] = []

    class Probe:
        def __init__(self, settings: Settings) -> None:
            seen.append(f"made:{settings.database_path.parent.parent.name}")

        def tick(self) -> int:
            seen.append(f"tick:{behind.database_path.parent.parent.name}")
            return 0

        def close(self) -> None:
            pass

    workers = hub.Workers(behind, Probe)
    workers.tick()
    workers.tick()
    assert seen == ["made:acme", "tick:acme", "made:zenith", "tick:zenith", "tick:acme", "tick:zenith"]
    stop = threading.Event()
    stop.set()
    workers.run(stop)


def test_on_its_own_nothing_changes(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    migrate(settings)
    assert settings.database_path == tmp_path / "data" / "forms.db"
    assert settings.public_url == "http://localhost:8080"


def test_search_for_the_hubs_search_everywhere(app: TestClient, behind: Settings) -> None:
    """Contract 2 search (StudioHub design §7.4): forms by name, answers by any word in them,
    with the same word match as the answers screen."""
    form = make_form(app)
    answer(app, form["slug"])
    path = "/_studio/accounts/acme/search?user=usr_ada&q="
    assert app.get(path + "cara").status_code == 401
    found = app.get(path + "cara wedding", headers=signed()).json()["results"]
    assert len(found) == 1 and found[0]["type"] == "answer" and found[0]["title"] == "Cara"
    assert found[0]["subtitle"].startswith(f"{form['name']} · cara@example.com · 20")
    assert found[0]["link"].startswith(f"/forms/{form['id']}/submissions?open=sub_")
    forms = app.get(path + form["name"].lower(), headers=signed()).json()["results"]
    assert forms[0] == {
        "type": "form",
        "title": form["name"],
        "subtitle": "Open · Quote request · 1 answer",
        "link": f"/forms/{form['id']}/submissions",
    }
    assert app.get(path + "cara%20nothere", headers=signed()).json() == {"results": []}
    # The answers screen finds the same answer with the same words.
    listed = app.get(f"{BASE}/forms/{form['id']}/submissions", params={"q": "cara wedding"}, headers=person())
    assert [s["id"] for s in listed.json()["data"]] == [found[0]["link"].split("open=")[1]]


def test_automations_get_an_answer(app: TestClient, behind: Settings) -> None:
    """Contract 2 actions (StudioHub's automations): `response.get`, signed, once per key."""
    manifest = app.get("/_studio/manifest").json()
    action = next(a for a in manifest["actions"] if a["id"] == "response.get")
    assert "email" in action["returns"]
    assert manifest["events"][0]["example"]["consent"] is True
    form = make_form(app)
    answer(app, form["slug"])
    with account("acme"):
        conn = connect(behind.database_path)
        response_id = conn.execute("SELECT id FROM submissions").fetchone()["id"]
        conn.close()
    url = "/_studio/accounts/acme/actions/response.get"
    key = {"Idempotency-Key": "run_1:1"}

    unsigned = app.post(url, json={"response_id": response_id}, headers=key)
    assert unsigned.status_code == 401, unsigned.text
    got = app.post(url, json={"response_id": response_id}, headers={**signed(), **key})
    assert got.status_code == 200, got.text
    data = got.json()
    assert data["response_id"] == response_id and data["form_id"] == form["id"]
    assert data["email"] == "cara@example.com" and data["answers"]["kind"] == "Wedding"
    assert set(data) == set(action["returns"])
    again = app.post(url, json={"response_id": response_id}, headers={**signed(), **key})
    assert again.json() == data
    reused = app.post(url, json={"response_id": "sub_other"}, headers={**signed(), **key})
    assert reused.status_code == 422 and reused.json()["type"].endswith("idempotency-key-reused")
    gone = app.post(url, json={"response_id": "sub_nope"}, headers={**signed(), "Idempotency-Key": "run_1:2"})
    assert gone.status_code == 422 and gone.json()["title"] == "No answer sub_nope"
    no_key = app.post(url, json={"response_id": response_id}, headers=signed())
    assert no_key.status_code == 422
    unknown = app.post("/_studio/accounts/acme/actions/form.delete", json={}, headers={**signed(), **key})
    assert unknown.status_code == 404


def test_a_hosted_form_sends_its_answer_to_forms_not_the_hub(app: TestClient) -> None:
    """Behind StudioHub, Forms lives under /forms: the page's own form address, its spam check
    and the thank-you page must all be under it, or the browser posts to the hub (405)."""
    form = make_form(app)
    page = app.get(f"/forms/f/{form['slug']}", headers=visitor())
    action = re.search(r'<form class="fs-form" method="post" action="([^"]+)"', page.text)
    assert action is not None and action.group(1) == f"/forms/f/{form['slug']}"
    embedded = app.get(f"/forms/f/{form['slug']}?embed=1", headers=visitor())
    assert f'action="/forms/f/{form["slug"]}?embed=1"' in embedded.text
    token = re.search(r'name="fs_t" value="([^"]+)"', page.text)
    sent = app.post(
        action.group(1),
        data={
            "name": "Cara",
            "email": "cara@example.com",
            "kind": "Wedding",
            "fs_t": token.group(1) if token else "",
        },
        headers=visitor(),
        follow_redirects=False,
    )
    assert sent.status_code == 303, sent.text
    assert sent.headers["location"] == f"/forms/f/{form['slug']}/thanks"


def test_calls_to_the_hub_skip_the_check_that_keeps_webhooks_off_the_studio_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Behind StudioHub, webhooks and integrations can't reach the Studio apps' own network, but
    Forms' own calls to the hub (events, email) must: they used to be refused with "That's one of
    the Studio apps' own addresses"."""
    refused: list[str] = []

    def guard(url: str) -> None:
        refused.append(url)
        raise ValueError("That's one of the Studio apps' own addresses")

    class Reply:
        status = 202

        def __enter__(self) -> Reply:
            return self

        def __exit__(self, *_: Any) -> None:
            return None

        def read(self, _limit: int) -> bytes:
            return b'{"id": "mail_1"}'

    monkeypatch.setattr(esp, "DESTINATION_CHECK", guard)
    monkeypatch.setattr(esp.urllib.request, "urlopen", lambda req, timeout: Reply())
    with pytest.raises(esp.Unreachable):
        esp.request("POST", "http://hub:8090/_hub/api/apps/forms/events", json_body={})
    assert (
        esp.request("POST", "http://hub:8090/_hub/api/apps/forms/events", json_body={}, check=False).status
        == 202
    )
    assert refused == ["http://hub:8090/_hub/api/apps/forms/events"]


def test_emails_go_through_the_hub_without_a_sending_setup_in_forms(
    app: TestClient, behind: Settings
) -> None:
    """StudioHub design §5.3: behind the hub, form notifications are handed to the hub, which
    sends them with the account's sending setup. Forms' own "from" address isn't needed."""
    from studioapps.forms import emails, integrations, mailer

    form = make_form(app)
    answer(app, form["slug"])
    sent: list[tuple[str, dict[str, Any]]] = []

    def hub(method: str, url: str, **kw: Any) -> esp.Response:
        assert method == "POST" and kw["check"] is False
        assert kw["headers"]["Authorization"] == "Bearer shc_secret"
        sent.append((url, kw["json_body"]))
        return esp.Response(202, {"id": "mail_1", "status": "waiting"})

    with account("acme"):
        conn = connect(behind.database_path)
        try:
            submission = conn.execute("SELECT id FROM submissions").fetchone()["id"]
            with pytest.raises(emails.CantSend):
                emails.context(conn, submission)  # standalone, Forms needs its own sender
            ctx = emails.context(conn, submission, own_sender=False)
            assert ctx is not None
            message = emails.notification(ctx, "owner@example.com", behind.public_url)
            assert isinstance(message, mailer.Message)
            outcome = integrations.mail_to_hub(message, behind, hub)
            hub_down = integrations.mail_to_hub(
                message, behind, lambda *a, **kw: (_ for _ in ()).throw(esp.NoAnswer("timed out"))
            )
            refused = integrations.mail_to_hub(
                message, behind, lambda *a, **kw: esp.Response(422, {"title": "Bad"})
            )
        finally:
            conn.close()
    assert outcome.kind == "done" and hub_down.kind == "retry" and refused.kind == "failed"
    url, body = sent[0]
    assert url == "http://hub:8090/_hub/api/apps/forms/accounts/acme/mail"
    assert body["to"] == "owner@example.com" and body["reply_to"] == "cara@example.com"
    assert body["from_email"] == "" and "Open in Forms" in body["text"]


def test_sending_email_says_it_goes_through_the_hub(app: TestClient) -> None:
    got = app.get(f"{BASE}/sending", headers=person()).json()
    assert got["through_hub"] is True and got["ready"] is True and got["problems"] == []


def test_people_list_for_bring_in(app: TestClient, behind: Settings) -> None:
    """StudioHub F10: everyone who answered with an email, once each, a page at a time."""
    form = make_form(app)
    answer(app, form["slug"])
    answer(app, form["slug"])  # Cara twice: still one person
    url = "/_studio/accounts/acme/actions/people.list"
    got = app.post(url, json={"limit": 10}, headers={**signed(), "Idempotency-Key": "bring:1"})
    assert got.status_code == 200, got.text
    assert [p["email"] for p in got.json()["people"]] == ["cara@example.com"]
    assert len(got.json()["people"]) == 1 and got.json()["next"] is None
