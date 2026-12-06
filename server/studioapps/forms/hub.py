"""Running behind StudioHub (STUDIO_HUB=on).

StudioHub signs people in, says which apps they may open and with what role, and sends every
request for Forms through its gateway (the shared Caddy) at STUDIO_BASE_PATH, e.g. /forms.
The gateway adds X-Studio-* headers saying which account and person a request is for. Here
Forms:

- believes those headers only from the gateway (STUDIO_GATEWAY_IPS);
- keeps each hub account in its own folder of the hub's data, `<data>/<account>/forms/` (its
  database, uploaded files and backups), made the first time it's needed; `config.CURRENT_ACCOUNT`
  says which account the current request is for, and the settings follow it;
- knows people by the hub's id, adding anyone it hasn't met yet as they arrive, with the hub's
  role for them: Owner, or Member;
- gives each person one Forms session per account, kept by the server and never sent to the
  browser, so the rest of the app (the security token included) works as it does alone;
- leaves logging in, passwords and adding or removing people to the hub;
- lets visitors' pages through with nobody signed in: hosted forms (`/f/…`, where answers and
  files are sent too) and the embed scripts (`/embed/…`). The hub's gateway reads them from the
  manifest's `public_paths`, and sends only the account;
- answers the hub's own calls at /_studio/..., which the gateway never lets a browser reach,
  checking the hub's signed token (EdDSA, keys from the hub's /.well-known/jwks.json);
- runs the background work (emails, webhooks, clean-up) for each account in turn.

Without STUDIO_HUB nothing here is used, and Forms runs exactly as before.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import socket
import sqlite3
import threading
import time
import urllib.request
from collections.abc import Awaitable, Callable, MutableMapping
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from typing import Annotated, Any
from urllib.parse import quote, unquote, urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from . import __version__, accounts
from .config import ACCOUNT_NAME, APP_FOLDER, CURRENT_ACCOUNT, Settings, account
from .db import connect, migrate, now, transaction
from .errors import ProblemError
from .ids import new_id
from .integrations import EXAMPLE
from .repositories import settings as stored

log = logging.getLogger("forms")

SLUG = APP_FOLDER
"""The app's name in the hub: its path, its folder in each account, and its tokens' audience."""

ROLES = [
    {"id": "owner", "name": "Owner"},
    {"id": "member", "name": "Member"},
]

MANIFEST: dict[str, Any] = {
    "slug": SLUG,
    "name": "Forms",
    "version": __version__,
    "contract": 2,
    "roles": ROLES,
    "default_role": "member",
    "port": 8080,
    # What visitors open without signing in: hosted forms (shown, answered, files sent, the
    # spam challenge, the thank-you page) and the scripts websites embed them with.
    "public_paths": ["/f/", "/embed/"],
    # Scripts and other Studio apps (Pages lists forms) call the API with one of the account's keys.
    "api_paths": ["/api/v1/"],
    # Contract 2: StudioHub's Home (design §7): figures, things needing attention, activity.
    "stats": [
        {
            "id": "answers_week",
            "label": "New answers this week",
            "format": "number",
            "link": f"/{SLUG}/forms",
        },
        {"id": "unread", "label": "Unread answers", "format": "number", "link": f"/{SLUG}/forms"},
        {"id": "forms", "label": "Forms", "format": "number", "link": f"/{SLUG}/forms"},
    ],
    "attention": True,
    "search": True,
    "events": [
        {
            "type": "response.received",
            "summary": "New answer to {form.title} from {from}",
            "feed": True,
            "example": EXAMPLE,
        },
        # Sent before 0.14; still declared so the hub's activity keeps showing those.
        {"type": "submission.created", "summary": "New answer to {form.title} from {from}", "feed": True},
    ],
    # Contract 2: what StudioHub's automations can ask Forms to do (design §6).
    "actions": [
        {
            "id": "response.get",
            "name": "Get an answer",
            "input": {
                "type": "object",
                "required": ["response_id"],
                "additionalProperties": False,
                "properties": {"response_id": {"type": "string", "minLength": 1, "maxLength": 60}},
            },
            "returns": sorted(EXAMPLE),
        }
    ],
}

ACCOUNT_ID = re.compile(r"^acc_[A-Za-z0-9]{1,36}$")
NO_LOCAL_PASSWORD = "!studiohub"
SESSION_KEY = "hub_session_key"
HUB_ACCOUNT_ID = "hub_account_id"

STUDIO_NETWORK = ipaddress.ip_network("172.31.250.0/24")
"""The Docker network the Studio apps, StudioHub and the shared Caddy share (studio-edge)."""

ASGIApp = Callable[[MutableMapping[str, Any], Any, Any], Awaitable[None]]


def _role(value: str) -> str:
    return value if value in ("owner", "member") else "member"


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Accounts: the hub's, each with its folder


_ready: set[tuple[str, str]] = set()
"""(data folder, account) pairs set up in this process."""
_ready_lock = threading.Lock()


def ensure_account(settings: Settings, name: str, account_id: str = "", display_name: str = "") -> None:
    """The hub's account, with its folder and database made and migrated, and the hub's id for
    it noted. A new account takes the hub's name for it (or its username) until an owner sets one."""
    done = (str(settings.data_dir), name)
    if done in _ready and not display_name:
        return
    if not ACCOUNT_NAME.match(name):
        raise ProblemError(404, "no-account", "No such account", None)
    with _ready_lock:
        if done in _ready and not display_name:
            return
        with account(name):
            applied = migrate(settings)
            if applied:
                log.info("Account %s: applied migrations %s", name, ", ".join(applied))
            conn = connect(settings.database_path)
            try:
                with transaction(conn):
                    if account_id and stored.get_value(conn, HUB_ACCOUNT_ID) != account_id:
                        stored.put_value(conn, HUB_ACCOUNT_ID, account_id)
                    business = stored.get_group(conn, "business", stored.Business)
                    if not business.name or (display_name and business.name == name):
                        stored.put_group(
                            conn, "business", business.model_copy(update={"name": display_name or name})
                        )
            finally:
                conn.close()
        _ready.add(done)


