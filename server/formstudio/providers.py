"""Sending providers: how a finished email leaves the building.

A provider reports one of three outcomes for each message:

    SENT    the provider accepted it
    RETRY   a temporary problem (rate limit, network, 4xx); safe to try again later
    FAILED  rejected for good (bad address, 5xx); never retried

Owners choose one in Settings: Postmark, Mailgun or SMTP2GO (`esp.py`), or an SMTP
server such as AuthSMTP or their email host's. The same choice and the same
connection details as MailStudio, so one account can serve both apps.
"""

from __future__ import annotations

import contextlib
import enum
import smtplib
import sqlite3
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from .mailer import TIMEOUT_SECONDS
from .repositories.settings import (
    MailgunSettings,
    PostmarkSettings,
    ProviderChoice,
    RelaySettings,
    Smtp2goSettings,
    get_group,
)


class Outcome(enum.Enum):
    SENT = "sent"
    RETRY = "retry"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Result:
    outcome: Outcome
    message_id: str | None = None
    error: str | None = None


class Provider(Protocol):
    def send(self, message: EmailMessage) -> Result: ...

    def close(self) -> None: ...


class ProviderUnavailable(Exception):
    """No provider is set up, or it refuses every message until something is fixed."""


def configured_provider(conn: sqlite3.Connection) -> Provider:
    """The provider chosen in Settings."""
    # Imported here: esp builds on this module.
    from .esp import MailgunProvider, PostmarkProvider, Smtp2goProvider

    active = get_group(conn, "provider", ProviderChoice).active
    if active == "postmark":
        return PostmarkProvider(get_group(conn, "postmark", PostmarkSettings))
    if active == "mailgun":
        return MailgunProvider(get_group(conn, "mailgun", MailgunSettings))
    if active == "smtp2go":
        return Smtp2goProvider(get_group(conn, "smtp2go", Smtp2goSettings))
    if active in ("authsmtp", "smtp"):
        return SmtpProvider(get_group(conn, "relay", RelaySettings))
    raise ProviderUnavailable("No email service is connected. Choose one in Settings → Sending email.")


class SmtpProvider:
    """Keeps one connection open and reconnects when it drops."""

    def __init__(self, config: RelaySettings) -> None:
        if not config.host:
            raise ProviderUnavailable("The SMTP server isn't set up. Add its details in Settings.")
        self.config = config
        self._client: smtplib.SMTP | None = None

    def _connect(self) -> smtplib.SMTP:
        c = self.config
        if c.security == "tls":
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                c.host, c.port, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context()
            )
        else:
            client = smtplib.SMTP(c.host, c.port, timeout=TIMEOUT_SECONDS)
            if c.security == "starttls":
                client.starttls(context=ssl.create_default_context())
        if c.username:
            client.login(c.username, c.password)
        return client

    def send(self, message: EmailMessage) -> Result:
        try:
            if self._client is None:
                self._client = self._connect()
            self._client.send_message(message)
            return Result(Outcome.SENT, message_id=str(message["Message-ID"] or "").strip("<>") or None)
        except smtplib.SMTPRecipientsRefused as exc:
            codes = [code for code, _ in exc.recipients.values()]
            outcome = Outcome.RETRY if all(400 <= c < 500 for c in codes) else Outcome.FAILED
            return Result(outcome, error=f"Recipient refused: {exc.recipients}")
        except smtplib.SMTPSenderRefused as exc:
            self.close()
            if exc.smtp_code >= 500:  # every message would be refused the same way
                raise ProviderUnavailable(
                    f"The SMTP server won't send from {exc.sender!r}. Check the sender address is "
                    f"allowed on the account. ({exc.smtp_code} {exc.smtp_error!r})"
                ) from exc
            return Result(Outcome.RETRY, error=f"Sender refused for now: {exc.smtp_code} {exc.smtp_error!r}")
        except smtplib.SMTPAuthenticationError as exc:
            self.close()
            raise ProviderUnavailable(
                f"The SMTP server refused the username or password ({exc.smtp_code})."
            ) from exc
        except smtplib.SMTPResponseException as exc:
            self.close()
            outcome = Outcome.RETRY if 400 <= exc.smtp_code < 500 else Outcome.FAILED
            return Result(outcome, error=f"{exc.smtp_code} {exc.smtp_error!r}")
        except (OSError, smtplib.SMTPException) as exc:
            self.close()
            return Result(Outcome.RETRY, error=f"{type(exc).__name__}: {exc}")

    def close(self) -> None:
        if self._client is not None:
            with contextlib.suppress(OSError, smtplib.SMTPException):
                self._client.quit()
            self._client = None


def check_smtp(config: RelaySettings) -> str:
    """Connect and log in, without sending anything."""
    provider = SmtpProvider(config)
    try:
        provider._client = provider._connect()
    except smtplib.SMTPAuthenticationError as exc:
        raise ProviderUnavailable(f"The server refused the username or password ({exc.smtp_code}).") from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise ProviderUnavailable(f"Couldn't connect to {config.host}:{config.port}: {exc}") from exc
    finally:
        provider.close()
    return f"Connected to {config.host}."
