"""Turning a form's definition into HTML.

One renderer for every place a form appears: the builder's preview, the hosted page and
(later) the embed, so what the owner sees is what visitors get. The page is complete
without JavaScript: it posts ordinary form fields, and a submission with problems comes
back as the same page with the answers kept and each problem beside its field.

Everything people typed is escaped; Markdown goes through `markdown.py`, which allows no
raw HTML.
"""

from __future__ import annotations

import html
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from importlib import resources

from . import markdown, spam
from .definition import FONTS, Definition, FormField, Theme

Values = Mapping[str, str | Sequence[str]]


@dataclass(frozen=True, slots=True)
class Page:
    """Where the form posts, and the details around it."""

    action: str = ""
    business: str = ""
    values: Values = field(default_factory=dict)
    errors: Mapping[str, str] = field(default_factory=dict)
    message: str = ""
    """A problem with the whole submission, shown above the fields."""
    preview: bool = False
    """In the builder: nothing can actually be sent."""
    closed: str = ""
    """When set, the form isn't taking answers and this is shown instead of the fields."""
    hidden: Mapping[str, str] = field(default_factory=dict)
    """Extra hidden inputs, such as the timing token."""
    challenge: str = ""
    """"proof_of_work", "turnstile" or "hcaptcha" (see spam.py)."""
    challenge_url: str = ""
    site_key: str = ""
    nonce: str = ""
    """For the page's own script, allowed by its Content-Security-Policy."""
    embed: bool = False
    """Shown inside another website (see embed.js)."""
    target: str = ""
    """Where the form's answer opens: "_top" to leave an embed (for a thank-you page elsewhere)."""


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _value(page: Page, key: str) -> str:
    value = page.values.get(key, "")
    return value if isinstance(value, str) else (value[0] if value else "")


def _values(page: Page, key: str) -> list[str]:
    value = page.values.get(key, [])
    return [value] if isinstance(value, str) else list(value)


def _described(f: FormField, error: str) -> str:
    ids = [i for i, show in ((f"fs-{f.key}-help", bool(f.help)), (f"fs-{f.key}-error", bool(error))) if show]
    out = f' aria-describedby="{" ".join(ids)}"' if ids else ""
    return out + (' aria-invalid="true"' if error else "")


def _label(f: FormField, for_id: str | None = None) -> str:
    required = ' <span class="fs-required" aria-hidden="true">*</span>' if f.required else ""
    target = f' for="{for_id}"' if for_id else ""
    return f'<label class="fs-label"{target}>{esc(f.label or f.key)}{required}</label>'


def _help(f: FormField) -> str:
    return f'<p class="fs-help" id="fs-{f.key}-help">{esc(f.help)}</p>' if f.help else ""


def _error(f: FormField, error: str) -> str:
    return f'<p class="fs-error" id="fs-{f.key}-error">{esc(error)}</p>' if error else ""


def _attrs(**attrs: object) -> str:
    parts = []
    for name, value in attrs.items():
        attr = name.rstrip("_").replace("_", "-")
        if value is True:
            parts.append(f" {attr}")
        elif value not in (None, False, ""):
            parts.append(f' {attr}="{esc(value)}"')
    return "".join(parts)


def _number(value: float | None) -> str | None:
    if value is None:
        return None
    return str(int(value)) if float(value).is_integer() else str(value)


def _input(f: FormField, page: Page, error: str) -> str:
    fid = f"fs-{f.key}"
    common = _attrs(id=fid, name=f.key, required=f.required, placeholder=f.placeholder) + _described(f, error)
    value = _value(page, f.key)
    kind = f.type
    if kind == "long_text":
        return f"<textarea{common}{_attrs(maxlength=f.max_length, rows=5)}>{esc(value)}</textarea>"
    if kind == "single_choice" and f.display == "dropdown":
        options = [f'<option value="">{esc(f.placeholder or "Choose…")}</option>'] + [
            f'<option{_attrs(selected=value == o)} value="{esc(o)}">{esc(o)}</option>' for o in f.options
        ]
        common = _attrs(id=fid, name=f.key, required=f.required) + _described(f, error)
        return f"<select{common}>{''.join(options)}</select>"
    types = {"short_text": "text", "email": "email", "phone": "tel", "number": "number", "date": "date"}
    extra = ""
    if kind == "short_text":
        extra = _attrs(maxlength=f.max_length)
    elif kind == "email":
        extra = _attrs(autocomplete="email", inputmode="email")
    elif kind == "phone":
        extra = _attrs(autocomplete="tel", inputmode="tel")
    elif kind == "number":
        extra = _attrs(
            min=_number(f.min), max=_number(f.max), step=_number(f.step) or "any", inputmode="decimal"
        )
    elif kind == "date":
        extra = _attrs(min=f.min_date, max=f.max_date)
    if f.contact in ("name", "first_name", "last_name"):
        extra += _attrs(
            autocomplete={"name": "name", "first_name": "given-name", "last_name": "family-name"}[f.contact]
        )
    if f.contact == "company":
        extra += _attrs(autocomplete="organization")
    return f'<input type="{types[kind]}"{common}{extra} value="{esc(value)}">'