def _open(settings: Settings, name: str) -> sqlite3.Connection:
    ensure_account(settings, name)
    with account(name):
        return connect(settings.database_path)


# ---------------------------------------------------------------------------
# People


def upsert_user(conn: sqlite3.Connection, hub_id: str, email: str, name: str, role: str) -> str:
    """Call inside a transaction. The person's row, made or brought up to date, and switched on.
    Someone who already logs in here with the same email is linked to the hub's id."""
    email = email.strip().lower()
    row = conn.execute("SELECT * FROM users WHERE hub_user_id = ?", (hub_id,)).fetchone()
    if row is None:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        user_id = new_id("user")
        conn.execute(
            "INSERT INTO users (id, email, name, role, password_hash, created_at, hub_user_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, email, name, role, NO_LOCAL_PASSWORD, now(), hub_id),
        )
        return user_id
    user_id = str(row["id"])
    wanted = (hub_id, email, name or row["name"], role, 1)
    if (row["hub_user_id"], row["email"], row["name"], row["role"], row["active"]) != wanted:
        clash = conn.execute("SELECT 1 FROM users WHERE email = ? AND id != ?", (email, user_id)).fetchone()
        conn.execute(
            "UPDATE users SET hub_user_id = ?, email = ?, name = ?, role = ?, active = 1 WHERE id = ?",
            (hub_id, row["email"] if clash else email, wanted[2], role, user_id),
        )
    return user_id


def switch_off(conn: sqlite3.Connection, user_id: str) -> None:
    """Call inside a transaction. They can't open Forms; what they wrote stays theirs."""
    conn.execute("UPDATE users SET active = 0 WHERE id = ?", (user_id,))
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def _token(conn: sqlite3.Connection, name: str, hub_id: str) -> str | None:
    key = stored.get_value(conn, SESSION_KEY)
    if not key:
        return None
    return "hub." + hmac.new(bytes.fromhex(key), f"{name}:{hub_id}".encode(), hashlib.sha256).hexdigest()


