"""FastAPI application factory.

Platform routers are mounted unconditionally; the ones that need infrastructure
check their dependency first, so a host without a database serves fewer routes
rather than routes that fail on every call.

Business bounded contexts mount their presentation routers at the marked seam
near the bottom, built from ``container.runtime`` (see
``dw_api.bootstrap.wiring``). Nothing in this module may import a business
package.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response

import dw_api
from dw_api.bootstrap import ApiContainer, build_container
from dw_api.exception_handlers import register_exception_handlers
from dw_api.middleware.model_notices import MODEL_NOTICE_HEADER, ModelNoticeMiddleware
from dw_api.middleware.rate_limit import RateLimitMiddleware
from dw_api.middleware.request_id import RequestIdMiddleware
from dw_api.middleware.timing import RequestTimingMiddleware
from dw_api.middleware.unexpected_error import UnexpectedErrorMiddleware
from dw_api.routes.v1.admin_accounts import router as admin_accounts_router
from dw_api.routes.v1.admin_console import router as admin_console_router
from dw_api.routes.v1.admin_mailboxes import router as admin_mailboxes_router
from dw_api.routes.v1.admin_members import grants_router as admin_member_grants_router
from dw_api.routes.v1.admin_members import invitations_router as admin_invitations_router
from dw_api.routes.v1.admin_members import router as admin_members_router
from dw_api.routes.v1.approvals import router as approvals_router
from dw_api.routes.v1.audit import router as audit_router
from dw_api.routes.v1.auth import router as auth_router
from dw_api.routes.v1.directory import router as directory_router
from dw_api.routes.v1.health import build_health_router
from dw_api.routes.v1.integrations import router as integrations_router
from dw_api.routes.v1.knowledge import router as knowledge_router
from dw_api.routes.v1.mail_sandbox import router as mail_sandbox_router
from dw_api.routes.v1.mail_signature import router as mail_signature_router
from dw_api.routes.v1.memory import router as memory_router
from dw_api.routes.v1.my_work import router as my_work_router
from dw_api.routes.v1.notifications import router as notifications_router
from dw_api.routes.v1.platform import router as platform_router
from dw_api.routes.v1.push import router as push_router
from dw_api.routes.v1.runs import router as runs_router
from dw_api.routes.v1.setup import router as setup_router
from dw_api.routes.v1.support import router as support_router
from dw_api.settings import ApiSettings
from dw_kernel.log_context import log_to_stderr

_LOG = logging.getLogger(__name__)

# Headers the browser client sends. Listed rather than wildcarded because a
# wildcard and credentials cannot both be allowed.
_CORS_HEADERS = [
    "Authorization",
    "Content-Type",
    "X-Tenant-Id",
    "X-Workspace-Id",
    # The customer's grant a support staff member acts under (ADR 0024).
    "X-DW-Support-Grant",
    "Idempotency-Key",
]
_CORS_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]
# Response headers the browser client may read. `Date` is the server's clock,
# which every response already carries (RFC 9110): the web counts "còn X giờ"
# against it rather than against a device whose clock may be wrong
# (ui-quality.md section 8). A cross-origin page cannot read it unless it is listed.
# Content-Disposition: a download keeps the name the server gave it (the
# the ERP file is named for its request), which a cross-origin page reads only
# when it is exposed. The model notice: which model steps were sent to the
# model while answering and how each answered, which the web shows the
# person who asked.
_CORS_EXPOSED = [
    "X-Request-ID",
    "Retry-After",
    "Date",
    "Content-Disposition",
    MODEL_NOTICE_HEADER,
]


def _local_web_origins(public_web_url: str) -> list[str]:
    """The dev web origin, read from the one setting that names the web app.

    A hard-coded port here was a second copy of `DW_PUBLIC_WEB_URL`: moving the
    web to another port left the API refusing its own front end. Both host
    spellings are allowed because browsers treat them as different origins.
    """
    parts = urlsplit(public_web_url)
    origin = f"{parts.scheme}://{parts.netloc}"
    swap = {"localhost": "127.0.0.1", "127.0.0.1": "localhost"}
    host = parts.hostname or ""
    return list(dict.fromkeys([origin, origin.replace(host, swap.get(host, host), 1)]))


def docs_hidden(settings: ApiSettings) -> bool:
    """Whether the schema and its Swagger/ReDoc UIs are hidden: they describe
    every route to anyone who asks, so a deployed profile hides them, a scan
    being unable to enumerate the surface. Kept in local/test, where they are
    the tool developers use, and on a UAT box whose site turns them on
    (`DW_API_DOCS`); production refuses to start with that
    on (`ApiSettings.validate_for_profile`)."""
    return settings.is_deployed and not settings.docs


def set_routes_up(app: FastAPI) -> None:
    """FastAPI sets an included router's routes up when the first request
    looks for one: 1 s for this app's 680 (0.141, the staging server, 2026-12-23), which
    held up whoever came first and everyone beside them."""
    looked_for = {"type": "http", "method": "GET", "path": "/-", "root_path": ""}
    for route in app.router.routes:
        route.matches(looked_for)


def create_app(container: ApiContainer | None = None) -> FastAPI:
    container = container or build_container()
    settings = container.settings

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One LISTEN connection for this process, feeding every open stream.
        # Started here because it owns a connection for the app's lifetime, and
        # a composition root that is synchronous cannot open one.
        for check in container.start_checks:
            await check()
        set_routes_up(app)
        if container.run_events is not None:
            await container.run_events.start()
        background = [asyncio.create_task(work()) for work in container.background]
        try:
            yield
        finally:
            for task in background:
                task.cancel()
            await asyncio.gather(*background, return_exceptions=True)
            await container.shutdown()

    hide_docs = docs_hidden(settings)
    app = FastAPI(
        title="Digital Worker Platform API",
        version=dw_api.__version__,
        lifespan=lifespan,
        docs_url=None if hide_docs else "/api/docs",
        redoc_url=None if hide_docs else "/api/redoc",
        openapi_url=None if hide_docs else "/api/openapi.json",
    )
    app.state.container = container

    # Middleware runs in reverse registration order: CORS (below) first, then
    # request-id, then limit. The unexpected-error layer is innermost, so a
    # route's 500 still passes back through CORS and request-id (defect A).
    app.add_middleware(UnexpectedErrorMiddleware)
    # Just outside the error layer: a route that fell back and then failed
    # still says so on its 500.
    app.add_middleware(ModelNoticeMiddleware)
    app.add_middleware(RateLimitMiddleware, requests_per_minute=settings.rate_limit_per_minute)
    app.add_middleware(RequestIdMiddleware)
    # Outermost but CORS: the time it logs covers the limit and the route.
    app.add_middleware(RequestTimingMiddleware)

    # Browser clients are cross-origin; a deployed profile must list origins
    # explicitly, local/test fall back to the dev web origin.
    cors_origins = settings.cors_origins
    if not cors_origins and not settings.is_deployed:
        cors_origins = _local_web_origins(settings.public_web_url)
    if cors_origins:
        from starlette.middleware.cors import CORSMiddleware

        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=_CORS_METHODS,
            allow_headers=_CORS_HEADERS,
            expose_headers=_CORS_EXPOSED,
        )

    register_exception_handlers(app)

    # Root-level, not `/api/v1`: this is a Prometheus scrape target, not a
    # platform API — the endpoint stays fixed regardless of API versioning.
    # Unauthenticated by design; the trust boundary is network segmentation
    # (only `dw-internal`, where Prometheus lives, can reach it), the same
    # boundary every other inter-container call in this compose file relies on.
    # A plain route rather than `app.mount(make_asgi_app())`: a sub-mount
    # 307-redirects a bare `GET /metrics` (no trailing slash) to `/metrics/`,
    # which is not what a scrape config asking for `/metrics` expects.
    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    app.include_router(build_health_router(container.health_service), prefix="/api/v1")
    for router in (
        auth_router,
        notifications_router,
        push_router,
        mail_signature_router,
        # The "Gửi thư thử" page: 404 where no mail sandbox runs.
        mail_sandbox_router,
        directory_router,
        admin_members_router,
        admin_invitations_router,
        admin_member_grants_router,
        admin_accounts_router,
        admin_console_router,
        admin_mailboxes_router,
        approvals_router,
        my_work_router,
        runs_router,
        audit_router,
        knowledge_router,
        memory_router,
        integrations_router,
        support_router,
    ):
        app.include_router(router, prefix="/api/v1")

    # Platform provisioning: mounted only when the provisioner connection is
    # configured, so environments that never provision stay lean.
    if container.provisioning is not None:
        app.include_router(platform_router, prefix="/api/v1")
    # The first operator's claim with the host's setup code, on the same engine.
    if container.first_setup is not None:
        app.include_router(setup_router, prefix="/api/v1")

    # ---- BOUNDED CONTEXT ROUTERS MOUNT HERE ------------------------------
    # Guard each on the dependency it needs, as the platform routers above do:
    # a router that 500s on every call is worse than an absent one.

    # Development helpers, never mounted in a deployed profile. The dev-token
    # issuer stays gated on dev auth mode so it can never become an OIDC bypass.
    if not settings.is_deployed:
        from dw_api.bootstrap import REPO_ROOT
        from dw_api.routes.v1.dev import build_dev_router

        app.include_router(
            build_dev_router(
                REPO_ROOT,
                settings.dev_secret or "",
                include_session=settings.auth_mode == "dev" and bool(settings.dev_secret),
            ),
            prefix="/api/v1",
        )
    return app


# uvicorn sets up its own loggers only: without a root handler the app's own
# warnings came out as bare text, with no time and no request.
log_to_stderr(logging.WARNING)
app = create_app()
