"""Public form pages: /f/{slug} shows a form, and posting to it sends an answer.

A form posts ordinary HTML form fields, so it works with no JavaScript at all. When
something needs fixing, the same page comes back with the answers kept and each problem
beside its field. A successful submission redirects (so reloading can't send it twice)
to the thank-you page, or to the owner's own page.

Scripts (like the embed) can send the same fields with `Accept: application/json` and get
JSON back: `{"ok": true, ...}` or `{"ok": false, "errors": {...}}`.

Visitors only ever see a published version. A draft form doesn't exist publicly, and a
closed one says so. Spam checks are in spam.py.
"""

from __future__ import annotations

import ipaddress
import json
import secrets
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib import resources
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile

from . import formsettings, jobs, render, spam
from .config import Settings
from .db import connect, transaction
from .definition import Definition
from .repositories import forms, submissions
from .repositories import settings as settings_repo
from .repositories.settings import Business, CaptchaSettings, Storage
from .uploads import save as save_upload
from .uploads import used_bytes
from .validate import Answer, Upload, check, contact_details

router = APIRouter(include_in_schema=False)

CLOSED = "This form isn't taking answers at the moment."
MISSING = "This form doesn't exist, or isn't available yet."
TOO_MANY = "That's a lot of answers from your connection. Please wait a few minutes and try again."
CHALLENGE_FAILED = "We couldn't check this was sent by a person. Please try again."
MAX_FIELDS = 500
MAX_FILES = 20
MAX_VALUE = 20_000


def client_ip(request: Request) -> str | None:
    """The visitor's address (from the proxy's header behind Caddy). None if not a real IP."""
    host = request.client.host if request.client else ""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return None


def wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def headers(page: render.Page | None = None) -> dict[str, str]:
    """No caching, and a Content-Security-Policy allowing only what this page needs."""
    sources: list[str] = []
    frame = ""
    connect_src = ""
    if page and page.nonce:
        sources.append(f"'nonce-{page.nonce}'")
    if page and page.challenge == "proof_of_work":
        connect_src = " connect-src 'self';"
    elif page and page.challenge in spam.CAPTCHA:
        origin = spam.CAPTCHA[page.challenge]["origin"]
        sources.append(origin)
        frame = f" frame-src {origin};"
        connect_src = f" connect-src {origin};"
    script = f" script-src {' '.join(sources)};" if sources else ""
    return {
        "Cache-Control": "no-store",
        "Content-Security-Policy": (
            f"default-src 'none'; style-src 'unsafe-inline' {spam.CAPTCHA['hcaptcha']['origin']};"
            f" img-src https: data:;{script}{frame}{connect_src} base-uri 'none'"
        ),
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "X-Content-Type-Options": "nosniff",
    }


def _html(content: str, status: int = 200, page: render.Page | None = None) -> HTMLResponse:
    return HTMLResponse(content, status_code=status, headers=headers(page))


def _message_page(conn: sqlite3.Connection, title: str, text: str, status: int) -> HTMLResponse:
    business = settings_repo.get_group(conn, "business", Business)
    page = render.Page(business=business.name, closed=text)
    return _html(render.page_html(Definition(title=title), page), status)


def _published(conn: sqlite3.Connection, row: sqlite3.Row) -> Definition:
    return forms.version(conn, row["id"], row["published_version"])


def _challenge(conn: sqlite3.Connection, form: sqlite3.Row) -> tuple[str, str, CaptchaSettings]:
    """The form's challenge ("", "proof_of_work", "turnstile" or "hcaptcha") and site key."""
    choice = formsettings.load(form["settings"]).spam.challenge
    captcha = settings_repo.get_group(conn, "captcha", CaptchaSettings)
    if choice == "proof_of_work":
        return "proof_of_work", "", captcha
    if choice == "captcha" and captcha.configured:
        return captcha.provider, captcha.site_key, captcha
    return "", "", captcha


def _form_page(
    conn: sqlite3.Connection,
    form: sqlite3.Row,
    definition: Definition,
    embed: bool = False,
    *,
    base: str = "",
    **extra: Any,
) -> render.Page:
    """The page for showing a form: its action, the timing token and any challenge. `base` is
    where Forms lives ("/forms" behind StudioHub), so the answer is sent to Forms, not the hub."""
    business = settings_repo.get_group(conn, "business", Business)
    kind, site_key, _ = _challenge(conn, form)
    slug = form["slug"]
    leave = embed and definition.success.kind == "redirect"  # a thank-you page elsewhere opens in the window
    return render.Page(
        action=f"{base}/f/{slug}?embed=1" if embed else f"{base}/f/{slug}",
        embed=embed,
        target="_top" if leave else "",
        business=business.name,
        hidden={spam.TOKEN: spam.make_token(settings_repo.secret_key(conn), slug)},
        challenge=kind,
        challenge_url=f"{base}/f/{slug}/challenge",
        site_key=site_key,
        nonce=secrets.token_urlsafe(16),
        **extra,
    )