def _settled_token(
    conn: sqlite3.Connection, name: str, hub_id: str, who: tuple[str, str, str], csrf: str
) -> str | None:
    """The session's cookie value if the person and their session are already as the gateway
    says (and the session isn't near its end), found without writing anything."""
    token = _token(conn, name, hub_id)
    if token is None:
        return None
    row = conn.execute(
        "SELECT email, name, role, active FROM users WHERE hub_user_id = ?", (hub_id,)
    ).fetchone()
    email, person, role = who
    if (
        row is None
        or (row["email"], row["role"], row["active"]) != (email, role, 1)
        or (person and row["name"] != person)
    ):
        return None
    session = conn.execute(
        "SELECT csrf_token, expires_at FROM sessions WHERE token_hash = ?", (accounts.token_hash(token),)
    ).fetchone()
    if session is None or session["csrf_token"] != csrf:
        return None
    if datetime.fromisoformat(session["expires_at"]) < datetime.now(UTC) + timedelta(days=1):
        return None
    return token


def session_for(settings: Settings, name: str, headers: dict[str, str]) -> str | None:
    """The Forms session for the person the gateway names: their row and session made or
    brought up to date. Returns the session's cookie value (which only ever travels inside the
    server), or None when nobody is signed in."""
    hub_id = headers.get("x-studio-user", "")
    if not hub_id:
        return None
    email = headers.get("x-studio-email", "").strip().lower()
    person = unquote(headers.get("x-studio-name", ""))
    role = _role(headers.get("x-studio-role", "member"))
    csrf = headers.get("x-studio-csrf", "") or secrets.token_urlsafe(24)
    conn = _open(settings, name)
    try:
        settled = _settled_token(conn, name, hub_id, (email, person, role), csrf)
        if settled:
            return settled  # the usual case: nothing to write, so no write lock
        with transaction(conn):
            user_id = upsert_user(conn, hub_id, email, person, role)
            if not stored.get_value(conn, SESSION_KEY):
                stored.put_value(conn, SESSION_KEY, secrets.token_hex(32))
            token = _token(conn, name, hub_id)
            assert token is not None
            hashed = accounts.token_hash(token)
            moment = datetime.now(UTC)
            row = conn.execute("SELECT csrf_token FROM sessions WHERE token_hash = ?", (hashed,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO sessions (token_hash, user_id, csrf_token, created_at, expires_at,"
                    " last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        hashed,
                        user_id,
                        csrf,
                        _iso(moment),
                        _iso(moment + accounts.SESSION_LIFETIME),
                        _iso(moment),
                    ),
                )
                conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (_iso(moment), user_id))
            else:
                conn.execute(
                    "UPDATE sessions SET user_id = ?, csrf_token = ?, expires_at = ? WHERE token_hash = ?",
                    (user_id, csrf, _iso(moment + accounts.SESSION_LIFETIME), hashed),
                )
    finally:
        conn.close()
    return token


# ---------------------------------------------------------------------------
# The gateway: only it may say who someone is


async def _send_problem(send: Any, status: int, kind: str, title: str, detail: str) -> None:
    """A problem response (RFC 9457) from the ASGI layers, before FastAPI's handlers."""
    body = {
        "type": f"https://getstudioapps.com/problems/{kind}",
        "title": title,
        "status": status,
        "detail": detail,
    }
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/problem+json")],
        }
    )
    await send({"type": "http.response.body", "body": json.dumps(body).encode()})


def _studio_path(path: str) -> bool:
    return path == "/_studio" or path.startswith("/_studio/")


