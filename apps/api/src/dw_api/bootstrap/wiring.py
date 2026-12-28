"""The composition root itself: the only place concrete adapters are wired.

Tests build their own container with fake ports; deployed wiring lives here.

Reading order is the dependency order — settings, then the database and the
platform services that need one, then object storage, then the agent runtime
that needs both. Each stage is skipped rather than faked when its infrastructure
is absent, which is why almost every field on ``ApiContainer`` is optional: a
host with no database mounts fewer routers instead of serving routers that fail
on every request.

## Plugging in a bounded context

Nothing in this package names a business context, and it must stay that way.
A context joins in three places and no others:

1. here, at the marked seam below — build its handlers from
   ``container.runtime`` and hang them off your own container extension;
2. ``main.create_app`` — mount its presentation router;
3. ``configs/`` — its worker, graph, prompt, tool, toolset and policy files.

``RuntimeSeam`` is the published object it is wired from, so adding a context is
a call rather than an edit in the middle of this file.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import uuid
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from dw_agent_runtime.adapters.run_events import RunStateListener
from dw_agent_runtime.adapters.run_store import SqlWorkerRunStore
from dw_agent_runtime.model.run_policy import load_worker_run_policy
from dw_api.bootstrap.container import ApiContainer
from dw_api.bootstrap.identity import build_login_accounts, build_token_verifier
from dw_api.bootstrap.paths import (
    ATTACHMENT_POLICY,
    WORKER_RUN_POLICY,
)
from dw_api.bootstrap.runtime import build_runtime
from dw_api.bootstrap.storage import (
    build_minio_client,
    build_object_storage,
)
from dw_api.bootstrap.telemetry import build_telemetry
from dw_api.health import HealthService, database_probe, qdrant_probe, redis_probe
from dw_api.settings import ApiSettings
from dw_kernel.ports import SystemClock, Uuid7Generator
from dw_knowledge.attachment_policy import load_attachment_policy
from dw_platform.adapters.cache import NullCache, ValkeyCache
from dw_platform.adapters.mailpit_sandbox import MailpitSandbox
from dw_platform.adapters.persistence.admin_console_repo import SqlAdminConsoleRepository
from dw_platform.adapters.persistence.approval_notices import (
    SqlApprovalFollowups,
    SqlApprovalNotices,
)
from dw_platform.adapters.persistence.background_failures_repo import SqlStalledEvents
from dw_platform.adapters.persistence.caching_lookup import CachingMembershipLookup
from dw_platform.adapters.persistence.directory import SqlWorkspaceDirectory
from dw_platform.adapters.persistence.first_setup import SqlFirstSetupStore
from dw_platform.adapters.persistence.hierarchy_repo import SqlHierarchyRepository
from dw_platform.adapters.persistence.idempotency_store import SqlIdempotencyStore
from dw_platform.adapters.persistence.identity_provisioning import SqlIdentityBootstrap
from dw_platform.adapters.persistence.mail_folder_watch import SqlMailFolderWatch
from dw_platform.adapters.persistence.mail_signatures import SqlMailSignatures
from dw_platform.adapters.persistence.membership_admin import SqlMembershipAdminRepository
from dw_platform.adapters.persistence.membership_grants import SqlMembershipGrantsRepository
from dw_platform.adapters.persistence.membership_lookup import SqlMembershipLookup
from dw_platform.adapters.persistence.notification_preferences import (
    SqlNotificationPreferences,
)
from dw_platform.adapters.persistence.notifications import SqlNotificationRepository
from dw_platform.adapters.persistence.provisioning_repo import SqlProvisioningRepository
from dw_platform.adapters.persistence.push_subscriptions import SqlPushSubscriptions
from dw_platform.adapters.persistence.scope_holders import SqlScopeHolders
from dw_platform.adapters.persistence.separation_of_duties_repo import (
    SqlSeparationOfDutiesRepository,
)
from dw_platform.adapters.persistence.served_workspace import (
    SqlServedWorkspace,
    SqlServedWorkspaceSeed,
)
from dw_platform.adapters.persistence.support_grants import (
    SqlStaffGrants,
    SqlSupportGrantRepository,
)
from dw_platform.adapters.persistence.tenant_members import SqlTenantMembersRepository
from dw_platform.adapters.persistence.uow import SqlPlatformUnitOfWorkFactory
from dw_platform.adapters.web_push import vapid_public_key
from dw_platform.application.admin_console import AdminConsoleService
from dw_platform.application.approval_handover import ApprovalHandover
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.background_failures import BackgroundFailuresService
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.first_setup import FirstAccountService, FirstSetupService
from dw_platform.application.hierarchy import HierarchyService
from dw_platform.application.idempotency import HttpIdempotency
from dw_platform.application.identity import DbAccessContextFactory
from dw_platform.application.mail_sandbox import MailSandbox
from dw_platform.application.mail_signatures import MailSignatures
from dw_platform.application.mailbox_status import MailboxSendsPort, MailboxStatus
from dw_platform.application.member_accounts import MemberAccountsService
from dw_platform.application.membership_admin import (
    GrantMembershipHandler,
    RevokeMembershipHandler,
)
from dw_platform.application.membership_grants import MembershipGrantsService
from dw_platform.application.my_work import (
    APPROVALS,
    MyWork,
    PendingApprovalsWork,
    WorkItemsPort,
)
from dw_platform.application.notification_kinds import PLATFORM_NOTIFICATION_KINDS
from dw_platform.application.notification_preferences import NotificationPreferences
from dw_platform.application.notifications import NotificationService
from dw_platform.application.provisioning import ProvisioningService, ServiceAccount
from dw_platform.application.separation_of_duties import SeparationOfDutiesService
from dw_platform.application.served_workspace import (
    ServedWorkspace,
    resolve_served_workspace,
    watch_served_workspace,
)
from dw_platform.application.support_access import (
    SupportAccessContextFactory,
    SupportGrantService,
)
from dw_platform.application.tenant_members import TenantMembersService
from dw_platform.application.web_push import WebPushService
from dw_platform.domain.notification_preferences import NotificationKind, NotificationKinds
from dw_platform.domain.outbox import OUTBOX_MAX_ATTEMPTS

_LOG = logging.getLogger("dw_api.bootstrap")

_RUN_POLICY = load_worker_run_policy(WORKER_RUN_POLICY)

# Routes open to a support context (ADR 0024), as (method, path template).
# Empty on the platform: a context adds a route here in the same change as
# that route's negative test under a support grant. `test_support_routes.py`
# fails when RequireAccessContextOrSupport appears on any route not listed.
SUPPORT_ALLOWED_ROUTES: frozenset[tuple[str, str]] = frozenset()


def _asyncpg_dsn(url: str) -> str:
    """SQLAlchemy's URL minus the driver marker asyncpg does not understand."""
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def build_container(settings: ApiSettings | None = None) -> ApiContainer:
    container = _build_container(settings)
    # Every context has registered its support scope sets by now (the seam
    # below); nothing may add one while the process serves requests.
    container.support_catalog.freeze()
    return container


