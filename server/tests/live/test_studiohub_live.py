"""Forms behind a real StudioHub and a real Caddy 2.10: the gateway signs people in and
names the account, the hub's job runner provisions the account and pushes people with signed
calls, visitors answer hosted forms (with a file) with nobody signed in, and forged headers never
arrive.

Needs a Python with StudioHub installed (STUDIOHUB_PYTHON, e.g. the venv of a studio_hub checkout's
server/) and a Caddy 2.10+ binary (FORMS_CADDY); skipped otherwise:

    STUDIOHUB_PYTHON=../studio_hub/.venv/bin/python FORMS_CADDY=$(which caddy) pytest tests/live
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

HUB_PYTHON = os.environ.get("STUDIOHUB_PYTHON", "")
CADDY = os.environ.get("FORMS_CADDY", "")
pytestmark = pytest.mark.skipif(not (HUB_PYTHON and CADDY), reason="needs STUDIOHUB_PYTHON and FORMS_CADDY")

WEB = Path(__file__).resolve().parents[3] / "web" / "dist"
OWNER = {
    "business_name": "Acme Clinic",
    "username": "acme-clinic",
    "name": "Ada Owner",
    "email": "ada@example.com",
    "password": "correct horse battery",
}
PAGE = {"Accept": "text/html"}
FORGED = {"X-Studio-User": "usr_FORGED", "X-Studio-Role": "owner", "X-Studio-Account": "someone-else"}
"""Headers a browser might send to pretend; Caddy drops them, and the hub sends the real ones."""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait(url: str) -> None:
    for _ in range(150):
        try:
            httpx.get(url, timeout=0.5)
            return
        except httpx.HTTPError:
            time.sleep(0.1)
    raise RuntimeError(f"{url} never came up")


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    from studioapps.forms.hub import MANIFEST

    tmp = tmp_path_factory.mktemp("live")
    hub_port, app_port, gate_port = _free_port(), _free_port(), _free_port()
    gate = f"http://127.0.0.1:{gate_port}"
    hub_env = {**os.environ, "STUDIOHUB_DATA_DIR": str(tmp / "hub"), "STUDIOHUB_BASE_URL": gate}
    hub_cli = [HUB_PYTHON, "-m", "studiohub.cli"]
    procs = [
        subprocess.Popen([*hub_cli, "serve", "--port", str(hub_port)], env=hub_env, stderr=subprocess.DEVNULL)
    ]
    try:
        _wait(f"http://127.0.0.1:{hub_port}/_hub/health")
        httpx.post(f"http://127.0.0.1:{hub_port}/_hub/setup", json=OWNER).raise_for_status()
        manifest = tmp / "manifest.json"
        manifest.write_text(json.dumps(MANIFEST))
        credential = tmp / "credential"
        subprocess.run(
            [*hub_cli, "register-app", "--manifest", str(manifest), "--upstream", f"http://127.0.0.1:{app_port}",
             "--all", "--credential-file", str(credential)],
            env=hub_env, check=True, capture_output=True,
        )  # fmt: skip
        app_env = {
            **os.environ,
            "STUDIO_HUB": "on",
            "STUDIO_BASE_PATH": "/forms",
            "STUDIO_GATEWAY_IPS": "127.0.0.1",
            "STUDIO_HUB_URL": f"http://127.0.0.1:{hub_port}",
            "STUDIO_APP_CREDENTIAL": credential.read_text().strip(),
            "FORMS_BASE_URL": f"{gate}/forms",
            "FORMS_DATA_DIR": str(tmp / "hub" / "accounts"),
            "FORMS_WEB_DIR": str(WEB),
        }
        procs.append(
            subprocess.Popen(
                [sys.executable, "-m", "studioapps.forms.cli", "serve", "--port", str(app_port)],
                env=app_env,
                stderr=subprocess.DEVNULL,
            )
        )
        _wait(f"http://127.0.0.1:{app_port}/_studio/health")
        generated = subprocess.run(
            [*hub_cli, "caddyfile", "--site", f":{gate_port}", "--hub", f"127.0.0.1:{hub_port}"],
            env=hub_env, check=True, capture_output=True, text=True,
        ).stdout  # fmt: skip
        caddyfile = tmp / "Caddyfile"
        caddyfile.write_text("{\n\tadmin off\n}\n" + generated)
        procs.append(
            subprocess.Popen(
                [CADDY, "run", "--config", str(caddyfile), "--adapter", "caddyfile"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        )
        _wait(f"{gate}/_hub/health")
        yield {"gate": gate, "data": tmp / "hub" / "accounts", "app": f"http://127.0.0.1:{app_port}"}
    finally:
        for proc in procs:
            proc.terminate()
        for proc in procs:
            proc.wait(timeout=10)


def _signed_in(gate: str) -> tuple[httpx.Client, str]:
    client = httpx.Client(base_url=gate, follow_redirects=False)
    response = client.post("/_hub/login", json={"email": OWNER["email"], "password": OWNER["password"]})
    response.raise_for_status()
    return client, str(response.json()["csrf_token"])


def _until(check: Any, what: str) -> None:
    # The hub's jobs run in the background; a busy CI runner can take a while to get to them.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.2)
    raise AssertionError(what)


QUOTE = {
    "title": "Quote request",
    "fields": [
        {"key": "name", "type": "short_text", "label": "Name", "required": True, "contact": "name"},
        {"key": "email", "type": "email", "label": "Email", "required": True, "contact": "email"},
        {"key": "plans", "type": "file", "label": "Plans"},
    ],
}


def test_the_hub_provisions_the_account(stack: dict[str, Any]) -> None:
    """The hub's job runner calls /_studio/…/provision, signed with its key: the account's
    database appears in its folder."""
    database = stack["data"] / "acme-clinic" / "forms" / "forms.db"
    _until(database.exists, "the hub never provisioned the account")


def test_signed_in_through_the_gateway(stack: dict[str, Any]) -> None:
    owner, csrf = _signed_in(stack["gate"])
    me = owner.get("/_hub/session").json()["user"]
    owner.put(f"/_hub/users/{me['id']}/apps/forms", json={"role": "owner"},
              headers={"X-CSRF-Token": csrf}).raise_for_status()  # fmt: skip

    status = owner.get("/forms/api/v1/auth/status", headers=FORGED).json()
    assert status["hub"] and status["user"]["user"]["email"] == OWNER["email"]
    assert status["user"]["user"]["role"] == "owner" and status["user"]["csrf_token"] == csrf

    page = owner.get("/forms/forms", headers=PAGE)
    assert page.status_code == 200 and '<script src="/_hub/bar.js" defer>' in page.text
    assert page.headers["x-frame-options"] == "SAMEORIGIN"

    body = {"name": "Quotes", "definition": QUOTE}
    assert owner.post("/forms/api/v1/forms", json=body).status_code == 403
    made = owner.post("/forms/api/v1/forms", json=body, headers={"X-CSRF-Token": csrf})
    assert made.status_code == 201, made.text
    published = owner.post(f"/forms/api/v1/forms/{made.json()['id']}/publish", headers={"X-CSRF-Token": csrf})
    assert published.status_code == 200, published.text
    assert published.json()["url"] == f"{stack['gate']}/forms/f/quotes"


def test_visitors_answer_with_nobody_signed_in(stack: dict[str, Any]) -> None:
    import re

    anon = httpx.Client(base_url=stack["gate"], follow_redirects=False)
    page = anon.get("/forms/f/quotes", headers=PAGE)
    assert page.status_code == 200 and "/_hub/bar.js" not in page.text
    found = re.search(r'name="fs_t" value="([^"]+)"', page.text)
    time.sleep(3.5)  # people take a few seconds to fill a form in; faster looks like a bot
    sent = anon.post(
        "/forms/f/quotes",
        data={"name": "Cara", "email": "cara@example.com", "fs_t": found.group(1) if found else ""},
        files=[("plans", ("plan.pdf", b"%PDF-1.4 plan", "application/pdf"))],
        headers=FORGED,
    )
    assert sent.status_code == 303 and "/thanks" in sent.headers["location"], sent.headers
    embed = anon.get("/forms/embed/quotes.js")
    assert embed.status_code == 200 and f"{stack['gate']}/forms" in embed.text
    # The team's pages and API are not public.
    assert anon.get("/forms/forms", headers=PAGE).status_code == 302
    assert anon.get("/forms/api/v1/forms").status_code == 401

    owner, _ = _signed_in(stack["gate"])
    form = owner.get("/forms/api/v1/forms").json()["data"][0]
    [answer] = owner.get(f"/forms/api/v1/forms/{form['id']}/submissions").json()["data"]
    assert answer["answers"]["name"] == "Cara"
    detail = owner.get(f"/forms/api/v1/forms/{form['id']}/submissions/{answer['id']}").json()
    [attached] = detail["files"]
    download = owner.get(
        f"/forms/api/v1/forms/{form['id']}/submissions/{answer['id']}/files/{attached['id']}"
    )
    assert download.content == b"%PDF-1.4 plan"
    assert (stack["data"] / "acme-clinic" / "forms" / "uploads").is_dir()


def test_the_hubs_own_calls_are_never_reachable_through_the_gateway(stack: dict[str, Any]) -> None:
    anon = httpx.Client(base_url=stack["gate"])
    assert anon.get("/forms/_studio/manifest").status_code == 404


@pytest.mark.skipif(not os.environ.get("PLAYWRIGHT_CHROMIUM"), reason="needs PLAYWRIGHT_CHROMIUM")
def test_in_a_browser(stack: dict[str, Any], tmp_path: Path) -> None:
    """Signed in through the hub, the forms list and the answers load with StudioHub's bar; a
    visitor's form loads with nobody signed in. No script errors."""
    from playwright.sync_api import sync_playwright

    shots = Path(os.environ.get("FORMS_SHOTS", str(tmp_path)))
    shots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ["PLAYWRIGHT_CHROMIUM"])
        errors: list[str] = []
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        signed = context.request.post(
            f"{stack['gate']}/_hub/login", data={"email": OWNER["email"], "password": OWNER["password"]}
        )
        assert signed.ok, signed.text()
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{stack['gate']}/forms/forms")
        page.wait_for_selector(".app-bar")
        assert page.get_by_text("Log out").count() == 0  # the hub signs people out
        page.get_by_text("Quotes").first.click()
        page.wait_for_load_state("networkidle")
        assert page.url.startswith(f"{stack['gate']}/forms/forms/")  # in-app links keep the base path
        page.screenshot(path=str(shots / "hub-forms.png"))
        visitor = browser.new_page(viewport={"width": 1280, "height": 800})
        visitor.on("pageerror", lambda e: errors.append(str(e)))
        visitor.goto(f"{stack['gate']}/forms/f/quotes")
        visitor.wait_for_load_state("networkidle")
        assert "Quote request" in visitor.content()
        visitor.screenshot(path=str(shots / "hub-visitor.png"))
        browser.close()
    assert errors == []
