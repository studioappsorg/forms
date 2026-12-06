"""The emails Forms sends about a submission: the notification to the form's owners,
and the auto-reply to the person who sent it.

Templates are Markdown with merge fields like {{name}}. Values are put in after the
Markdown is rendered, and escaped, so nothing a visitor types can add links or formatting
to an email.
"""

from __future__ import annotations

import html
import json
import re
import secrets
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from . import markdown
from .definition import Definition
from .formsettings import load as load_settings
from .mailer import Message
from .repositories import forms
from .repositories import settings as settings_repo
from .repositories.settings import Business, Sender
from .validate import display

_TOKEN = re.compile(r"\{\{\s*([a-z][a-z0-9_]*)\s*\}\}")


class CantSend(Exception):
    """Something about the install stops this email (e.g. no sender address yet)."""


@dataclass(frozen=True, slots=True)
class Answers:
    """A submission's answers with their questions, in the form's order."""

    rows: list[tuple[str, str]]

    def html(self) -> str:
        cells = "".join(
            '<tr><td style="padding:10px 0;border-top:1px solid #e4e9f1;vertical-align:top">'
            f'<div style="font-size:13px;font-weight:600;color:#506078">{html.escape(q)}</div>'
            f'<div style="margin-top:2px;white-space:pre-wrap">{html.escape(a) or "—"}</div></td></tr>'
            for q, a in self.rows
        )
        return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cells}</table>'

    def text(self) -> str:
        return "\n".join(f"{q}:\n  {a or '—'}" for q, a in self.rows)


def answers_for(definition: Definition, answers: Mapping[str, object]) -> Answers:
    rows = [
        (f.label or f.key, display(answers.get(f.key))) for f in definition.inputs() if f.type != "hidden"
    ]
    return Answers(rows)


def fill(template: str, values: Mapping[str, str], answers: Answers) -> tuple[str, str]:
    """A Markdown template with merge fields, as (html, text)."""
    marks: dict[str, str] = {}

    def mark(match: re.Match[str]) -> str:
        token = f"FSMERGE{secrets.token_hex(6)}X"
        marks[token] = match.group(1)
        return token

    marked = _TOKEN.sub(mark, template)
    rendered = markdown.to_html(marked)
    text = markdown.to_text(marked)
    for token, name in marks.items():
        if name == "answers":
            # On a line of its own the table replaces the paragraph, so it isn't nested inside one.
            rendered = rendered.replace(f"<p>{token}</p>", answers.html()).replace(token, answers.html())
            text = text.replace(token, answers.text())
        else:
            value = values.get(name, "")
            rendered = rendered.replace(token, html.escape(value))
            text = text.replace(token, value)
    return rendered, text


def fill_line(template: str, values: Mapping[str, str]) -> str:
    """A one-line template (a subject), with merge fields filled in and line breaks removed."""
    filled = _TOKEN.sub(lambda m: values.get(m.group(1), ""), template)
    return " ".join(filled.split())[:250]


def layout(body_html: str, footer: str = "", button: tuple[str, str] | None = None) -> str:
    action = ""
    if button:
        label, url = button
        action = (
            f'<p style="margin:24px 0 0"><a href="{html.escape(url)}" style="display:inline-block;'
            "padding:11px 20px;border-radius:8px;background:#4768da;color:#ffffff;font-weight:700;"
            f'text-decoration:none">{html.escape(label)}</a></p>'
        )
    foot = (
        f'<p style="margin:18px 0 0;color:#8592a6;font-size:12px;text-align:center">{html.escape(footer)}</p>'
        if footer
        else ""
    )
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"></head>'
        '<body style="margin:0;padding:0;background:#f5f7fb">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f5f7fb">'
        '<tr><td align="center" style="padding:28px 12px">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px">'
        '<tr><td style="background:#ffffff;border-radius:12px;padding:28px 30px;'
        'font:15px/1.6 -apple-system,Segoe UI,Arial,sans-serif;color:#243044">'
        f"{body_html}{action}</td></tr><tr><td>{foot}</td></tr></table></td></tr></table></body></html>"
    )


