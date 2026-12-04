"""Runtime configuration.

Every setting has a working default so `docker run` needs no environment
variables. Override with FORMS_* variables where needed.

On its own, an install is one organisation: its database, uploaded files and backups are in
the data folder. Behind StudioHub (STUDIO_HUB=on) the data folder is the hub's, and each account
the hub names has its own folder in it, `<data>/<account>/forms/`, holding that account's
database, files and backups. The account is the one the current request (or the worker's
current pass) is for, so `database_path`, `uploads_dir`, `backup_dir` and `public_url` follow
it: code that uses them needs no account of its own. StudioHub sets the STUDIO_* variables.
"""

from __future__ import annotations

import contextvars
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

# In a source checkout the built web app sits at web/dist; the Docker image copies it to /app/web.
_REPO_WEB = Path(__file__).resolve().parents[3] / "web" / "dist"
APP_FOLDER = "forms"

ACCOUNT_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
"""A hub account's username: lower case and DNS-safe, and its folder's name."""

CURRENT_ACCOUNT: contextvars.ContextVar[str | None] = contextvars.ContextVar("forms_account", default=None)
"""Behind StudioHub: the account the current request or worker pass is for."""


class NoAccount(LookupError):
    """Behind StudioHub, something needed an account's data with no account named."""


@contextmanager
def account(name: str) -> Iterator[None]:
    """Work as `name` (behind StudioHub) until the block ends."""
    if not ACCOUNT_NAME.match(name):
        raise ValueError(f"Not an account name: {name!r}")
    token = CURRENT_ACCOUNT.set(name)
    try:
        yield
    finally:
        CURRENT_ACCOUNT.reset(token)


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    """Holds the database, uploaded files and backups (behind StudioHub: every account's
    folder). Mounted as a volume in Docker."""

    base_url: str = "http://localhost:8080"
    """Public address of this install, used in form links and embed codes. Set by the installer.
    Behind StudioHub it includes the path (/forms), and on a hosted hub holds {account}."""

    web_dir: Path = field(default=_REPO_WEB)
    """The built web app (`web/dist`)."""

    run_worker: bool = False
    """Run the background worker (emails, webhooks, clean-up) inside the web process."""

    hub: bool = False
    """Behind StudioHub: it signs people in and names the account on every request (hub.py)."""

    base_path: str = ""
    """Where the app lives under its address: "" on its own, "/forms" behind StudioHub."""

    gateway_ips: tuple[str, ...] = ()
    """Behind StudioHub: the gateway's addresses, the only ones whose X-Studio-* headers count."""

    hub_url: str = ""
    """Behind StudioHub: its internal address, for its keys and its list of people."""

    app_credential: str = ""
    """Behind StudioHub: this install's credential for the hub's API."""

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def account_name(self) -> str | None:
        """The account being worked for: None on its own install."""
        if not self.hub:
            return None
        name = CURRENT_ACCOUNT.get()
        if name is None:
            raise NoAccount("No StudioHub account named for this work")
        return name

    def account_dir(self, name: str) -> Path:
        return self.data_dir / name / APP_FOLDER

    @property
    def folder(self) -> Path:
        """This account's (or this install's) folder: its database, files and backups."""
        name = self.account_name
        return self.data_dir if name is None else self.account_dir(name)

    @property
    def database_path(self) -> Path:
        return self.folder / "forms.db"

    @property
    def uploads_dir(self) -> Path:
        """Files people attach to submissions. Never served publicly."""
        return self.folder / "uploads"

    @property
    def backup_dir(self) -> Path:
        return self.folder / "backups"

    @property
    def public_url(self) -> str:
        """The address people use for this account (or install), path included, no trailing
        slash: form links, embed codes, links in emails."""
        if not self.hub:
            return self.base_url + self.base_path
        address = self.base_url.replace("{account}", self.account_name or "")
        return address if address.endswith(self.base_path) else address + self.base_path

    def hub_accounts(self) -> list[str]:
        """Behind StudioHub: every account with a Forms folder."""
        if not self.data_dir.exists():
            return []
        return sorted(
            p.parent.parent.name
            for p in self.data_dir.glob(f"*/{APP_FOLDER}/forms.db")
            if ACCOUNT_NAME.match(p.parent.parent.name)
        )

    @classmethod
    def from_env(cls) -> Settings:
        hub = _flag("STUDIO_HUB")
        base_path = os.environ.get("STUDIO_BASE_PATH", "/forms") if hub else ""
        base_path = base_path.strip().rstrip("/")
        if base_path and not base_path.startswith("/"):
            base_path = "/" + base_path
        return cls(
            data_dir=Path(os.environ.get("FORMS_DATA_DIR", "./data")).resolve(),
            base_url=os.environ.get("FORMS_BASE_URL", "http://localhost:8080").rstrip("/"),
            web_dir=Path(os.environ.get("FORMS_WEB_DIR", str(_REPO_WEB))).resolve(),
            run_worker=os.environ.get("FORMS_WORKER", "1") == "1",
            hub=hub,
            base_path=base_path,
            gateway_ips=tuple(
                ip.strip() for ip in os.environ.get("STUDIO_GATEWAY_IPS", "").split(",") if ip.strip()
            ),
            hub_url=os.environ.get("STUDIO_HUB_URL", "").strip().rstrip("/"),
            app_credential=os.environ.get("STUDIO_APP_CREDENTIAL", "").strip(),
        )