def _choices(f: FormField, page: Page, error: str) -> str:
    multiple = f.type == "multiple_choice"
    options = ["Yes", "No"] if f.type == "yes_no" else f.options
    chosen = set(_values(page, f.key))
    kind = "checkbox" if multiple else "radio"
    items = []
    for i, option in enumerate(options):
        oid = f"fs-{f.key}-{i}"
        # A required radio group needs `required` on one button; checkboxes are checked on the server.
        required = f.required and not multiple and i == 0
        items.append(
            f'<label class="fs-choice" for="{oid}"><input type="{kind}"'
            f"{_attrs(id=oid, name=f.key, value=option, checked=option in chosen, required=required)}>"
            f"<span>{esc(option)}</span></label>"
        )
    star = ' <span class="fs-required" aria-hidden="true">*</span>' if f.required else ""
    inline = " fs-choices--inline" if f.type == "yes_no" else ""
    return (
        f'<fieldset class="fs-choices{inline}"{_described(f, error)}>'
        f'<legend class="fs-label">{esc(f.label or f.key)}{star}</legend>'
        f'{_help(f)}<div class="fs-options">{"".join(items)}</div>{_error(f, error)}</fieldset>'
    )


def _consent(f: FormField, page: Page, error: str) -> str:
    fid = f"fs-{f.key}"
    words = markdown.to_inline_html(f.text or f.label)
    checked = bool(_value(page, f.key))
    required = ' <span class="fs-required" aria-hidden="true">*</span>' if f.required else ""
    return (
        f'<label class="fs-choice fs-consent" for="{fid}"><input type="checkbox"'
        f"{_attrs(id=fid, name=f.key, value='yes', checked=checked, required=f.required)}"
        f"{_described(f, error)}>"
        f"<span>{words}{required}</span></label>{_help(f)}{_error(f, error)}"
    )


def _condition(f: FormField) -> str:
    """Attributes form.js reads to show the field only when an earlier answer matches."""
    if f.show_if is None:
        return ""
    return _attrs(data_if=f.show_if.field, data_if_value=f.show_if.value)


def _file(f: FormField, page: Page, error: str) -> str:
    fid = f"fs-{f.key}"
    accept = ",".join(f.extensions())
    limits = f"Up to {f.max_files} files" if f.max_files > 1 else "One file"
    note = f"{limits}, {f.max_size_mb} MB each."
    if page.errors and not error:
        note += " If you'd chosen a file, choose it again: files aren't kept when the form comes back."
    return (
        '<input type="file"'
        f"{_attrs(id=fid, name=f.key, required=f.required, multiple=f.max_files > 1, accept=accept)}"
        f"{_described(f, error)}>"
        f'<p class="fs-help fs-help--after">{esc(note)}</p>'
    )


