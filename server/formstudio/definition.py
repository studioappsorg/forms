"""A form's definition: its title, fields and what happens after it's sent.

The builder edits a draft definition; publishing freezes a copy as a version, and every
submission records the version it was made against. Definitions are JSON documents
validated by these models, so the API, the builder and imports apply the same rules.

Field keys (`name`, `email`, `budget`) are the names answers are stored under. They're
unique within a form and kept when a field is renamed, so old answers stay attached.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_FIELDS = 200
MAX_OPTIONS = 100

InputType = Literal[
    "short_text",
    "long_text",
    "email",
    "phone",
    "number",
    "date",
    "single_choice",
    "multiple_choice",
    "yes_no",
    "consent",
    "hidden",
    "file",
]
LayoutType = Literal["heading", "paragraph", "divider", "page_break"]
FieldType = InputType | LayoutType

INPUT_TYPES: tuple[str, ...] = InputType.__args__  # type: ignore[attr-defined]
LAYOUT_TYPES: tuple[str, ...] = LayoutType.__args__  # type: ignore[attr-defined]

# What a field's answer can be copied to when the form passes details on to other apps.
ContactRole = Literal["", "name", "first_name", "last_name", "email", "phone", "company", "source"]
CONTACT_TYPES: dict[str, tuple[str, ...]] = {
    "name": ("short_text", "hidden"),
    "first_name": ("short_text", "hidden"),
    "last_name": ("short_text", "hidden"),
    "email": ("email", "hidden"),
    "phone": ("phone", "short_text", "hidden"),
    "company": ("short_text", "hidden"),
    "source": ("hidden", "short_text", "single_choice"),
}

# Kinds of file a file field accepts, as extensions (checked on the server) and MIME types.
FILE_KINDS: dict[str, tuple[str, ...]] = {
    "images": (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif"),
    "pdf": (".pdf",),
    "documents": (
        ".pdf",
        ".doc",
        ".docx",
        ".odt",
        ".rtf",
        ".txt",
        ".xls",
        ".xlsx",
        ".ods",
        ".csv",
        ".ppt",
        ".pptx",
    ),
    "any": (),
}

FileKind = Literal["images", "pdf", "documents", "any"]
DEFAULT_ACCEPT: tuple[FileKind, ...] = ("images", "pdf", "documents")

Text = Annotated[str, Field(max_length=300)]
LongText = Annotated[str, Field(max_length=5000)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Condition(_Model):
    """Show this only when an earlier question was answered a particular way."""

    field: str = Field(description="The earlier field's key")
    value: Annotated[str, Field(max_length=200)] = Field(
        description="The answer that shows it: an option, Yes or No, or (for a tick box) yes"
    )


class FormField(_Model):
    """One field or layout block. Settings that don't apply to its type are ignored."""

    key: str = Field(description="Answers are stored under this name: lower-case letters, digits, _")
    type: FieldType
    label: Text = ""
    help: Annotated[str, Field(max_length=1000)] = Field(default="", description="Shown under the label")
    placeholder: Text = ""
    required: bool = False
    width: Literal["full", "half"] = Field(default="full", description="Half-width fields sit side by side")

    max_length: Annotated[int, Field(ge=1, le=10000)] | None = None
    min: float | None = Field(default=None, description="Number fields: the smallest allowed")
    max: float | None = Field(default=None, description="Number fields: the largest allowed")
    step: Annotated[float, Field(gt=0)] | None = None
    min_date: date | None = None
    max_date: date | None = None
    options: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list)
    display: Literal["radio", "dropdown"] = Field(
        default="radio", description="Single choice: buttons or a list"
    )
    text: LongText = Field(default="", description="Paragraph and consent wording, in Markdown")
    default: Text = Field(
        default="", description="Hidden fields: the value sent when the page address has none"
    )
    contact: ContactRole = Field(default="", description="Pass this answer on as the contact's name, email…")
    accept: list[FileKind] = Field(
        default_factory=lambda: list(DEFAULT_ACCEPT), description="File fields: what can be attached"
    )
    max_files: Annotated[int, Field(ge=1, le=5)] = 1
    max_size_mb: Annotated[int, Field(ge=1, le=25)] = 10
    show_if: Condition | None = Field(
        default=None, description="Only show this when an earlier answer matches"
    )

    @field_validator("key")
    @classmethod
    def _key(cls, value: str) -> str:
        if not KEY.match(value):
            raise ValueError("Use 1-40 lower-case letters, digits or underscores, starting with a letter")
        if value.startswith("fs_"):
            raise ValueError("Keys starting with fs_ are kept for FormStudio's own use")
        return value

    @model_validator(mode="after")
    def _by_type(self) -> Self:
        kind = self.type
        if kind in ("single_choice", "multiple_choice"):
            if not self.options:
                raise ValueError("Add at least one option")
            if len(self.options) > MAX_OPTIONS:
                raise ValueError(f"At most {MAX_OPTIONS} options")
            if len({o.casefold() for o in self.options}) != len(self.options):
                raise ValueError("Each option must be different")
        if kind == "number" and self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("The smallest number is bigger than the largest")
        if kind == "date" and self.min_date and self.max_date and self.min_date > self.max_date:
            raise ValueError("The earliest date is after the latest")
        if kind == "consent" and not (self.text or self.label):
            raise ValueError("Consent needs the wording people agree to")
        if kind == "heading" and not self.label:
            raise ValueError("A heading needs some words")
        if kind in LAYOUT_TYPES or kind == "hidden":
            self.required = False
        if kind == "file" and not self.accept:
            raise ValueError("Choose at least one kind of file")
        if kind in ("page_break", "hidden") and self.show_if:
            raise ValueError(f"A {kind.replace('_', ' ')} can't be shown conditionally")
        if self.contact and kind not in CONTACT_TYPES[self.contact]:
            raise ValueError(f"A {kind.replace('_', ' ')} field can't be the contact's {self.contact}")
        return self

    @property
    def is_input(self) -> bool:
        return self.type in INPUT_TYPES

    def extensions(self) -> tuple[str, ...]:
        """What a file field accepts; empty means anything."""
        if "any" in self.accept:
            return ()
        return tuple(dict.fromkeys(ext for kind in self.accept for ext in FILE_KINDS[kind]))


