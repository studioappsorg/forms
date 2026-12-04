"""Runtime configuration.

Every setting has a working default so `docker run` needs no environment
variables. Override with FORMSTUDIO_* variables where needed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# In a source checkout the built web app sits at web/dist; the Docker image copies it to /app/web.
_REPO_WEB = Path(__file__).resolve().parents[2] / "web" / "dist"


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    """Holds the database, uploaded files and backups. Mounted as a volume in Docker."""

    base_url: str = "http://localhost:8080"
    """Public address of this install, used in form links and embed codes. Set by the installer."""

    web_dir: Path = field(default=_REPO_WEB)
    """The built web app (`web/dist`)."""

    run_worker: bool = False
    """Run the background worker (emails, webhooks, clean-up) inside the web process."""

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def database_path(self) -> Path:
        return self.data_dir / "formstudio.db"

    @property
    def uploads_dir(self) -> Path:
        """Files people attach to submissions. Never served publicly."""
        return self.data_dir / "uploads"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            data_dir=Path(os.environ.get("FORMSTUDIO_DATA_DIR", "./data")).resolve(),
            base_url=os.environ.get("FORMSTUDIO_BASE_URL", "http://localhost:8080").rstrip("/"),
            web_dir=Path(os.environ.get("FORMSTUDIO_WEB_DIR", str(_REPO_WEB))).resolve(),
            run_worker=os.environ.get("FORMSTUDIO_WORKER", "1") == "1",
        )