@dataclass(frozen=True, slots=True)
class Context:
    form: sqlite3.Row
    submission: sqlite3.Row
    definition: Definition
    answers: dict[str, object]
    values: dict[str, str]
    sender: Sender
    business: Business


def context(conn: sqlite3.Connection, submission_id: str, *, own_sender: bool = True) -> Context | None:
    """Everything an email about this submission needs; None if it's been deleted. Behind
    StudioHub (`own_sender=False`) the hub's sending setup supplies the from address."""
    submission = conn.execute("SELECT * FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if submission is None:
        return None
    form = forms.get_row(conn, submission["form_id"])
    definition = forms.version(conn, form["id"], submission["version"])
    answers = json.loads(submission["answers"])
    sender = settings_repo.get_group(conn, "sender", Sender)
    business = settings_repo.get_group(conn, "business", Business)
    if own_sender and not sender.from_email:
        raise CantSend("Add the address emails come from in Settings → Sending email.")
    values = {key: display(value) for key, value in answers.items()}
    values.update(
        name=submission["name"] or "there",
        email=submission["email"],
        form=definition.title,
        business=business.name,
    )
    return Context(form, submission, definition, answers, values, sender, business)


def notification(ctx: Context, to: str, base_url: str) -> Message:
    settings = load_settings(ctx.form["settings"]).notifications
    table = answers_for(ctx.definition, ctx.answers)
    who = ctx.submission["name"] or ctx.submission["email"] or "Someone"
    heading = (
        f'<h1 style="margin:0 0 6px;font-size:20px">{html.escape(ctx.definition.title)}</h1>'
        f'<p style="margin:0 0 16px;color:#6f7d93">{html.escape(who)} sent the form.</p>'
    )
    link = f"{base_url}/forms/{ctx.form['id']}/submissions?open={ctx.submission['id']}"
    reply_to = ctx.submission["email"] or ""
    text = f"{ctx.definition.title}\n{who} sent the form.\n\n{table.text()}\n\nOpen in Forms: {link}\n"
    return Message(
        to=to,
        from_name=ctx.sender.from_name or "Forms",
        from_email=str(ctx.sender.from_email or ""),
        reply_to=reply_to,
        subject=fill_line(settings.subject, ctx.values) or "New answer",
        html=layout(heading + table.html(), "Sent by Forms", ("Open in Forms", link)),
        text=text + (f"\nReply to this email to answer {reply_to}.\n" if reply_to else ""),
    )


def autoreply(ctx: Context) -> Message:
    settings = load_settings(ctx.form["settings"]).autoreply
    table = answers_for(ctx.definition, ctx.answers)
    body_html, body_text = fill(settings.body, ctx.values, table)
    if settings.include_answers and "{{answers}}" not in settings.body.replace(" ", ""):
        body_html += '<h2 style="margin:24px 0 4px;font-size:15px">Your answers</h2>' + table.html()
        body_text += "\n\nYour answers\n\n" + table.text()
    return Message(
        to=ctx.submission["email"],
        from_name=ctx.sender.from_name or ctx.business.name or "Forms",
        from_email=str(ctx.sender.from_email or ""),
        reply_to=str(ctx.sender.reply_to or ""),
        subject=fill_line(settings.subject, ctx.values) or "Thanks",
        html=layout(body_html, ctx.business.name),
        text=body_text + "\n",
    )


def test_message(sender: Sender, business: Business, to: str) -> Message:
    if not sender.from_email:
        raise CantSend("Add the address emails come from first.")
    body = (
        '<h1 style="margin:0 0 8px;font-size:20px">Forms can send email</h1>'
        "<p>This test came through, so notifications and auto-replies will too.</p>"
    )
    return Message(
        to=to,
        from_name=sender.from_name or business.name or "Forms",
        from_email=str(sender.from_email),
        reply_to=str(sender.reply_to or ""),
        subject="Forms test email",
        html=layout(body, business.name),
        text=(
            "Forms can send email.\n\nThis test came through, so notifications and auto-replies will too.\n"
        ),
    )