# ---------------------------------------------------------------------------
# Showing the form


def prefill(definition: Definition, query: Mapping[str, list[str]]) -> dict[str, list[str]]:
    """Answers given in the page's address (?source=newsletter), for the form's own fields."""
    keys = {f.key for f in definition.inputs() if f.type != "consent"}
    return {k: [v[:500] for v in values[:20]] for k, values in query.items() if k in keys}


def _show(settings: Settings, slug: str, query: dict[str, list[str]]) -> Response:
    embed = query.get("embed") == ["1"]
    conn = connect(settings.database_path)
    try:
        row = forms.by_slug(conn, slug)
        if row is None or row["published_version"] is None:
            return _message_page(conn, "Form not found", MISSING, 404)
        definition = _published(conn, row)
        closed = closed_reason(conn, row)
        if closed:
            return _message_page(conn, definition.title, closed, 200)
        with transaction(conn):  # the install's secret is created on first use
            page = _form_page(
                conn, row, definition, embed, base=settings.base_path, values=prefill(definition, query)
            )
            count_view(conn, row["id"])
        return _html(render.page_html(definition, page), page=page)
    finally:
        conn.close()


def count_view(conn: sqlite3.Connection, form_id: str) -> None:
    """One more view today (in the business's time zone). Only a count: nothing about who."""
    day = (
        datetime.now(ZoneInfo(settings_repo.get_group(conn, "business", Business).time_zone))
        .date()
        .isoformat()
    )
    conn.execute(
        "INSERT INTO form_views (form_id, day, views) VALUES (?, ?, 1)"
        " ON CONFLICT (form_id, day) DO UPDATE SET views = views + 1",
        (form_id, day),
    )


def _query(request: Request) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for key, value in request.query_params.multi_items():
        out.setdefault(key, []).append(value)
    return out


@router.get("/f/{slug}")
async def show(slug: str, request: Request) -> Response:
    return await run_in_threadpool(_show, request.app.state.settings, slug, _query(request))


@router.get("/f/{slug}/thanks")
async def thanks(slug: str, request: Request) -> Response:
    embed = request.query_params.get("embed") == "1"

    def page() -> Response:
        conn = connect(request.app.state.settings.database_path)
        try:
            row = forms.by_slug(conn, slug)
            if row is None or row["published_version"] is None:
                return _message_page(conn, "Form not found", MISSING, 404)
            definition = _published(conn, row)
            business = settings_repo.get_group(conn, "business", Business)
            done = render.Page(business=business.name, embed=embed, nonce=secrets.token_urlsafe(16))
            body = render.success_html(definition)
            return _html(render.page_html(definition, done, body=body), page=done)
        finally:
            conn.close()

    return await run_in_threadpool(page)


@router.get("/f/{slug}/challenge")
async def challenge(request: Request) -> Response:
    """A fresh proof-of-work puzzle for the form's script to solve."""

    def make() -> dict[str, object]:
        conn = connect(request.app.state.settings.database_path)
        try:
            with transaction(conn):
                return spam.make_challenge(settings_repo.secret_key(conn))
        finally:
            conn.close()

    return JSONResponse(await run_in_threadpool(make), headers={"Cache-Control": "no-store"})


EMBED_SCRIPT = (resources.files("studioapps.forms") / "static" / "embed.js").read_text(encoding="utf-8")


@router.get("/embed/{slug}.js")
async def embed_script(slug: str, request: Request) -> Response:
    """The script embed: one tag on someone's website puts the form there, always the right height."""
    settings: Settings = request.app.state.settings

    def script() -> Response:
        conn = connect(settings.database_path)
        try:
            row = forms.by_slug(conn, slug)
            if row is None or row["published_version"] is None:
                return Response("/* Forms: no published form here */", 404, media_type="text/javascript")
            title = _published(conn, row).title
        finally:
            conn.close()
        code = (
            EMBED_SCRIPT.replace("'__BASE__'", json.dumps(settings.public_url))
            .replace("'__SLUG__'", json.dumps(row["slug"]))
            .replace("'__TITLE__'", json.dumps(title))
        )
        return Response(
            code,
            media_type="text/javascript; charset=utf-8",
            headers={"Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"},
        )

    return await run_in_threadpool(script)


# ---------------------------------------------------------------------------
# Sending answers