def _run_blocking[T](work: Callable[[], Coroutine[Any, Any, T]]) -> T:
    """Run ``work`` to the end from this synchronous composition root, on a
    loop of its own in a thread of its own, so it works whether or not the
    caller is already inside a running loop (a test's)."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(lambda: asyncio.run(work())).result()


def resolve_served(settings: ApiSettings) -> ServedWorkspace | None:
    """The company this process serves, decided once at startup.

    Deployed, the database's binding, read as `dw_app`; a pair `.env` still
    names and nobody recorded yet is recorded once over the provisioner's
    connection (the customer site's way off `.env`). Elsewhere the pair the settings
    name, without asking the database. Both engines are this call's own,
    without a pool, and disposed before it returns: the loop they ran on ends
    with it."""
    named = settings.named_scope()
    named_served = None if named is None else ServedWorkspace(*named)
    if not settings.is_deployed or not settings.database_url:
        return _run_blocking(
            lambda: resolve_served_workspace(
                named=named_served, deployed=settings.is_deployed, store=None
            )
        )
    database_url = settings.database_url
    provisioner_url = settings.provisioner_database_url

    async def work() -> ServedWorkspace | None:
        engine = create_async_engine(database_url, poolclass=NullPool, hide_parameters=True)
        provisioner = (
            create_async_engine(provisioner_url, poolclass=NullPool, hide_parameters=True)
            if provisioner_url
            else None
        )
        try:
            return await resolve_served_workspace(
                named=named_served,
                deployed=True,
                store=SqlServedWorkspace(async_sessionmaker(engine, expire_on_commit=False)),
                seeder=(
                    SqlServedWorkspaceSeed(
                        async_sessionmaker(provisioner, expire_on_commit=False),
                        clock=SystemClock(),
                        ids=Uuid7Generator(),
                    )
                    if provisioner is not None
                    else None
                ),
            )
        finally:
            await engine.dispose()
            if provisioner is not None:
                await provisioner.dispose()

    return _run_blocking(work)


def stop_for_restart() -> None:
    """End this API process the way `docker stop` would: uvicorn, PID 1 of
    the image (`infra/docker/api.Dockerfile`'s CMD), handles SIGTERM by
    finishing its requests and returning, and compose's `restart:
    unless-stopped` starts it again (`test_served_workspace_restart.py`)."""
    os.kill(os.getpid(), signal.SIGTERM)


def _build_container(settings: ApiSettings | None) -> ApiContainer:
    settings = settings or ApiSettings()
    settings.validate_for_profile()

    clock = SystemClock()
    # Time-ordered ids (RFC 9562), not random v4. Every primary key in this
    # schema is a UUID, and a random one scatters each insert across the whole
    # B-tree; a v7 key appends to one edge of it. The difference is invisible at
    # demo size and is the difference between a healthy index and a bloated one
    # at real size — and it cannot be fixed later, because the rows already
    # written keep the keys they were given.
    ids = Uuid7Generator()
    authorization = ScopeAuthorizationService()
    entitlement = PlanEntitlementService(DEFAULT_PLANS)
    telemetry = build_telemetry(settings)

    # Built ahead of the database gate below: neither depends on Postgres, and
    # readiness must report both regardless of whether a database is
    # configured at all.
    cache = ValkeyCache.from_url(settings.redis_url) if settings.redis_url else NullCache()
    qdrant_client = (
        AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)
        if settings.qdrant_url
        else None
    )

    def _health_service(engine: AsyncEngine | None) -> HealthService:
        return HealthService(
            probes={
                "database": database_probe(engine),
                "redis": redis_probe(cache.client if isinstance(cache, ValkeyCache) else None),
                "qdrant": qdrant_probe(qdrant_client),
            }
        )

    container = ApiContainer(
        settings=settings,
        engine=None,
        health_service=_health_service(None),
        token_verifier=build_token_verifier(settings),
        access_context_factory=None,
        identity_bootstrap=None,
        uow_factory=None,
        authorization=authorization,
        entitlement=entitlement,
        cache=cache,
        qdrant_client=qdrant_client,
    )
    if not settings.database_url:
        _LOG.warning("no database configured: only stateless routes are mounted")
        return container

    # ---- database + platform services ------------------------------------
    # The library default (pool_size=5, max_overflow=10) serialises past 15
    # concurrent DB-touching requests in an async app. 10/20 gives real
    # headroom and stays well under Postgres' default 100 across all pools.
    # hide_parameters: a DB error's text otherwise carries the row being
    # written (a mail body, a price) into every traceback that is logged
    # (scripts/verify_invariants.py check 4).
    engine = create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    container.engine = engine
    container.health_service = _health_service(engine)

    # The company this deployment serves, before anything below reads it; deployed, another one
    # bound later stops this process for its
    # restart policy to start it on the new one.
    served = resolve_served(settings)
    settings = settings.serving(served)
    container.settings = settings
    if settings.is_deployed:
        watched = SqlServedWorkspace(session_factory)
        container.background.append(
            lambda: watch_served_workspace(watched, built=served, on_change=stop_for_restart)
        )

    # Cache the membership lookup (the per-request AccessContext) so a burst
    # from one user hits the database once. No cache URL → straight to the
    # database, unchanged.
    container.access_context_factory = DbAccessContextFactory(
        CachingMembershipLookup(SqlMembershipLookup(session_factory), cache)
    )
    container.identity_bootstrap = SqlIdentityBootstrap(
        session_factory=session_factory,
        default_tenant_id=uuid.UUID(settings.default_tenant_id),
        default_workspace_id=uuid.UUID(settings.default_workspace_id),
        default_role=settings.default_role,
        auto_provision_default_membership=settings.auto_provision_default_membership,
    )
    uow_factory = SqlPlatformUnitOfWorkFactory(session_factory)
    container.uow_factory = uow_factory
    container.idempotency = HttpIdempotency(SqlIdempotencyStore(session_factory), clock)
    container.workspace_directory = SqlWorkspaceDirectory(session_factory)

    membership_repo = SqlMembershipAdminRepository(session_factory)
    container.grant_membership = GrantMembershipHandler(membership_repo, authorization, clock, ids)
    container.revoke_membership = RevokeMembershipHandler(
        membership_repo, authorization, clock, ids
    )
    container.tenant_members = TenantMembersService(
        SqlTenantMembersRepository(session_factory), authorization, clock, ids
    )
    login_accounts = build_login_accounts(settings)
    if login_accounts is not None:
        container.member_accounts = MemberAccountsService(
            members=container.tenant_members,
            accounts=login_accounts,
            uow=uow_factory,
            authz=authorization,
            clock=clock,
            ids=ids,
        )
    container.admin_console = AdminConsoleService(
        SqlAdminConsoleRepository(session_factory), authorization, clock, ids
    )
    container.hierarchy = HierarchyService(
        SqlHierarchyRepository(session_factory), authorization, clock, ids
    )
    container.separation_of_duties = SeparationOfDutiesService(
        SqlSeparationOfDutiesRepository(session_factory), authorization, clock, ids
    )
    container.membership_grants = MembershipGrantsService(
        SqlMembershipGrantsRepository(session_factory), authorization, clock, ids
    )
    container.background_failures = BackgroundFailuresService(
        SqlStalledEvents(session_factory), authorization, clock, ids, OUTBOX_MAX_ATTEMPTS
    )
    container.notifications = NotificationService(SqlNotificationRepository(session_factory))
    # The API stores a member's subscription and hands the browser the public
    # key; the worker alone sends.
    push_sender = settings.web_push_sender()
    container.web_push = WebPushService(
        store=SqlPushSubscriptions(session_factory),
        sender=push_sender,
        public_key=vapid_public_key(push_sender.private_key) if push_sender else None,
        allowed_hosts=frozenset(settings.outbound_allowed_hosts),
    )
    container.support_grants = SupportGrantService(
        repo=SqlSupportGrantRepository(session_factory),
        member_scopes=SqlScopeHolders(session_factory),
        catalog=container.support_catalog,
        clock=clock,
        ids=ids,
    )
    staff_grants = SqlStaffGrants(session_factory)
    container.support_access = SupportAccessContextFactory(
        grants=staff_grants,
        member_scopes=SqlScopeHolders(session_factory),
        clock=clock,
        ids=ids,
    )
    container.support_access_audit = staff_grants
    container.staff_grants = staff_grants
    container.support_allowed_routes = SUPPORT_ALLOWED_ROUTES

    # ---- provisioning ----------------------------------------------------
    # A second engine as the provisioner role: writes across tenants but holds
    # no grant on any business schema. No URL → /platform is not mounted.
    # Every new tenant gets the contexts' service accounts, which they add at
    # the seam below.
    service_accounts: list[ServiceAccount] = []
    if settings.provisioner_database_url:
        provisioner_engine = create_async_engine(
            settings.provisioner_database_url, pool_pre_ping=True, hide_parameters=True
        )
        container.provisioner_engine = provisioner_engine
        provisioner_sessions = async_sessionmaker(
            provisioner_engine, class_=AsyncSession, expire_on_commit=False
        )
        provisioning = ProvisioningService(
            repo=SqlProvisioningRepository(provisioner_sessions),
            clock=clock,
            ids=ids,
            service_accounts=service_accounts,
        )
        container.provisioning = provisioning
        first_setup_store = SqlFirstSetupStore(provisioner_sessions)
        # The first claim makes the first company too, through /platform's
        # own service.
        container.first_setup = FirstSetupService(
            store=first_setup_store, companies=provisioning, clock=clock, ids=ids
        )
        # The first administrator's account from the public /setup page, in
        # the realm the members screen creates accounts in.
        if login_accounts is not None:
            container.first_account = FirstAccountService(
                store=first_setup_store, accounts=login_accounts, clock=clock, ids=ids
            )

    # ---- runs ------------------------------------------------------------
    run_store = SqlWorkerRunStore(
        session_factory, stale_run_after_seconds=_RUN_POLICY.stale_run_after_seconds
    )
    container.run_store = run_store
    # asyncpg directly: a listening connection never returns to a pool, and
    # SQLAlchemy's URL prefix is not a DSN asyncpg accepts.
    container.run_events = RunStateListener(_asyncpg_dsn(settings.require_database_url()))

    # ---- object storage --------------------------------------------------
    minio = build_minio_client(settings)
    object_storage = build_object_storage(minio, settings)
    container.object_storage = object_storage

    if object_storage is None:
        _LOG.warning("no object storage configured: the agent runtime is not wired")
        return container

    # ---- agent runtime ---------------------------------------------------
    wiring = build_runtime(
        settings,
        session_factory=session_factory,
        uow_factory=uow_factory,
        run_store=run_store,
        allowance=entitlement,
        object_storage=object_storage,
        telemetry=telemetry,
        clock=clock,
        ids=ids,
    )
    container.runtime = wiring.seam
    container.runner = wiring.runner
    container.approval_flow = wiring.approval_flow
    container.approval_notices = SqlApprovalNotices(session_factory)
    container.approval_handover = ApprovalHandover(
        uow_factory=uow_factory,
        types=wiring.approval_flow,
        holders=SqlScopeHolders(session_factory),
        members=SqlMembershipLookup(session_factory),
        people=SqlApprovalFollowups(session_factory),
        notices=SqlNotificationRepository(session_factory),
        clock=clock,
        ids=ids,
    )
    # "Việc của tôi": the platform's own source; each
    # context adds its own at the seam below, and the approval types its own
    # list carries to `listed_elsewhere`, so a decision is listed once.
    approvals_work = PendingApprovalsWork(uow_factory, authorization)
    work_sources: dict[str, WorkItemsPort] = {APPROVALS: approvals_work}
    container.knowledge_gateway = wiring.knowledge_gateway
    container.ingest_job_store = wiring.ingest_jobs
    container.knowledge_files = load_attachment_policy(ATTACHMENT_POLICY).readable(
        file_api=bool(settings.openai_base_url and settings.openai_api_key),
        transcription=bool(settings.knowledge_transcription),
    )
    container.memory_service = wiring.memory_service
    container.tool_registry = wiring.tool_registry

    # Filled at the seam below, read after it: each context's list of work,
    # kinds of notice, mail folders and last sends.
    notice_kinds: list[tuple[NotificationKind, ...]] = [PLATFORM_NOTIFICATION_KINDS]
    mailbox_readers: dict[str, frozenset[str]] = {}
    mailbox_sends: dict[str, MailboxSendsPort] = {}

    # ---- BOUNDED CONTEXTS PLUG IN HERE -----------------------------------
    # Build your context from `container.runtime` (the RuntimeSeam) and attach
    # its handlers, then mount its router in `main.create_app`. Nothing above
    # this line may import a business package. A context offering support
    # access registers here too: `container.support_catalog.register(...)`
    # and `.register_resource(...)` (ADR 0024). A context whose worker acts on
    # its own adds its `ServiceAccount` to `service_accounts`.
    # Its list for "Việc của tôi" goes to `work_sources` (and the approval types
    # that list carries itself to `approvals_work.listed_elsewhere`), its kinds
    # of notice to `notice_kinds`, its mailboxes to `mailbox_readers` and
    # `mailbox_sends`; the worker composes the same notice kinds.

    container.my_work = MyWork(work_sources)
    # Each mailbox's state, the admin's page: whose folder each context's
    # mail-drop lane reads, and each context's last sends.
    assert container.workspace_directory is not None  # wired with the database
    container.mailbox_status = MailboxStatus(
        authz=authorization,
        members=container.workspace_directory,
        holders=SqlScopeHolders(session_factory),
        watch=SqlMailFolderWatch(session_factory),
        readers=mailbox_readers,
        sends=mailbox_sends,
    )
    container.notification_preferences = NotificationPreferences(
        kinds=NotificationKinds(*notice_kinds),
        store=SqlNotificationPreferences(session_factory),
        clock=clock,
    )
    container.mail_signatures = MailSignatures(SqlMailSignatures(session_factory))
    # The "Gửi thư thử" page: only where the dev and staging stacks' Mailpit
    # overlay names the sandbox; production refuses to start with one.
    if settings.test_mail_smtp and settings.test_mail_api:
        host, _, port = settings.test_mail_smtp.rpartition(":")
        container.mail_sandbox = MailSandbox(
            MailpitSandbox(host, int(port), settings.test_mail_api),
            SqlWorkspaceDirectory(session_factory),
        )

    return container


def build_engine(url: str, *, pool_pre_ping: bool = True) -> AsyncEngine:
    """Shared engine construction, for processes that need one outside the API."""
    return create_async_engine(url, pool_pre_ping=pool_pre_ping, hide_parameters=True)