def field_html(f: FormField, page: Page) -> str:
    error = page.errors.get(f.key, "")
    width = " fs-field--half" if f.width == "half" else ""
    cond = _condition(f)
    problem = " has-error" if error else ""
    open_ = f'<div class="fs-field fs-field--{f.type}{width}{problem}" data-key="{f.key}"{cond}>'
    kind = f.type
    if kind == "heading":
        return f'<h2 class="fs-heading" data-key="{f.key}"{cond}>{esc(f.label)}</h2>'
    if kind == "paragraph":
        return f'<div class="fs-text" data-key="{f.key}"{cond}>{markdown.to_html(f.text)}</div>'
    if kind == "divider":
        return f'<hr class="fs-divider" data-key="{f.key}"{cond}>'
    if kind == "page_break":
        return ""  # see _steps
    if kind == "file":
        return f"{open_}{_label(f, f'fs-{f.key}')}{_help(f)}{_file(f, page, error)}{_error(f, error)}</div>"
    if kind == "hidden":
        value = _value(page, f.key) or f.default
        return f'<input type="hidden"{_attrs(name=f.key)} value="{esc(value)}">'
    if kind in ("single_choice", "multiple_choice", "yes_no") and not (
        kind == "single_choice" and f.display == "dropdown"
    ):
        return f"{open_}{_choices(f, page, error)}</div>"
    if kind == "consent":
        return f"{open_}{_consent(f, page, error)}</div>"
    return f"{open_}{_label(f, f'fs-{f.key}')}{_help(f)}{_input(f, page, error)}{_error(f, error)}</div>"


def form_html(definition: Definition, page: Page) -> str:
    """The form itself, without the page around it."""
    head = f'<h1 class="fs-title">{esc(definition.title)}</h1>'
    if definition.intro:
        head += f'<div class="fs-intro">{markdown.to_html(definition.intro)}</div>'
    if page.closed:
        return f'<div class="fs-form">{head}<div class="fs-notice">{esc(page.closed)}</div></div>'
    message = f'<div class="fs-alert" role="alert">{esc(page.message)}</div>' if page.message else ""
    disabled = " disabled" if page.preview else ""
    pow_url = page.challenge_url if page.challenge == "proof_of_work" else ""
    enctype = "multipart/form-data" if definition.has_files() else ""
    steps = _steps(definition)
    if len(steps) == 1:
        body = f'<div class="fs-fields">{"".join(field_html(f, page) for f in steps[0][1])}</div>'
        nav = ""
    else:
        body = (
            '<div class="fs-progress" hidden><div class="fs-progress__bar"><span></span></div>'
            '<p class="fs-progress__text"></p></div>'
        )
        for number, (title, fields) in enumerate(steps, start=1):
            heading = f'<h2 class="fs-step__title">{esc(title)}</h2>' if title else ""
            inner = "".join(field_html(f, page) for f in fields)
            body += (
                f'<section class="fs-step" data-step="{number}" data-title="{esc(title)}">'
                f'{heading}<div class="fs-fields">{inner}</div></section>'
            )
        nav = (
            '<button type="button" class="fs-back" hidden>Back</button>'
            '<button type="button" class="fs-next fs-submit-like" hidden>Next</button>'
        )
    return (
        f'<form class="fs-form" method="post" action="{esc(page.action)}" accept-charset="utf-8"'
        f"{_attrs(data_pow=pow_url, target=page.target, enctype=enctype)}>"
        f"{head}{message}{body}{_guards(page)}"
        f'<div class="fs-actions">{nav}<button type="submit" class="fs-submit"{disabled}>'
        f"{esc(definition.submit_label)}</button></div></form>"
    )


def _steps(definition: Definition) -> list[tuple[str, list[FormField]]]:
    """The fields in steps, split at page breaks, each with its title (the break's label)."""
    steps: list[tuple[str, list[FormField]]] = [("", [])]
    for f in definition.fields:
        if f.type == "page_break":
            if steps[-1][1]:
                steps.append((f.label, []))
            else:
                steps[-1] = (f.label, steps[-1][1])
            continue
        steps[-1][1].append(f)
    return [s for s in steps if s[1]] or [("", [])]


def needs_script(definition: Definition) -> bool:
    """Steps and conditions work without JavaScript (everything shows), but better with it."""
    return len(_steps(definition)) > 1 or any(f.show_if for f in definition.fields)


def _guards(page: Page) -> str:
    """The spam checks inside the form: the honeypot, hidden tokens and any challenge."""
    if page.preview:
        return ""
    out = [
        # People never see or reach this field; bots that fill in every field do.
        '<div class="fs-hp" aria-hidden="true"><label>Leave this empty '
        f'<input type="text" name="{spam.HONEYPOT}" tabindex="-1" autocomplete="off" value=""></label></div>'
    ]
    out += [f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in page.hidden.items()]
    if page.challenge == "proof_of_work":
        out.append(f'<input type="hidden" name="{spam.POW}" value="">')
    elif page.challenge in spam.CAPTCHA:
        kind = spam.CAPTCHA[page.challenge]["class"]
        out.append(f'<div class="fs-captcha {kind}" data-sitekey="{esc(page.site_key)}"></div>')
    return "".join(out)