@dataclass(slots=True)
class Incoming:
    sent: dict[str, list[str]]
    files: dict[str, list[UploadFile]]
    as_json: bool
    embed: bool
    has_form_fields: bool
    """Sent as an HTML form (so a browser showed our page, with its timing token)."""
    ip: str | None
    meta: dict[str, Any] = field(default_factory=dict)


def _sent(data: FormData | dict[str, Any]) -> dict[str, list[str]]:
    """Form fields as key -> list of strings, ignoring files and anything oversized."""
    out: dict[str, list[str]] = {}
    items = data.multi_items() if isinstance(data, FormData) else _json_items(data)
    for key, value in items[: MAX_FIELDS * 4]:
        if isinstance(value, str) and (key in out or len(out) < MAX_FIELDS):
            out.setdefault(key, []).append(value[:MAX_VALUE])
    return out


def _json_items(data: dict[str, Any]) -> list[tuple[str, Any]]:
    items: list[tuple[str, Any]] = []
    for key, value in data.items():
        for one in value if isinstance(value, list) else [value]:
            if isinstance(one, bool):
                items.append((key, "yes" if one else ""))
            elif isinstance(one, int | float | str):
                items.append((key, str(one)))
    return items


def spam_reason(conn: sqlite3.Connection, form: sqlite3.Row, incoming: Incoming) -> tuple[str, bool]:
    """(why this looks like spam, whether the visitor should be asked to try again)."""
    sent = incoming.sent
    if spam.one(sent, spam.HONEYPOT).strip():
        return "filled in the hidden field", False
    secret = settings_repo.secret_key(conn)
    token = spam.one(sent, spam.TOKEN)
    if token or incoming.has_form_fields:
        problem = spam.token_problem(secret, form["slug"], token)
        if problem:
            return problem, False
    kind, _, captcha = _challenge(conn, form)
    if kind == "proof_of_work":
        problem = spam.pow_problem(secret, spam.one(sent, spam.POW))
        if problem:
            return problem, True
    elif kind in spam.CAPTCHA:
        problem = spam.captcha_problem(
            kind, captcha.secret, spam.one(sent, spam.CAPTCHA_FIELDS[kind]), incoming.ip
        )
        if problem:
            return problem, True
    return "", False


def _submit(settings: Settings, slug: str, incoming: Incoming, limiter: spam.RateLimiter) -> Response:
    as_json = incoming.as_json
    conn = connect(settings.database_path)
    try:
        row = forms.by_slug(conn, slug)
        if row is None or row["published_version"] is None:
            if as_json:
                return JSONResponse({"ok": False, "message": MISSING}, status_code=404)
            return _message_page(conn, "Form not found", MISSING, 404)
        definition = _published(conn, row)
        closed = closed_reason(conn, row)
        if closed:
            if as_json:
                return JSONResponse({"ok": False, "message": closed}, status_code=410)
            return _message_page(conn, definition.title, closed, 410)
        if not limiter.allow(incoming.ip, row["id"]):
            if as_json:
                return JSONResponse({"ok": False, "message": TOO_MANY}, status_code=429)
            return _message_page(conn, definition.title, TOO_MANY, 429)

        with transaction(conn):
            reason, ask_again = spam_reason(conn, row, incoming)
        uploads = {
            key: [Upload(f.filename or "", f.size or 0, f.content_type or "") for f in found]
            for key, found in incoming.files.items()
        }
        result = check(definition, incoming.sent, uploads)
        if result.ok and not reason and uploads:
            incoming_bytes = sum(u.size for found in uploads.values() for u in found)
            limit = settings_repo.get_group(conn, "storage", Storage).uploads_limit_mb * 1024 * 1024
            if used_bytes(conn) + incoming_bytes > limit:
                for key in uploads:
                    result.errors[key] = "We can't take files at the moment. Please send the form without it."
        if ask_again or (not reason and not result.ok):
            errors = result.errors
            message = CHALLENGE_FAILED if ask_again else "Please check the answers marked below."
            if as_json:
                return JSONResponse({"ok": False, "errors": errors, "message": message}, status_code=422)
            with transaction(conn):
                page = _form_page(
                    conn,
                    row,
                    definition,
                    incoming.embed,
                    base=settings.base_path,
                    values=incoming.sent,
                    errors=errors,
                    message=message,
                )
            return _html(render.page_html(definition, page), 422, page)

        answers: dict[str, Answer] = dict(result.answers)
        if reason and not result.ok:
            # A bot's answers rarely fit the form: keep what there is, for the Spam folder.
            answers = {
                k: v[0] if len(v) == 1 else v for k, v in incoming.sent.items() if not k.startswith("fs_")
            }
        with transaction(conn):
            submission_id = submissions.create(
                conn,
                form_id=row["id"],
                version=row["published_version"],
                definition=definition,
                answers=answers,
                status="spam" if reason else "new",
                spam_reason=reason,
                ip=incoming.ip,
                **incoming.meta,
            )
            if not reason:
                _save_files(conn, settings, row["id"], submission_id, definition, incoming.files, answers)
                email = contact_details(definition, result.answers).get("email", "")
                jobs.after_submission(conn, row, submission_id, email, answers, hub=settings.hub)

        success = definition.success
        if as_json:
            body: dict[str, Any] = {"ok": True, "id": None if reason else submission_id}
            if success.kind == "redirect":
                body["redirect"] = success.redirect_url
            else:
                body["message_html"] = render.success_html(definition)
            return JSONResponse(body, status_code=201)
        thanks = f"{settings.base_path}/f/{row['slug']}/thanks" + ("?embed=1" if incoming.embed else "")
        target = success.redirect_url if success.kind == "redirect" else thanks
        return RedirectResponse(target, status_code=303)
    finally:
        conn.close()


