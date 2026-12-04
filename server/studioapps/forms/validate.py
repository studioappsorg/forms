"""Checking what a visitor sent against the form version they saw.

Returns the cleaned answers and a problem for each field that needs fixing. The same
rules run for the hosted page, the embed and the API, so a submission is never stored
in a shape the form didn't ask for. Keys that aren't fields are ignored.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from email_validator import EmailNotValidError, validate_email

from .definition import Definition, FormField, shown

SHORT_LIMIT = 500
LONG_LIMIT = 10_000
_PHONE = re.compile(r"^\+?[0-9 ()./-]{6,30}(?:\s*(?:x|ext\.?)\s*[0-9]{1,6})?$", re.IGNORECASE)

Answer = str | float | int | bool | list[str] | None
Sent = Mapping[str, Sequence[str]]


@dataclass(frozen=True, slots=True)
class Upload:
    """A file someone attached, before it's saved."""

    name: str
    size: int
    content_type: str


Uploads = Mapping[str, Sequence[Upload]]


@dataclass(slots=True)
class Checked:
    answers: dict[str, Answer] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def _one(sent: Sent, key: str) -> str:
    values = sent.get(key) or []
    return values[0].strip() if values else ""


def _required(f: FormField) -> str:
    if f.type in ("single_choice", "yes_no"):
        return "Choose an answer."
    if f.type == "multiple_choice":
        return "Choose at least one."
    if f.type == "consent":
        return "Tick this to continue."
    return "This needs an answer."


def _number(f: FormField, raw: str) -> tuple[Answer, str]:
    try:
        value = float(raw.replace(",", ""))
    except ValueError:
        return None, "Enter a number."
    if not math.isfinite(value):
        return None, "Enter a number."
    if f.min is not None and value < f.min:
        return None, f"Enter {_fmt(f.min)} or more."
    if f.max is not None and value > f.max:
        return None, f"Enter {_fmt(f.max)} or less."
    if f.step:
        steps = (value - (f.min or 0)) / f.step
        if abs(steps - round(steps)) > 1e-9:
            return None, "Enter a whole number." if f.step == 1 else f"Use steps of {_fmt(f.step)}."
    return (int(value) if value.is_integer() else value), ""


def _fmt(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def _day(value: date) -> str:
    return f"{value.day} {value.strftime('%B %Y')}"


def _date(f: FormField, raw: str) -> tuple[Answer, str]:
    try:
        value = date.fromisoformat(raw)
    except ValueError:
        return None, "Enter a date."
    if f.min_date and value < f.min_date:
        return None, f"Choose {_day(f.min_date)} or later."
    if f.max_date and value > f.max_date:
        return None, f"Choose {_day(f.max_date)} or earlier."
    return value.isoformat(), ""


def check_field(f: FormField, sent: Sent) -> tuple[Answer, str]:
    """One field's answer and its problem ("" when fine). Empty answers are None."""
    kind = f.type
    if kind == "multiple_choice":
        chosen = [v.strip() for v in sent.get(f.key) or [] if v.strip()]
        unknown = [v for v in chosen if v not in f.options]
        if unknown:
            return None, "Choose from the options shown."
        ordered = [o for o in f.options if o in chosen]
        if not ordered:
            return None, _required(f) if f.required else ""
        return ordered, ""
    if kind == "consent":
        ticked = _one(sent, f.key).lower() in ("yes", "on", "true", "1")
        if f.required and not ticked:
            return False, _required(f)
        return ticked, ""
    if kind == "hidden":
        return (_one(sent, f.key)[:SHORT_LIMIT] or f.default or None), ""

    raw = _one(sent, f.key)
    if not raw:
        return None, _required(f) if f.required else ""
    if kind in ("short_text", "long_text"):
        limit = f.max_length or (LONG_LIMIT if kind == "long_text" else SHORT_LIMIT)
        if len(raw) > limit:
            return None, f"Use {limit:,} characters or fewer."
        return raw, ""
    if kind == "email":
        try:
            return validate_email(raw, check_deliverability=False).normalized.lower(), ""
        except EmailNotValidError:
            return None, "Enter an email address like name@example.com."
    if kind == "phone":
        digits = sum(c.isdigit() for c in raw)
        if not _PHONE.match(raw) or digits < 6:
            return None, "Enter a phone number."
        return raw, ""
    if kind == "number":
        return _number(f, raw)
    if kind == "date":
        return _date(f, raw)
    if kind == "single_choice":
        return (raw, "") if raw in f.options else (None, "Choose from the options shown.")
    if kind == "yes_no":
        answer = {"yes": "Yes", "no": "No"}.get(raw.lower())
        return (answer, "") if answer else (None, "Choose yes or no.")
    return None, ""


def check_files(f: FormField, files: Sequence[Upload]) -> tuple[Answer, str]:
    files = [u for u in files if u.name]
    if not files:
        return None, ("Attach a file." if f.required else "")
    if len(files) > f.max_files:
        return None, f"Attach up to {f.max_files} file{'s' if f.max_files > 1 else ''}."
    allowed = f.extensions()
    for upload in files:
        extension = "." + upload.name.rpartition(".")[2].lower() if "." in upload.name else ""
        if allowed and extension not in allowed:
            return None, f"{upload.name} isn't a kind of file this form takes ({', '.join(allowed)})."
        if upload.size > f.max_size_mb * 1024 * 1024:
            return None, f"{upload.name} is bigger than {f.max_size_mb} MB."
        if upload.size == 0:
            return None, f"{upload.name} is empty."
    return [u.name for u in files], ""


def check(definition: Definition, sent: Sent, uploads: Uploads | None = None) -> Checked:
    """Questions hidden by an earlier answer aren't checked, and their answers aren't kept."""
    result = Checked()
    for f in definition.inputs():
        if not shown(f, result.answers, definition):
            result.answers[f.key] = None
            continue
        if f.type == "file":
            answer, problem = check_files(f, (uploads or {}).get(f.key, []))
        else:
            answer, problem = check_field(f, sent)
        if problem:
            result.errors[f.key] = problem
        result.answers[f.key] = answer
    return result


def contact_details(definition: Definition, answers: Mapping[str, Answer]) -> dict[str, str]:
    """The contact's details from fields marked as them (name, email, phone…)."""
    out: dict[str, str] = {}
    for f in definition.inputs():
        value = answers.get(f.key)
        if f.contact and value not in (None, "", []):
            out[f.contact] = ", ".join(value) if isinstance(value, list) else str(value)
    if "name" not in out and ("first_name" in out or "last_name" in out):
        out["name"] = " ".join(p for p in (out.get("first_name", ""), out.get("last_name", "")) if p)
    return out


def display(value: Any) -> str:
    """An answer as one line of text, for lists, emails and exports."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(str(v.get("name", "")) if isinstance(v, dict) else str(v) for v in value)
    return str(value)