class Success(_Model):
    """What people see once the form is sent."""

    kind: Literal["message", "redirect"] = "message"
    message: LongText = "**Thank you.** We've got your message and will be in touch soon."
    redirect_url: Annotated[str, Field(max_length=2000)] = ""

    @model_validator(mode="after")
    def _redirect(self) -> Self:
        if self.kind == "redirect" and not re.match(r"^https?://\S+$", self.redirect_url):
            raise ValueError("Enter the full web address to send people to, starting with https://")
        return self


HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
FONTS = {
    "system": 'Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Arial,sans-serif',
    "serif": 'Georgia,"Iowan Old Style","Times New Roman",serif',
    "rounded": 'ui-rounded,"SF Pro Rounded",Nunito,"Segoe UI",system-ui,sans-serif',
    "mono": 'ui-monospace,"SF Mono",Menlo,Consolas,monospace',
}


class Theme(_Model):
    """How the form looks. Empty colours follow the preset."""

    preset: Literal["light", "dark"] = "light"
    accent: str = Field(default="#4768da", description="Buttons, links and focus rings")
    page: str = Field(default="", description="Behind the form (hosted page only; embeds are see-through)")
    card: str = Field(default="", description="The form's own background")
    text: str = ""
    radius: Annotated[int, Field(ge=0, le=24)] = 10
    font: Literal["system", "serif", "rounded", "mono"] = "system"

    @field_validator("accent", "page", "card", "text")
    @classmethod
    def _colour(cls, value: str) -> str:
        if value and not HEX.match(value):
            raise ValueError("Use a colour like #4768da")
        return value.lower()


class Definition(_Model):
    title: Annotated[str, Field(min_length=1, max_length=200)]
    intro: LongText = Field(default="", description="Shown above the fields, in Markdown")
    fields: list[FormField] = Field(default_factory=list)
    submit_label: Annotated[str, Field(min_length=1, max_length=60)] = "Send"
    success: Success = Field(default_factory=Success)
    theme: Theme = Field(default_factory=Theme)

    @model_validator(mode="after")
    def _fields(self) -> Self:
        if len(self.fields) > MAX_FIELDS:
            raise ValueError(f"At most {MAX_FIELDS} fields")
        seen: dict[str, FormField] = {}
        roles: set[str] = set()
        for field in self.fields:
            if field.key in seen:
                raise ValueError(f"Two fields use the key {field.key!r}; each needs its own")
            if field.show_if:
                source = seen.get(field.show_if.field)
                if source is None:
                    raise ValueError(
                        f"{field.label or field.key!r} depends on {field.show_if.field!r}, "
                        "which needs to be an earlier question"
                    )
                if source.type not in CONDITION_TYPES:
                    raise ValueError(
                        f"Only choices, yes/no and tick boxes can decide what's shown ({source.key!r})"
                    )
            seen[field.key] = field
            if field.contact:
                if field.contact in roles:
                    raise ValueError(f"Only one field can be the contact's {field.contact}")
                roles.add(field.contact)
        return self

    def inputs(self) -> list[FormField]:
        return [f for f in self.fields if f.is_input]

    def steps(self) -> list[list[FormField]]:
        """The fields split into steps at each page break (one step if there are none)."""
        steps: list[list[FormField]] = [[]]
        for f in self.fields:
            if f.type == "page_break":
                if steps[-1]:
                    steps.append([])
                continue
            steps[-1].append(f)
        return [s for s in steps if s] or [[]]

    def has_files(self) -> bool:
        return any(f.type == "file" for f in self.fields)

    def field(self, key: str) -> FormField | None:
        return next((f for f in self.fields if f.key == key), None)


CONDITION_TYPES = ("single_choice", "multiple_choice", "yes_no", "consent")


def shown(field: FormField, answers: Mapping[str, object], definition: Definition) -> bool:
    """Whether a field is shown, given the answers so far (a hidden question's answer counts as empty)."""
    rule = field.show_if
    if rule is None:
        return True
    source = definition.field(rule.field)
    if source is None or not shown(source, answers, definition):
        return False
    value = answers.get(rule.field)
    if isinstance(value, list):
        return rule.value in value
    if isinstance(value, bool):
        return value == (rule.value.lower() in ("yes", "true", "ticked"))
    return value == rule.value


def unique_key(definition: Definition, wanted: str) -> str:
    """`wanted`, or `wanted_2`, `wanted_3`… if a field already uses it."""
    base = re.sub(r"[^a-z0-9_]+", "_", wanted.lower()).strip("_")[:36] or "field"
    if not base[0].isalpha():
        base = f"f_{base}"[:36]
    taken = {f.key for f in definition.fields}
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def starter(title: str, kind: str = "contact") -> Definition:
    """The definition a new form starts with."""
    if kind == "blank":
        return Definition(title=title)
    return Definition(
        title=title,
        intro="Send us a message and we'll get back to you within one business day.",
        fields=[
            FormField(key="name", type="short_text", label="Your name", required=True, contact="name"),
            FormField(key="email", type="email", label="Email", required=True, contact="email", width="half"),
            FormField(key="phone", type="phone", label="Phone", width="half", contact="phone"),
            FormField(key="message", type="long_text", label="How can we help?", required=True),
        ],
    )