def _save_files(
    conn: sqlite3.Connection,
    settings: Settings,
    form_id: str,
    submission_id: str,
    definition: Definition,
    files: dict[str, list[UploadFile]],
    answers: dict[str, Answer],
) -> None:
    """Store the files of a checked answer, and record them in its answers as name, size and id."""
    changed = False
    for f in definition.inputs():
        if f.type != "file" or not answers.get(f.key):
            continue
        saved = []
        for upload in files.get(f.key, [])[: f.max_files]:
            upload.file.seek(0)
            kept = save_upload(
                conn,
                settings,
                form_id=form_id,
                submission_id=submission_id,
                field_key=f.key,
                name=upload.filename or "file",
                content_type=upload.content_type or "",
                stream=upload.file,
                max_bytes=f.max_size_mb * 1024 * 1024,
            )
            saved.append({"id": kept.id, "name": kept.name, "size": kept.size, "type": kept.content_type})
        answers[f.key] = saved  # type: ignore[assignment]
        changed = True
    if changed:
        conn.execute("UPDATE submissions SET answers = ? WHERE id = ?", (json.dumps(answers), submission_id))


def closed_reason(conn: sqlite3.Connection, form: sqlite3.Row) -> str:
    """Why the form isn't taking answers ("" if it is): closed, past its date, or full."""
    limits = formsettings.load(form["settings"]).limits
    message = limits.closed_message or CLOSED
    if form["status"] != "open":
        return message
    if limits.close_at and datetime.now(UTC) >= limits.close_at:
        return message
    if limits.max_submissions:
        count = conn.execute(
            "SELECT COUNT(*) FROM submissions WHERE form_id = ? AND status != 'spam'", (form["id"],)
        ).fetchone()[0]
        if count >= limits.max_submissions:
            return message
    return ""


def limiter(request: Request) -> spam.RateLimiter:
    found: spam.RateLimiter | None = getattr(request.app.state, "rate_limiter", None)
    if found is None:
        found = request.app.state.rate_limiter = spam.RateLimiter()
    return found


@router.post("/f/{slug}")
async def submit(slug: str, request: Request) -> Response:
    as_json = wants_json(request)
    has_form_fields = False
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            payload = await request.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            return JSONResponse({"ok": False, "message": "Send a JSON object of answers."}, status_code=400)
        sent = _sent(payload)
        as_json = True
        return await _run(request, slug, sent, {}, as_json, has_form_fields)
    # Attached files stay readable only inside this block, so the answer is handled here.
    async with request.form(max_files=MAX_FILES, max_fields=MAX_FIELDS) as data:
        return await _run(request, slug, _sent(data), _files(data), as_json, True)


async def _run(
    request: Request,
    slug: str,
    sent: dict[str, list[str]],
    files: dict[str, list[UploadFile]],
    as_json: bool,
    has_form_fields: bool,
) -> Response:
    incoming = Incoming(
        sent=sent,
        files=files,
        as_json=as_json,
        embed=request.query_params.get("embed") == "1",
        has_form_fields=has_form_fields,
        ip=client_ip(request),
        meta={
            "user_agent": request.headers.get("user-agent", ""),
            "referrer": request.headers.get("referer", ""),
        },
    )
    return await run_in_threadpool(_submit, request.app.state.settings, slug, incoming, limiter(request))


def _files(data: FormData) -> dict[str, list[UploadFile]]:
    out: dict[str, list[UploadFile]] = {}
    for key, value in data.multi_items():
        if isinstance(value, UploadFile) and value.filename:
            out.setdefault(key, []).append(value)
    return out
