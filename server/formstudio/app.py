"""Application factory."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response

from . import __version__, errors, public, web
from .accounts import LoginThrottle
from .api import auth, forms, integrations, keys, privacy, sending, setup, submissions, system, users
from .api import settings as settings_api
from .config import Settings
from .db import migrate
from .providers import configured_provider
from .worker import Worker

log = logging.getLogger("formstudio")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        applied = migrate(settings)
        if applied:
            log.info("Applied migrations: %s", ", ".join(applied))
        stop = threading.Event()
        thread = None
        if settings.run_worker:
            worker = Worker(settings, configured_provider)
            thread = threading.Thread(target=worker.run, args=(stop,), name="formstudio-worker", daemon=True)
            thread.start()
        yield
        stop.set()
        if thread is not None:
            thread.join(timeout=30)

    app = FastAPI(
        title="FormStudio API",
        version=__version__,
        summary="Self-hosted forms for small businesses.",
        lifespan=lifespan,
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.login_throttle = LoginThrottle()
    errors.install(app)

    @app.middleware("http")
    async def protect(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """The app and its API can't be put in someone else's frame (clickjacking). Public form
        pages set their own headers, and can be, for embeds."""
        response = await call_next(request)
        path = request.url.path
        if not path.startswith(("/f/", "/embed/")):
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    v1 = APIRouter(prefix="/api/v1")
    for module in (
        system,
        auth,
        users,
        keys,
        settings_api,
        sending,
        integrations,
        setup,
        forms,
        submissions,
        privacy,
    ):
        v1.include_router(module.router)
    v1.include_router(submissions.csv_router)
    v1.include_router(forms.templates_router)
    app.include_router(v1)
    app.include_router(public.router)
    app.include_router(web.router)  # last: it answers every other GET with the web app
    return app
