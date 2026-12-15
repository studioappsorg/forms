"""A form's own settings: who's told about new answers, and the reply visitors get.

Stored as JSON in `forms.settings`. Unlike the definition they aren't versioned: a change
applies to the next answer straight away, without publishing.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field

MERGE_HELP = (
    "{{name}}, {{email}}, {{form}} (its title), {{business}}, {{answers}} (every answer), "
    "or any field's key, like {{phone}}"
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Notifications(_Model):
    """An email to you (or your team) for every new answer."""

    enabled: bool = True
    to: Annotated[list[EmailStr], Field(max_length=10)] = Field(default_factory=list)
    subject: Annotated[str, Field(min_length=1, max_length=200)] = "New answer: {{form}}"


class AutoReply(_Model):
    """An email back to the person who sent the form (needs a field marked as their email)."""

    enabled: bool = False
    subject: Annotated[str, Field(min_length=1, max_length=200)] = "Thanks, we've got your message"
    body: Annotated[str, Field(min_length=1, max_length=10_000)] = (
        "Hi {{name}},\n\nThanks for getting in touch. We'll get back to you within one business day.\n\n"
        "{{business}}"
    )
    include_answers: bool = Field(default=True, description="Add a copy of their answers below the message")


class Spam(_Model):
    """Every form has the quiet checks (honeypot, timing, rate limits). This adds a challenge."""

    challenge: Literal["none", "proof_of_work", "captcha"] = Field(
        default="none",
        description="proof_of_work: the browser solves a puzzle in the background (needs JavaScript). "
        "captcha: Turnstile or hCaptcha, as set up in Settings.",
    )


class Privacy(_Model):
    retention_days: Annotated[int, Field(ge=1, le=36500)] | None = Field(
        default=None, description="Delete answers this many days after they're sent. None: keep them."
    )


class Limits(_Model):
    """Stop taking answers on a date, or after a number of them (whichever comes first)."""

    close_at: AwareDatetime | None = Field(default=None, description="When the form stops taking answers")
    max_submissions: Annotated[int, Field(ge=1, le=1_000_000)] | None = Field(
        default=None, description="Stop after this many answers (spam doesn't count)"
    )
    closed_message: Annotated[str, Field(max_length=1000)] = Field(
        default="", description="Shown once the form has closed. Empty: a standard message."
    )


class ToCampaign(_Model):
    """Add people who tick a consent box to a Campaign list."""

    enabled: bool = False
    list_id: Annotated[str, Field(max_length=40)] = ""
    list_name: Annotated[str, Field(max_length=200)] = ""
    consent_field: Annotated[str, Field(max_length=40)] = Field(
        default="", description="The consent field whose tick means they agreed to emails"
    )
    covered_by: Annotated[str, Field(max_length=100)] = Field(
        default="", description="A StudioHub automation that does the same job, if the hub said so"
    )


class ToLedger(_Model):
    """Create a task in Ledger for each answer, e.g. to write a quote."""

    enabled: bool = False
    title: Annotated[str, Field(min_length=1, max_length=200)] = "Write a quote for {{name}}"


class Webhook(_Model):
    url: Annotated[str, Field(min_length=8, max_length=2000, pattern=r"^https?://\S+$")]
    secret: Annotated[str, Field(min_length=16, max_length=100)]
    """Signs each delivery (X-Forms-Signature), so the receiver can check it came from here."""
    enabled: bool = True


class Routing(_Model):
    campaign: ToCampaign = Field(default_factory=ToCampaign)
    ledger: ToLedger = Field(default_factory=ToLedger)
    webhooks: Annotated[list[Webhook], Field(max_length=5)] = Field(default_factory=list)


class FormSettings(_Model):
    notifications: Notifications = Field(default_factory=Notifications)
    autoreply: AutoReply = Field(default_factory=AutoReply)
    spam: Spam = Field(default_factory=Spam)
    privacy: Privacy = Field(default_factory=Privacy)
    limits: Limits = Field(default_factory=Limits)
    routing: Routing = Field(default_factory=Routing)


def load(raw: str) -> FormSettings:
    return FormSettings.model_validate_json(raw or "{}")


def merged(current: FormSettings, change: dict[str, Any]) -> FormSettings:
    """`current` with the groups in `change` updated field by field."""
    data = current.model_dump(mode="json")
    for group, values in change.items():
        if isinstance(values, dict) and isinstance(data.get(group), dict):
            data[group] = {**data[group], **values}
        else:
            data[group] = values
    return FormSettings.model_validate(data)