def success_html(definition: Definition) -> str:
    return (
        f'<div class="fs-form fs-done" role="status"><h1 class="fs-title">{esc(definition.title)}</h1>'
        f'<div class="fs-intro">{markdown.to_html(definition.success.message)}</div></div>'
    )


STYLES = (resources.files("studioapps.forms") / "static" / "form.css").read_text(encoding="utf-8")
POW_SCRIPT = (resources.files("studioapps.forms") / "static" / "pow.js").read_text(encoding="utf-8")
FRAME_SCRIPT = (resources.files("studioapps.forms") / "static" / "frame.js").read_text(encoding="utf-8")
FORM_SCRIPT = (resources.files("studioapps.forms") / "static" / "form.js").read_text(encoding="utf-8")


PRESETS = {
    "light": {"page": "#f5f7fb", "card": "#ffffff", "text": "#243044", "input": "#ffffff"},
    "dark": {"page": "#10151f", "card": "#171f2c", "text": "#e8edf6", "input": "#0f1520"},
}


def _luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def theme_css(theme: Theme) -> str:
    """The theme as the CSS variables form.css uses."""
    base = PRESETS[theme.preset]
    card = theme.card or base["card"]
    text = theme.text or base["text"]
    dark = _luminance(card) < 0.3
    accent_text = "#ffffff" if _luminance(theme.accent) < 0.45 else "#111827"
    values = {
        "--fs-accent": theme.accent,
        "--fs-accent-text": accent_text,
        "--fs-page": theme.page or base["page"],
        "--fs-card": card,
        "--fs-text": text,
        "--fs-muted": f"color-mix(in srgb,{text} 68%,{card})",
        "--fs-border": f"color-mix(in srgb,{text} 22%,{card})",
        "--fs-input": base["input"] if not theme.card else card,
        "--fs-error": "#f08a84" if dark else "#b42318",
        "--fs-error-soft": "#3a2224" if dark else "#fdeceb",
        "--fs-radius": f"{theme.radius}px",
        "--fs-font": FONTS[theme.font],
    }
    scheme = "dark" if dark else "light"
    # Set on the card, not the page: an embed whose page had a different color-scheme from
    # the website around it would get an opaque background instead of a see-through one.
    return (
        ":root{" + ";".join(f"{k}:{v}" for k, v in values.items()) + "}"
        f".fs-card,body:not(.fs-embed){{color-scheme:{scheme}}}"
    )


def page_html(definition: Definition, page: Page, *, body: str | None = None) -> str:
    """A complete, self-contained HTML page around the form (or `body`, e.g. the thank-you).

    In an embed it's see-through and sized to fit, and tells the page around it its height."""
    content = body if body is not None else form_html(definition, page)
    foot = f'<p class="fs-foot">{esc(page.business)}</p>' if page.business and not page.embed else ""
    robots = '<meta name="robots" content="noindex">' if page.preview or page.embed else ""
    scripts = ""
    showing_form = body is None and not page.closed and not page.preview
    # form.js goes first: it holds back sending until the last step, before pow.js solves.
    if showing_form and needs_script(definition):
        scripts += f'<script nonce="{esc(page.nonce)}">{FORM_SCRIPT}</script>'
    if showing_form and page.challenge == "proof_of_work":
        scripts += f'<script nonce="{esc(page.nonce)}">{POW_SCRIPT}</script>'
    elif showing_form and page.challenge in spam.CAPTCHA:
        scripts += f'<script src="{spam.CAPTCHA[page.challenge]["script"]}" async defer></script>'
    if page.embed:
        scripts += f'<script nonce="{esc(page.nonce)}">{FRAME_SCRIPT}</script>'
    body_class = "fs-page fs-embed" if page.embed else "fs-page"
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"{robots}<title>{esc(definition.title)}</title>"
        f"<style>{STYLES}{theme_css(definition.theme)}</style></head>"
        f'<body class="{body_class}"><div class="fs-wrap">'
        f'<main class="fs-card">{content}</main>{foot}</div>{scripts}</body></html>'
    )