class GatewayOnly:
    """Outermost layer. Requests must come from the gateway, except the hub's own calls to
    /_studio/ (which carry its signed token) and the health check (Docker's, from inside)."""

    def __init__(self, app: ASGIApp, gateway_ips: tuple[str, ...]) -> None:
        self.app = app
        self.gateway_ips = gateway_ips

    async def __call__(self, scope: MutableMapping[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path: str = scope.get("path", "")
        peer = (scope.get("client") or ("", 0))[0]
        if _studio_path(path) or path == "/api/v1/health" or peer in self.gateway_ips:
            return await self.app(scope, receive, send)
        await _send_problem(
            send, 403, "not-through-gateway", "Open Forms from StudioHub", "Forms is behind StudioHub here."
        )
        return None


# What the hub does instead: logging in and out, passwords, the first-run setup, and adding,
# changing or removing people.
_HUB_DOES = [
    (frozenset({"POST", "PUT", "DELETE"}), re.compile(r"^/api/v1/auth/(setup|login|logout|password)$")),
    (frozenset({"POST", "PATCH", "PUT", "DELETE"}), re.compile(r"^/api/v1/users(/.*)?$")),
]


def hub_does(method: str, path: str) -> bool:
    return any(method in methods and pattern.match(path) for methods, pattern in _HUB_DOES)


def _strip_sign_in_cookies(raw: str) -> str:
    """The browser's cookies without Forms' own session cookie (the hub signs people in)."""
    jar: SimpleCookie = SimpleCookie()
    try:
        jar.load(raw)
    except Exception:
        return ""
    return "; ".join(f"{k}={m.coded_value}" for k, m in jar.items() if k != accounts.SESSION_COOKIE)


class HubScope:
    """Inside the base path (it sits inside BasePath, which sets root_path): every request is
    for the account the gateway names, as the person it names, if any."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: MutableMapping[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path: str = scope.get("path", "")
        root: str = scope.get("root_path", "")
        if root and path.startswith(root + "/"):
            path = path[len(root) :]  # the app's own path
        if _studio_path(path) or path == "/api/v1/health":
            return await self.app(scope, receive, send)
        if hub_does(scope.get("method", "GET"), path):
            await _send_problem(
                send, 409, "managed-by-studiohub", "Managed in StudioHub",
                "Signing in, passwords and people are looked after in StudioHub.",
            )  # fmt: skip
            return None
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        name = headers.get("x-studio-account", "")
        account_id = headers.get("x-studio-account-id", "")
        if not ACCOUNT_NAME.match(name) or not ACCOUNT_ID.match(account_id):
            await _send_problem(send, 404, "no-account", "No account", "Open Forms from StudioHub.")
            return None
        await run_in_threadpool(ensure_account, self.settings, name, account_id)
        token = None
        if not headers.get("authorization"):
            token = await run_in_threadpool(session_for, self.settings, name, headers)
        cookies = _strip_sign_in_cookies(headers.get("cookie", ""))
        if token:
            ours = f"{accounts.SESSION_COOKIE}={token}"
            cookies = f"{cookies}; {ours}" if cookies else ours
        raw = [(k, v) for k, v in scope.get("headers", []) if k.lower() != b"cookie"]
        if cookies:
            raw.append((b"cookie", cookies.encode("latin-1")))
        reset = CURRENT_ACCOUNT.set(name)
        try:
            await self.app(dict(scope, headers=raw), receive, send)
        finally:
            CURRENT_ACCOUNT.reset(reset)
        return None


# ---------------------------------------------------------------------------
# Outgoing calls


def check_destination(settings: Settings, url: str) -> None:
    """Behind StudioHub, webhooks, Campaign and Ledger can't be pointed at the Studio apps' own
    network (the hub's API, the shared Caddy, the other apps); on a hosted hub (whose address
    holds {account}), at no private address at all. Raises ValueError."""
    if not settings.hub:
        return
    host = urlsplit(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        raise ValueError(f"{host} couldn't be found") from None
    public_only = "{account}" in settings.base_url
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address in STUDIO_NETWORK:
            raise ValueError("That's one of the Studio apps' own addresses")
        if public_only and (
            address.is_private or address.is_loopback or address.is_link_local or address.is_reserved
        ):
            raise ValueError("That address isn't on the public internet")


# ---------------------------------------------------------------------------
# The background work, for every account


class Workers:
    """Behind StudioHub: one worker per account, each run in turn with its account current."""

    def __init__(self, settings: Settings, make: Callable[[Settings], Any]) -> None:
        self.settings = settings
        self.make = make
        self.workers: dict[str, Any] = {}

    def tick(self) -> int:
        ran = 0
        for name in self.settings.hub_accounts():
            with account(name):
                try:
                    worker = self.workers.get(name)
                    if worker is None:
                        worker = self.workers[name] = self.make(self.settings)
                    ran += int(worker.tick())
                except Exception:  # one account's trouble mustn't stop the others
                    log.exception("Background work failed for account %s", name)
        return ran

    def run(self, stop: threading.Event, idle_seconds: float = 2.0) -> None:
        log.info("Worker started (every StudioHub account)")
        while not stop.is_set():
            if not self.tick():
                stop.wait(idle_seconds)
        for name, worker in self.workers.items():
            with account(name):
                worker.close()
        log.info("Worker stopped")


# ---------------------------------------------------------------------------
# The hub's signed calls


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _get_json(url: str, credential: str = "") -> dict[str, Any]:
    headers = {"Accept": "application/json"}
    if credential:
        headers["Authorization"] = f"Bearer {credential}"
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=10) as response:  # the hub's internal address
        data: dict[str, Any] = json.loads(response.read())
        return data


class HubKeys:
    """The hub's public keys, fetched from its /.well-known/jwks.json and fetched again when a
    token names a key not seen yet (at most once a minute)."""

    def __init__(self, hub_url: str) -> None:
        self.hub_url = hub_url
        self.keys: dict[str, Ed25519PublicKey] = {}
        self._fetched_at = -60.0

    def key(self, kid: str) -> Ed25519PublicKey | None:
        if kid not in self.keys and time.monotonic() - self._fetched_at > 60:
            self._fetched_at = time.monotonic()
            try:
                document = _get_json(f"{self.hub_url}/.well-known/jwks.json")
                self.keys = {
                    k["kid"]: Ed25519PublicKey.from_public_bytes(_unb64(k["x"]))
                    for k in document.get("keys", [])
                    if k.get("kty") == "OKP" and k.get("crv") == "Ed25519"
                }
            except Exception:
                log.warning("Couldn't fetch StudioHub's keys from %s", self.hub_url, exc_info=True)
        return self.keys.get(kid)

    def verify(self, token: str) -> dict[str, Any]:
        try:
            head, body, signature = token.split(".")
            header = json.loads(_unb64(head))
            claims: dict[str, Any] = json.loads(_unb64(body))
        except ValueError as exc:
            raise ProblemError(401, "bad-token", "Not a StudioHub token", None) from exc
        key = self.key(str(header.get("kid", ""))) if header.get("alg") == "EdDSA" else None
        if key is None:
            raise ProblemError(401, "bad-token", "Unknown signing key", None)
        try:
            key.verify(_unb64(signature), f"{head}.{body}".encode())
        except InvalidSignature as exc:
            raise ProblemError(401, "bad-token", "Bad signature", None) from exc
        if not isinstance(claims.get("exp"), int) or claims["exp"] < time.time() - 5:
            raise ProblemError(401, "bad-token", "Expired token", None)
        if claims.get("aud") != SLUG:
            raise ProblemError(401, "bad-token", "Token for another app", None)
        return claims


def report_started(settings: Settings, attempts: int = 12, wait: float = 5.0) -> None:
    """Tell the hub which version is running (best effort). Freshly installed, the app starts
    before the hub has stored its credential, so it tries for a minute."""
    if not settings.hub_url or not settings.app_credential:
        return
    body = json.dumps({"type": "started", "payload": {"version": __version__}}).encode()
    for attempt in range(attempts):
        request = urllib.request.Request(
            f"{settings.hub_url}/_hub/api/apps/{SLUG}/events",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {settings.app_credential}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:  # the hub's internal address
                response.read()
            return
        except (OSError, ValueError):
            if attempt + 1 < attempts:
                time.sleep(wait)
    log.info("Couldn't tell StudioHub this version started; carrying on")


class UserDocument(BaseModel):
    """What the hub sends for a person (SCIM-style names)."""

    model_config = ConfigDict(extra="ignore")
    id: Annotated[str, Field(min_length=1, max_length=100)]
    userName: Annotated[str, Field(min_length=3, max_length=320)]  # SCIM's name for it
    name: dict[str, str] = Field(default_factory=dict)
    active: bool = True
    role: str = "member"


class Provision(BaseModel):
    model_config = ConfigDict(extra="ignore")
    account_id: Annotated[str, Field(min_length=5, max_length=40)]
    name: Annotated[str, Field(max_length=200)] = ""
    """The account's display name, when the hub sends it ("Acme Clinic" for acme-clinic)."""


class Revoke(BaseModel):
    model_config = ConfigDict(extra="ignore")
    user_id: str = ""


# ---------------------------------------------------------------------------
# Automations' actions (contract 2)


def _response_get(conn: sqlite3.Connection, given: dict[str, Any]) -> dict[str, Any]:
    from . import hubactions
    from .integrations import response_data

    response_id = str(given.get("response_id", "")).strip()
    if not response_id:
        raise ProblemError(422, "bad-input", "response_id is needed", None)
    data = response_data(conn, response_id)
    if data is None:
        raise hubactions.missing("answer", response_id)
    return data


ACTIONS: dict[str, Callable[[sqlite3.Connection, dict[str, Any]], dict[str, Any]]] = {
    "response.get": _response_get,
}


def studio_router(settings: Settings, keys: HubKeys) -> APIRouter:
    """/_studio/...: called by the hub on the internal network, never through the gateway."""
    router = APIRouter(prefix="/_studio", include_in_schema=False)

    def hub_call(authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
        token = (authorization or "").removeprefix("Bearer ").strip()
        if not token:
            raise ProblemError(401, "bad-token", "StudioHub's signed token is missing", None)
        return keys.verify(token)

    signed = [Depends(hub_call)]

    @router.get("/manifest")
    def manifest() -> dict[str, Any]:
        return MANIFEST

    @router.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__}

    @router.post("/accounts/{name}/provision", dependencies=signed)
    def provision(name: str, body: Provision) -> dict[str, Any]:
        if not ACCOUNT_ID.match(body.account_id):
            raise ProblemError(422, "bad-account", "Not an account id", None)
        ensure_account(settings, name, body.account_id, body.name.strip())
        return {"account": name, "provisioned": True}

    @router.post("/accounts/{name}/deprovision", status_code=204, dependencies=signed)
    def deprovision(name: str) -> Response:
        # The hub stops sending anyone; the forms and answers stay until the account is deleted.
        return Response(status_code=204)

    @router.put("/accounts/{name}/users/{user_id}", dependencies=signed)
    def put_user(name: str, user_id: str, body: UserDocument) -> dict[str, Any]:
        conn = _open(settings, name)
        try:
            with transaction(conn):
                local_id = upsert_user(
                    conn, user_id, body.userName, body.name.get("formatted", ""), _role(body.role)
                )
                if not body.active:
                    switch_off(conn, local_id)
        finally:
            conn.close()
        return {"id": local_id}

    @router.delete("/accounts/{name}/users/{user_id}", status_code=204, dependencies=signed)
    def delete_user(name: str, user_id: str) -> Response:
        """They no longer have Forms: switched off, so their notes still say who wrote them."""
        conn = _open(settings, name)
        try:
            with transaction(conn):
                row = conn.execute(
                    "SELECT id FROM users WHERE hub_user_id = ? AND active = 1", (user_id,)
                ).fetchone()
                if row is not None:
                    switch_off(conn, row["id"])
        finally:
            conn.close()
        return Response(status_code=204)

    @router.post("/accounts/{name}/sessions/revoke", status_code=204, dependencies=signed)
    def revoke(name: str, body: Revoke | None = None) -> Response:
        # The gateway checks every request with the hub, so nothing here outlives a sign-out;
        # this just drops the server-side session, which the next request makes again.
        if body and body.user_id:
            conn = _open(settings, name)
            try:
                with transaction(conn):
                    conn.execute(
                        "DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE hub_user_id = ?)",
                        (body.user_id,),
                    )
            finally:
                conn.close()
        return Response(status_code=204)

    @router.post("/accounts/{name}/sync", dependencies=signed)
    def sync(name: str) -> dict[str, Any]:
        """Bring the account's people in line with the hub's list."""
        if not settings.hub_url or not settings.app_credential:
            raise ProblemError(409, "no-hub", "STUDIO_HUB_URL and STUDIO_APP_CREDENTIAL aren't set", None)
        listed = _get_json(
            f"{settings.hub_url}/_hub/api/apps/{SLUG}/accounts/{quote(name)}/users", settings.app_credential
        )
        found = [UserDocument.model_validate(u) for u in listed.get("users", [])]
        conn = _open(settings, name)
        try:
            with transaction(conn):
                keep = {
                    upsert_user(conn, p.id, p.userName, p.name.get("formatted", ""), _role(p.role))
                    for p in found
                    if p.active
                }
                for row in conn.execute(
                    "SELECT id FROM users WHERE hub_user_id IS NOT NULL AND active = 1"
                ).fetchall():
                    if row["id"] not in keep:
                        switch_off(conn, row["id"])
        finally:
            conn.close()
        return {"users": len(keep)}

    @router.get("/accounts/{name}/stats", dependencies=signed)
    def stats(name: str) -> dict[str, Any]:
        """Figures for StudioHub's Home."""
        conn = _open(settings, name)
        try:
            week = _iso(datetime.now(UTC) - timedelta(days=7))
            answers = conn.execute(
                "SELECT COUNT(*) FROM submissions WHERE status != 'spam' AND created_at >= ?", (week,)
            ).fetchone()[0]
            unread = conn.execute("SELECT COUNT(*) FROM submissions WHERE status = 'new'").fetchone()[0]
            forms = conn.execute("SELECT COUNT(*) FROM forms").fetchone()[0]
        finally:
            conn.close()
        return {"stats": {"answers_week": answers, "unread": unread, "forms": forms}}

    @router.get("/accounts/{name}/search", dependencies=signed)
    def search(name: str, q: str = "", user: str = "", limit: int = 8) -> dict[str, Any]:
        """StudioHub's search everywhere: forms and answers (not spam)."""
        from . import search as finding

        conn = _open(settings, name)
        try:
            return {"results": finding.find(conn, q[:100], max(1, min(limit, 20)))}
        finally:
            conn.close()

    @router.get("/accounts/{name}/attention", dependencies=signed)
    def attention(name: str, user: str = "") -> dict[str, Any]:
        """Unread answers, form by form: owners and members alike read the inbox."""
        conn = _open(settings, name)
        try:
            rows = conn.execute(
                "SELECT f.id, f.name, COUNT(*) AS unread FROM submissions s JOIN forms f ON f.id = s.form_id"
                " WHERE s.status = 'new' GROUP BY f.id ORDER BY unread DESC, f.name LIMIT 5"
            ).fetchall()
        finally:
            conn.close()
        return {
            "items": [
                {
                    "key": f"unread-{r['id']}",
                    "text": f"{r['unread']} unread answer{'s' if r['unread'] != 1 else ''} to {r['name']}",
                    "count": r["unread"],
                    "level": "normal",
                    "link": f"{settings.base_path}/forms/{r['id']}/submissions",
                }
                for r in rows
            ]
        }

    @router.post("/accounts/{name}/actions/{action}")
    def do_action(
        name: str,
        action: str,
        body: dict[str, Any],
        idempotency_key: Annotated[str, Header()] = "",
        claims: dict[str, Any] = Depends(hub_call),  # noqa: B008
    ) -> dict[str, Any]:
        """An automation step (design §6.2). Once per Idempotency-Key; see hubactions.py."""
        from . import hubactions

        do = ACTIONS.get(action)
        if do is None:
            raise ProblemError(404, "no-action", f"Forms has no action {action!r}", None)
        conn = _open(settings, name)
        try:
            with account(name):
                return hubactions.perform(conn, idempotency_key, action, body, do, claims)
        finally:
            conn.close()

    @router.get("/accounts/{name}/local-users", dependencies=signed)
    def local_users(name: str) -> dict[str, Any]:
        """The account's people who log in with a Forms password, for the hub to move over.
        Never their password hashes."""
        conn = _open(settings, name)
        try:
            rows = conn.execute(
                "SELECT id, email, name, role FROM users"
                " WHERE active = 1 AND hub_user_id IS NULL AND password_hash != ? ORDER BY created_at",
                (NO_LOCAL_PASSWORD,),
            ).fetchall()
        finally:
            conn.close()
        return {
            "data": [{"id": r["id"], "email": r["email"], "name": r["name"], "role": r["role"]} for r in rows]
        }

    @router.delete("/accounts/{name}/local-users/{local_id}", status_code=204, dependencies=signed)
    def delete_local(name: str, local_id: str) -> Response:
        """They've chosen a StudioHub password: their Forms password goes, their row stays."""
        conn = _open(settings, name)
        try:
            with transaction(conn):
                changed = conn.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash != ?",
                    (NO_LOCAL_PASSWORD, local_id, NO_LOCAL_PASSWORD),
                ).rowcount
                if changed:
                    conn.execute("DELETE FROM sessions WHERE user_id = ?", (local_id,))
        finally:
            conn.close()
        return Response(status_code=204 if changed else 404)

    return router
