"""Install-wide settings, stored as one JSON value per group."""

from __future__ import annotations

import json
import secrets
import sqlite3
from typing import Any, Literal
from zoneinfo import available_timezones

from pydantic import BaseModel, EmailStr, Field, field_validator

from ..db import now


class Business(BaseModel):
    name: str = Field(default="", max_length=200, description="Shown on hosted form pages and in emails")
    time_zone: str = Field(default="Australia/Perth", max_length=64, description="IANA time zone for dates")

    @field_validator("time_zone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        if value not in available_timezones():
            raise ValueError(f"Unknown time zone {value!r}: use a name like Australia/Perth")
        return value


class Sender(BaseModel):
    """Who FormStudio's emails come from: notifications to you, and replies to visitors."""

    from_name: str = Field(default="", max_length=200)
    from_email: EmailStr | None = None
    reply_to: EmailStr | None = Field(default=None, description="For replies to visitors' auto-replies")


ProviderName = Literal["", "postmark", "mailgun", "smtp2go", "authsmtp", "smtp"]
PROVIDER_LABELS: dict[str, str] = {
    "postmark": "Postmark",
    "mailgun": "Mailgun",
    "smtp2go": "SMTP2GO",
    "authsmtp": "AuthSMTP",
    "smtp": "SMTP server",
}


class ProviderChoice(BaseModel):
    active: ProviderName = ""


class PostmarkSettings(BaseModel):
    server_token: str = Field(default="", max_length=200)
    message_stream: str = Field(
        default="outbound",
        max_length=100,
        description="A Transactional stream's ID (Postmark's default: outbound)",
    )

    @property
    def configured(self) -> bool:
        return bool(self.server_token and self.message_stream)


class MailgunSettings(BaseModel):
    api_key: str = Field(default="", max_length=200)
    domain: str = Field(default="", max_length=253, examples=["mg.yourbakery.com.au"])
    region: Literal["us", "eu"] = "us"

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.domain)


class Smtp2goSettings(BaseModel):
    api_key: str = Field(default="", max_length=200)

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


class RelaySettings(BaseModel):
    """An SMTP server: AuthSMTP, your email host's, or Mailpit while testing."""

    host: str = Field(default="", max_length=255)
    port: int = Field(default=587, ge=1, le=65535)
    username: str = Field(default="", max_length=255)
    password: str = Field(default="", max_length=1000)
    security: str = Field(default="starttls", pattern="^(starttls|tls|none)$")

    @property
    def configured(self) -> bool:
        return bool(self.host)


class CaptchaSettings(BaseModel):
    """Cloudflare Turnstile or hCaptcha, for forms that choose a captcha. Both load a script
    from that company when the form is shown, so they're off unless you set one up."""

    provider: Literal["", "turnstile", "hcaptcha"] = ""
    site_key: str = Field(default="", max_length=200)
    secret: str = Field(default="", max_length=200)

    @property
    def configured(self) -> bool:
        return bool(self.provider and self.site_key and self.secret)


class StudioApp(BaseModel):
    """Another Studio app this install passes answers on to."""

    url: str = Field(
        default="", max_length=500, description="Its address, e.g. https://mail.yourbusiness.com"
    )
    api_key: str = Field(default="", max_length=200)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if value and not (value.startswith("https://") or value.startswith("http://")):
            raise ValueError("Use the full address, starting with https://")
        return value

    @property
    def configured(self) -> bool:
        return bool(self.url and self.api_key)


class MailStudioSettings(StudioApp):
    pass


class LedgerStudioSettings(StudioApp):
    pass


class Storage(BaseModel):
    uploads_limit_mb: int = Field(
        default=2048,
        ge=10,
        le=1_000_000,
        description="Files attached to answers stop being accepted past this",
    )


GROUPS: dict[str, type[BaseModel]] = {
    "business": Business,
    "sender": Sender,
    "provider": ProviderChoice,
    "postmark": PostmarkSettings,
    "mailgun": MailgunSettings,
    "smtp2go": Smtp2goSettings,
    "relay": RelaySettings,
    "captcha": CaptchaSettings,
    "storage": Storage,
    "mailstudio": MailStudioSettings,
    "ledgerstudio": LedgerStudioSettings,
}

# Fields never sent back to the browser; it's told only whether each one is set.
SECRETS: dict[str, tuple[str, ...]] = {
    "postmark": ("server_token",),
    "mailgun": ("api_key",),
    "smtp2go": ("api_key",),
    "relay": ("password",),
    "captcha": ("secret",),
    "mailstudio": ("api_key",),
    "ledgerstudio": ("api_key",),
}


def get_group[M: BaseModel](conn: sqlite3.Connection, key: str, model: type[M]) -> M:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return model.model_validate(json.loads(row["value"])) if row else model()


def put_group(conn: sqlite3.Connection, key: str, value: BaseModel) -> None:
    _put(conn, key, value.model_dump(mode="json"))


def _put(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, json.dumps(value), now()),
    )


def get_value(conn: sqlite3.Connection, key: str) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def put_value(conn: sqlite3.Connection, key: str, value: Any) -> None:
    _put(conn, key, value)


def secret_key(conn: sqlite3.Connection) -> bytes:
    """The install's signing secret, created on first use."""
    row = conn.execute("SELECT value FROM settings WHERE key = 'secret_key'").fetchone()
    if row:
        return bytes.fromhex(json.loads(row["value"]))
    value = secrets.token_hex(32)
    conn.execute(
        "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES ('secret_key', ?, ?)",
        (json.dumps(value), now()),
    )
    row = conn.execute("SELECT value FROM settings WHERE key = 'secret_key'").fetchone()
    return bytes.fromhex(json.loads(row["value"]))
