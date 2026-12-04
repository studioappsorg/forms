"""Keeping spam out without tracking anyone.

Every form has three quiet checks that real people never notice:

- a honeypot: a field hidden from people that form-filling bots fill in;
- a timing token: the page is signed with when it was shown, and an answer sent
  faster than a person could type it (or with a forged or missing token) is spam;
- a rate limit per connection, per form and overall.

Spam isn't refused (that would teach bots what works): it's stored in the Spam folder,
sends no emails, and the sender sees the usual thank-you.

Forms that still get through can turn on a challenge: a proof-of-work puzzle the
visitor's browser solves in the background (ALTCHA's format, run entirely on this
server), or, if the owner opts in, Cloudflare Turnstile or hCaptcha.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

HONEYPOT = "fs_hp_website"
TOKEN = "fs_t"
POW = "fs_pow"
CAPTCHA_FIELDS = {"turnstile": "cf-turnstile-response", "hcaptcha": "h-captcha-response"}
MIN_SECONDS = 3
TOKEN_LIFETIME = 60 * 60 * 24  # a page left open for a day can still be sent
POW_MAX_NUMBER = 50_000  # about half a second in a phone's browser
POW_LIFETIME = 60 * 30


def _sign(secret: bytes, message: str) -> str:
    digest = hmac.new(secret, message.encode(), hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


# ---------------------------------------------------------------------------
# Timing token


def make_token(secret: bytes, slug: str, now: float | None = None) -> str:
    stamp = int(now if now is not None else time.time())
    return f"{stamp}.{_sign(secret, f'time:{slug}:{stamp}')}"


def token_problem(secret: bytes, slug: str, token: str, now: float | None = None) -> str:
    """Why the token marks this as spam, or "" if it's fine."""
    stamp, _, signature = token.partition(".")
    if not stamp.isdigit() or not hmac.compare_digest(signature, _sign(secret, f"time:{slug}:{stamp}")):
        return "forged or missing timing token"
    age = (now if now is not None else time.time()) - int(stamp)
    if age < MIN_SECONDS:
        return f"sent {age:.0f}s after the page loaded"
    if age > TOKEN_LIFETIME:
        return "page loaded more than a day ago"
    return ""


# ---------------------------------------------------------------------------
# Proof of work (ALTCHA's challenge format)


def make_challenge(secret: bytes, now: float | None = None) -> dict[str, object]:
    """A puzzle: find `number` such that SHA-256(salt + number) == challenge."""
    expires = int(now if now is not None else time.time()) + POW_LIFETIME
    salt = f"{secrets.token_hex(12)}?expires={expires}"
    number = secrets.randbelow(POW_MAX_NUMBER)
    challenge = hashlib.sha256(f"{salt}{number}".encode()).hexdigest()
    signature = hmac.new(secret, challenge.encode(), hashlib.sha256).hexdigest()
    return {
        "algorithm": "SHA-256",
        "challenge": challenge,
        "salt": salt,
        "signature": signature,
        "maxnumber": POW_MAX_NUMBER,
    }


@dataclass
class _Seen:
    """Solved puzzles, so one solution can't be reused for many answers."""

    used: dict[str, float]
    lock: threading.Lock


_seen = _Seen({}, threading.Lock())


def pow_problem(secret: bytes, payload: str, now: float | None = None) -> str:
    moment = now if now is not None else time.time()
    try:
        data = json.loads(base64.b64decode(payload, validate=True))
        challenge, salt, number, signature = (
            data["challenge"],
            data["salt"],
            int(data["number"]),
            data["signature"],
        )
    except (ValueError, KeyError, TypeError):
        return "missing or unreadable challenge answer"
    expected = hmac.new(secret, str(challenge).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(str(signature), expected):
        return "challenge not issued by this server"
    if hashlib.sha256(f"{salt}{number}".encode()).hexdigest() != challenge:
        return "wrong challenge answer"
    expires = urllib.parse.parse_qs(str(salt).partition("?")[2]).get("expires", ["0"])[0]
    if not expires.isdigit() or int(expires) < moment:
        return "challenge expired"
    with _seen.lock:
        _seen.used = {c: t for c, t in _seen.used.items() if t > moment}
        if challenge in _seen.used:
            return "challenge answer reused"
        _seen.used[challenge] = int(expires)
    return ""


# ---------------------------------------------------------------------------
# Turnstile and hCaptcha (opt-in: they load a script from Cloudflare or hCaptcha)

CAPTCHA = {
    "turnstile": {
        "script": "https://challenges.cloudflare.com/turnstile/v0/api.js",
        "verify": "https://challenges.cloudflare.com/turnstile/v0/siteverify",
        "class": "cf-turnstile",
        "origin": "https://challenges.cloudflare.com",
    },
    "hcaptcha": {
        "script": "https://js.hcaptcha.com/1/api.js",
        "verify": "https://api.hcaptcha.com/siteverify",
        "class": "h-captcha",
        "origin": "https://*.hcaptcha.com https://hcaptcha.com",
    },
}


def captcha_problem(kind: str, secret: str, response: str, ip: str | None) -> str:
    if not response:
        return "missing captcha answer"
    data = {"secret": secret, "response": response}
    if ip:
        data["remoteip"] = ip
    request = urllib.request.Request(
        CAPTCHA[kind]["verify"], data=urllib.parse.urlencode(data).encode(), method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as reply:
            body = reply.read(65536)
    except (urllib.error.URLError, OSError):
        return ""  # the captcha service is down: let the answer in rather than lose it
    try:
        result = json.loads(body)
    except ValueError:
        return "unreadable captcha check"
    return "" if isinstance(result, dict) and result.get("success") else "captcha failed"


# ---------------------------------------------------------------------------
# Rate limits


class RateLimiter:
    """At most `per_form` answers per connection per form in `window`, and `overall` per
    connection across every form in an hour. In memory: one process serves the install."""

    def __init__(self, per_form: int = 10, window: float = 600, overall: int = 60) -> None:
        self.per_form, self.window, self.overall = per_form, window, overall
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, moment: float, window: float) -> list[float]:
        return [t for t in self._hits.get(key, []) if moment - t < window]

    def allow(self, ip: str | None, form_id: str) -> bool:
        if not ip:
            return True
        moment = time.monotonic()
        form_key, all_key = f"{ip}|{form_id}", f"{ip}|*"
        with self._lock:
            form_hits = self._recent(form_key, moment, self.window)
            all_hits = self._recent(all_key, moment, 3600)
            if len(form_hits) >= self.per_form or len(all_hits) >= self.overall:
                return False
            self._hits[form_key] = [*form_hits, moment]
            self._hits[all_key] = [*all_hits, moment]
            if len(self._hits) > 50_000:  # forget quiet connections
                self._hits = {k: v for k, v in self._hits.items() if v and moment - v[-1] < 3600}
            return True


def one(sent: Mapping[str, Sequence[str]], key: str) -> str:
    values = sent.get(key) or []
    return values[0] if values else ""
