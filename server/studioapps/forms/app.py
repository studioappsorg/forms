"""Application factory."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__, errors, hub, public, web
from .accounts import LoginThrottle
from .api import auth, forms, integrations, keys, privacy, sending, setup, submissions, system, users
from .api import settings as settings_api
from .config import Settings
from .db import migrate
from .providers import configured_provider
from .worker import Worker

log = logging.getLogger("forms")


class BasePath:
    """Behind StudioHub the app lives under a path (/forms): it's the request's root_path, which
    routing takes off the path (Starlette keeps it in `path`, and strips it once; stripping it
    here as well would turn the app's own /forms into /). Anything outside it goes to the app's
    start. The hub's own calls (/_studio/) and the health check come straight to the app."""

    def __init__(self, app: ASGIApp, base: str) -> None:
        self.app = app
        self.base = base

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket") and self.base:
            path: str = scope["path"]
            if path.startswith(self.base + "/"):
                scope = {**scope, "root_path": self.base}
            elif scope["type"] == "http" and path != "/api/v1/health" and not path.startswith("/_studio"):
                response = Response(status_code=307, headers={"Location": self.base + "/"})
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if settings.hub:
            # Each account's folder is made and migrated the first time it's needed.
            for name in settings.hub_accounts():
                hub.ensure_account(settings, name)
            threading.Thread(target=hub.report_started, args=(settings,), daemon=True).start()
        else:
            applied = migrate(settings)
            if applied:
                log.info("Applied migrations: %s", ", ".join(applied))
        stop = threading.Event()
        thread = None
        if settings.run_worker:
            runner: Worker | hub.Workers = (
                hub.Workers(settings, lambda s: Worker(s, configured_provider))
                if settings.hub
                else Worker(settings, configured_provider)
            )
            thread = threading.Thread(target=runner.run, args=(stop,), name="forms-worker", daemon=True)
            thread.start()
        yield
        stop.set()
        if thread is not None:
            thread.join(timeout=30)

    app = FastAPI(
        title="Forms API",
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
        path = request.url.path.removeprefix(settings.base_path) if settings.base_path else request.url.path
        if not path.startswith(("/f/", "/embed/")):
            # Behind StudioHub the hub shows apps in frames on its own address, so only it may.
            frame_options, ancestors = ("SAMEORIGIN", "'self'") if settings.hub else ("DENY", "'none'")
            response.headers.setdefault("X-Frame-Options", frame_options)
            response.headers.setdefault("Content-Security-Policy", f"frame-ancestors {ancestors}")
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
    if settings.hub:
        app.include_router(hub.studio_router(settings, hub.hub_keys(settings)))
        from . import esp

        esp.DESTINATION_CHECK = lambda url: hub.check_destination(settings, url)
    else:
        from . import esp

        esp.DESTINATION_CHECK = None
    app.include_router(web.router)  # last: it answers every other GET with the web app
    # Middleware added last runs first: behind StudioHub a request goes GatewayOnly → the
    # visitor's address from X-Forwarded-For (believed from the gateway alone) → BasePath →
    # HubScope → the app.
    if settings.hub:
        app.add_middleware(hub.HubScope, settings=settings)
    if settings.base_path:
        app.add_middleware(BasePath, base=settings.base_path)
    if settings.hub:
        from studioapps.hub import GatewayOnly
        from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

        app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=list(settings.gateway_ips))
        app.add_middleware(
            GatewayOnly,
            name="Forms",
            gateway_ips=settings.gateway_ips,
            problems=errors.problems,
            open_paths=["/api/v1/health"],  # Docker's check, from inside
        )
    return app
