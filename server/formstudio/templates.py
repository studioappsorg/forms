"""Starter templates for new forms: ready-made forms to change to suit."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .definition import Definition, starter

Spec = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Template:
    id: str
    name: str
    description: str
    build: Callable[[str], Definition]


def _form(title: str, intro: str, fields: list[Spec], **extra: Any) -> Definition:
    return Definition.model_validate({"title": title, "intro": intro, "fields": fields, **extra})


def _enquiry(title: str) -> Definition:
    return _form(
        title,
        "Tell us what you're after and we'll get back to you within one business day.",
        [
            {"key": "name", "type": "short_text", "label": "Your name", "required": True, "contact": "name"},
            {
                "key": "email",
                "type": "email",
                "label": "Email",
                "required": True,
                "contact": "email",
                "width": "half",
            },
            {"key": "phone", "type": "phone", "label": "Phone", "width": "half", "contact": "phone"},
            {
                "key": "topic",
                "type": "single_choice",
                "label": "What's it about?",
                "options": ["Our products", "Our services", "A booking", "Something else"],
                "required": True,
            },
            {"key": "message", "type": "long_text", "label": "Your message", "required": True},
            {
                "key": "newsletter",
                "type": "consent",
                "text": "Send me the occasional newsletter. I can unsubscribe at any time.",
            },
            {
                "key": "source",
                "type": "hidden",
                "label": "Came from",
                "default": "website",
                "contact": "source",
            },
        ],
    )


def _quote(title: str) -> Definition:
    return _form(
        title,
        "A few questions about the job, so we can give you an accurate quote.",
        [
            {"key": "step_you", "type": "page_break", "label": "About you"},
            {"key": "name", "type": "short_text", "label": "Your name", "required": True, "contact": "name"},
            {
                "key": "company",
                "type": "short_text",
                "label": "Business name",
                "help": "If it's for a business",
                "contact": "company",
            },
            {
                "key": "email",
                "type": "email",
                "label": "Email",
                "required": True,
                "contact": "email",
                "width": "half",
            },
            {"key": "phone", "type": "phone", "label": "Phone", "width": "half", "contact": "phone"},
            {"key": "step_job", "type": "page_break", "label": "The job"},
            {
                "key": "service",
                "type": "single_choice",
                "label": "What do you need?",
                "options": ["A new project", "Repairs or changes", "Ongoing work", "Not sure yet"],
                "required": True,
            },
            {"key": "details", "type": "long_text", "label": "Tell us about it", "required": True},
            {
                "key": "budget",
                "type": "single_choice",
                "label": "Budget",
                "display": "dropdown",
                "options": [
                    "Under $1,000",
                    "$1,000 to $5,000",
                    "$5,000 to $20,000",
                    "Over $20,000",
                    "Not sure",
                ],
                "width": "half",
            },
            {"key": "wanted_by", "type": "date", "label": "Wanted by", "width": "half"},
            {
                "key": "attachments",
                "type": "file",
                "label": "Photos or plans",
                "help": "Optional. Anything that helps us understand the job.",
                "max_files": 3,
            },
            {"key": "step_last", "type": "page_break", "label": "Last thing"},
            {
                "key": "heard",
                "type": "single_choice",
                "label": "How did you hear about us?",
                "options": ["Search engine", "Social media", "A friend", "Other"],
            },
            {
                "key": "heard_other",
                "type": "short_text",
                "label": "Where did you hear about us?",
                "show_if": {"field": "heard", "value": "Other"},
            },
            {
                "key": "contact_ok",
                "type": "consent",
                "text": "You can contact me about this quote.",
                "required": True,
            },
        ],
        submit_label="Request a quote",
    )


def _rsvp(title: str) -> Definition:
    return _form(
        title,
        "Please let us know if you can make it.",
        [
            {"key": "name", "type": "short_text", "label": "Your name", "required": True, "contact": "name"},
            {"key": "email", "type": "email", "label": "Email", "required": True, "contact": "email"},
            {"key": "attending", "type": "yes_no", "label": "Can you come?", "required": True},
            {
                "key": "guests",
                "type": "number",
                "label": "How many of you, including you?",
                "min": 1,
                "max": 10,
                "step": 1,
                "required": True,
                "show_if": {"field": "attending", "value": "Yes"},
            },
            {
                "key": "dietary",
                "type": "long_text",
                "label": "Any dietary needs?",
                "show_if": {"field": "attending", "value": "Yes"},
            },
            {"key": "note", "type": "long_text", "label": "A note for us (optional)"},
        ],
        submit_label="Send my reply",
    )


def _feedback(title: str) -> Definition:
    return _form(
        title,
        "Thanks for taking a minute to tell us how we did.",
        [
            {
                "key": "rating",
                "type": "single_choice",
                "label": "How did we do?",
                "options": ["Excellent", "Good", "OK", "Not great"],
                "required": True,
            },
            {"key": "good", "type": "long_text", "label": "What did we do well?"},
            {"key": "better", "type": "long_text", "label": "What could we do better?"},
            {"key": "recommend", "type": "yes_no", "label": "Would you recommend us to a friend?"},
            {"key": "reply", "type": "consent", "text": "I'd like a reply about my feedback."},
            {
                "key": "email",
                "type": "email",
                "label": "Your email",
                "contact": "email",
                "required": True,
                "show_if": {"field": "reply", "value": "yes"},
            },
        ],
    )


TEMPLATES: dict[str, Template] = {
    t.id: t
    for t in (
        Template(
            "contact", "Contact form", "Name, email, phone and a message.", lambda title: starter(title)
        ),
        Template(
            "enquiry", "Enquiry", "What it's about, a message, and an optional newsletter tick box.", _enquiry
        ),
        Template(
            "quote",
            "Quote request",
            "Three steps: about you, the job (with photos or plans), and a last check.",
            _quote,
        ),
        Template("rsvp", "Event RSVP", "Can you come, how many, and any dietary needs.", _rsvp),
        Template("feedback", "Feedback", "A rating, what went well, what could be better.", _feedback),
        Template("blank", "Blank", "Add your own fields.", lambda title: starter(title, "blank")),
    )
}


def build(template_id: str, title: str) -> Definition:
    return TEMPLATES[template_id].build(title)
