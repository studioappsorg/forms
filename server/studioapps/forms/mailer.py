"""Building email messages."""

from __future__ import annotations

from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

TIMEOUT_SECONDS = 20


@dataclass(frozen=True, slots=True)
class Message:
    to: str
    from_name: str
    from_email: str
    reply_to: str
    subject: str
    html: str
    text: str


def build(message: Message) -> EmailMessage:
    email = EmailMessage()
    email["From"] = formataddr((message.from_name, message.from_email))
    email["To"] = message.to
    email["Subject"] = message.subject
    if message.reply_to:
        email["Reply-To"] = message.reply_to
    domain = message.from_email.rpartition("@")[2] or None
    email["Message-ID"] = make_msgid(domain=domain)
    email["Auto-Submitted"] = "auto-generated"  # stops out-of-office replies looping back
    email.set_content(message.text)
    email.add_alternative(message.html, subtype="html")
    return email
