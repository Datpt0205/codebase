"""Worker main loop: runs registered consumers and keeps the heartbeat fresh.

The loop is the whole of this module's job. Each consumer is an ``async``
callable that does one tick of work and returns; the loop decides how often to
call it, catches what it raises, and stops every one of them on a single
shutdown event. A consumer that sleeps inside itself would be a consumer the
shutdown event cannot wake, so cadence is declared on the registry instead.

## Plugging in a bounded context

``build_registry`` wires only the platform lanes. A context adds its own at the
marked seam: build its components from settings, then
``registry.register("<name>", consumer, interval_seconds=...)``. If it owns job
queues, append a ``ReapTarget`` for each so abandoned rows are settled here
rather than in a second sweeper; if it has retention rules, satisfy
``RetentionPrunePort``.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import signal
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_agent_runtime.adapters.checkpoint_retention import SqlCheckpointRetention
from dw_agent_runtime.adapters.spend_guard import SqlSpendGuardRetention
from dw_agent_runtime.adapters.stranded_runs import SqlAbandonedRuns
from dw_agent_runtime.approval_flow import DeciderEligibility
from dw_agent_runtime.model.run_policy import load_worker_run_policy
from dw_agent_runtime.model.slots import ModelPriority, model_priority
from dw_kernel.log_context import log_scope, log_to_stderr
from dw_kernel.ports import IdGenerator, SystemClock, UtcClock, Uuid7Generator
from dw_knowledge.adapters.evidence_store import SqlEvidenceStore
from dw_knowledge.examples import ExampleGateway
from dw_knowledge.retention import VERSIONS_LANE as KNOWLEDGE_VERSIONS_LANE
from dw_knowledge.retention import SqlKnowledgeRetention, SqlSupersededVersionRetention
from dw_memory.policy import MemoryWritePolicy
from dw_memory.retention import SqlMemoryRetention
from dw_memory.review import MEMORY_REVIEW, MemoryReviewGuard
from dw_memory.service import MemoryService
from dw_observability.metrics import DW_LANE_INTERVAL_SECONDS, DW_LANE_LAST_OK_TIMESTAMP_SECONDS
from dw_observability.otel import build_telemetry
from dw_observability.telemetry import TelemetryPort
from dw_platform.adapters.approval_followups_policy import approval_followups_book
from dw_platform.adapters.drop_folder import LocalDropFolder
from dw_platform.adapters.mail_watch_policy import mail_watch_book
from dw_platform.adapters.outbox_folder import FolderOutbox
from dw_platform.adapters.persistence.approval_notices import SqlApprovalFollowups
from dw_platform.adapters.persistence.channel_deliveries import (
    SqlChannelDeliveryRetention,
    SqlChannelOutbox,
)
from dw_platform.adapters.persistence.mail_folder_watch import SqlMailFolderWatch
from dw_platform.adapters.persistence.membership_lookup import SqlMembershipLookup
from dw_platform.adapters.persistence.notification_preferences import (
    SqlNotificationPreferences,
)
from dw_platform.adapters.persistence.notifications import (
    SqlNotificationRepository,
    SqlNotificationRetention,
)
from dw_platform.adapters.persistence.offboarding import (
    SqlOffboardingExportAudit,
    SqlTenantOffboarding,
)
from dw_platform.adapters.persistence.outbox_drain import SqlOutboxDrain
from dw_platform.adapters.persistence.partition_maintenance import SqlPartitionMaintenance
from dw_platform.adapters.persistence.push_subscriptions import (
    SqlPushSubscriptionRetention,
    SqlPushSubscriptions,
)
from dw_platform.adapters.persistence.rule_versions import SqlRuleVersionLookup
from dw_platform.adapters.persistence.scope_holders import HolderMailboxes, SqlScopeHolders
from dw_platform.adapters.persistence.served_workspace import SqlServedWorkspace
from dw_platform.adapters.web_push import vapid_public_key
from dw_platform.application.approval_followups import (
    APPROVAL_FOLLOWUPS_LANE,
    ApprovalFollowups,
    FollowedElsewherePort,
)
from dw_platform.application.background_failures import OUTBOX_ALARMS_LANE, OutboxAlarms
from dw_platform.application.mail_folder_watch import (
    MAIL_FOLDER_WATCH_LANE,
    MailFolderWatch,
    WatchedWorkspace,
)
from dw_platform.application.notification_kinds import PLATFORM_NOTIFICATION_KINDS
from dw_platform.application.notification_preferences import (
    NotificationPreferences,
)
from dw_platform.application.served_workspace import (
    ServedWorkspace,
    resolve_served_workspace,
    watch_served_workspace,
)
from dw_platform.application.web_push import WebPushService
from dw_platform.domain.notification_preferences import NotificationKind, NotificationKinds
from dw_platform.domain.outbox import OUTBOX_MAX_ATTEMPTS
from dw_platform.retention_policy import load_retention_policy
from dw_worker.composition import (
    REPO_ROOT,
    WORKER_RUN_POLICY,
    build_embeddings,
    build_export_bucket,
    build_feedback_bucket,
    build_ingest_components,
    build_object_storage,
    build_vector_index,
)
from dw_worker.consumers import ConsumerRegistry
from dw_worker.consumers.approval_followups import (
    INTERVAL_SECONDS as APPROVAL_FOLLOWUPS_INTERVAL_SECONDS,
)
from dw_worker.consumers.approval_followups import build_approval_followups_consumer
from dw_worker.consumers.ingest import build_ingest_consumer
from dw_worker.consumers.mail_folder_watch import (
    INTERVAL_SECONDS as MAIL_FOLDER_WATCH_INTERVAL_SECONDS,
)
from dw_worker.consumers.mail_folder_watch import build_mail_folder_watch_consumer
from dw_worker.consumers.memory import memory_handlers
from dw_worker.consumers.offboarding import INTERVAL_SECONDS as OFFBOARDING_INTERVAL_SECONDS
from dw_worker.consumers.offboarding import TenantOffboardingLane, build_offboarding_consumer
from dw_worker.consumers.offboarding_exports import LANE as OFFBOARDING_EXPORTS_LANE
from dw_worker.consumers.offboarding_exports import OffboardingExportRetention
from dw_worker.consumers.outbox import EventHandler, build_outbox_consumer
from dw_worker.consumers.outbox_alarms import INTERVAL_SECONDS as OUTBOX_ALARMS_INTERVAL_SECONDS
from dw_worker.consumers.outbox_alarms import build_outbox_alarms_consumer
from dw_worker.consumers.reaper import INTERVAL_SECONDS as REAP_INTERVAL_SECONDS
from dw_worker.consumers.reaper import REAPER_LANE, ReapTarget, build_reaper_consumer
from dw_worker.consumers.retention import INTERVAL_SECONDS as RETENTION_INTERVAL_SECONDS
from dw_worker.consumers.retention import RetentionPrunePort, build_retention_consumer
from dw_worker.consumers.web_push_delivery import build_web_push_delivery_consumer
from dw_worker.health import beat
from dw_worker.settings import WorkerSettings
from dw_worker.watchdog import (
    EXIT_LANE_HUNG,
    SILENCE_LIMIT_SECONDS,
    HungLane,
    LaneWatch,
    ProgressTelemetry,
    standing_at,
)

if TYPE_CHECKING:
    from dw_memory.adapters.qdrant_ranker import QdrantMemoryRanker

logger = logging.getLogger("dw_worker")

# A module constant so the test holding this file to the classes code can
# assign reads the file the sweeps below read, not a copy of its name.
RETENTION_POLICY_PATH = REPO_ROOT / "configs" / "policies" / "retention@1.9.0.yaml"
# How long a person's mail folder may stay quiet: the
# platform's layer, pinned by name; a tenant's own approved version wins.
MAIL_WATCH_POLICY_PATH = REPO_ROOT / "configs" / "policies" / "mail_watch@1.0.0.yaml"
# When a pending approval is reminded and taken further up: the platform's layer, pinned by name; a
# tenant's own approved version
# wins.
APPROVAL_FOLLOWUPS_POLICY_PATH = (
    REPO_ROOT / "configs" / "policies" / "approval_followups@1.0.0.yaml"
)
# How long the lanes get to hand back what they hold once told to stop: under
# the ten seconds Docker waits after SIGTERM before it kills the process.
STOP_WITHIN_SECONDS = 8.0


def _build_worker_telemetry(settings: WorkerSettings) -> TelemetryPort:
    return build_telemetry(
        service_name="dw-worker",
        langfuse_enabled=settings.langfuse_enabled,
        langfuse_host=settings.langfuse_host,
        langfuse_public_key=settings.langfuse_public_key,
        langfuse_secret_key=settings.langfuse_secret_key,
        otel_endpoint=settings.otel_endpoint,
    )


def _build_memory_vectors(settings: WorkerSettings) -> QdrantMemoryRanker | None:
    """The memory ranker's store: written by the outbox handler, purged by
    supersession, retention and offboarding. One instance for all four, so
    the collection that is written is the collection that is purged.

    Imported inside the function so a deployment without Qdrant need not have
    the client installed to boot — the same rule the knowledge index follows."""
    if not settings.qdrant_url:
        return None
    from qdrant_client import AsyncQdrantClient

    from dw_memory.adapters.qdrant_ranker import QdrantMemoryRanker

    return QdrantMemoryRanker(
        client=AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key),
        embedder=build_embeddings(settings),
    )


def _build_examples(settings: WorkerSettings) -> ExampleGateway:
    """The examples index the worker's readings are shown decided lines from: written by the
    `sales_examples` lane, searched by the
    drain's readings, purged by its retention and by offboarding. One
    instance for all, so the collection written is the one searched and
    purged. Qdrant where the deployment has one; in memory otherwise, which
    serves only this process (the one that reads mail)."""
    if not settings.qdrant_url:
        from dw_knowledge.adapters.memory_examples import InMemoryExampleIndex

        return ExampleGateway(index=InMemoryExampleIndex(), embeddings=build_embeddings(settings))
    from qdrant_client import AsyncQdrantClient

    from dw_knowledge.adapters.qdrant_examples import QdrantExampleIndex

    return ExampleGateway(
        index=QdrantExampleIndex(
            client=AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key)
        ),
        embeddings=build_embeddings(settings),
    )


def _outbox_dir(settings: WorkerSettings) -> Path | None:
    """The share of the people's outbox folders, or None; refused at startup
    when named and not a directory."""
    if settings.outbox_dir is None:
        return None
    folder = Path(settings.outbox_dir)
    if not folder.is_dir():
        raise RuntimeError(f"DW_OUTBOX_DIR is not a directory: {folder}")
    return folder


def _drop_root(settings: WorkerSettings) -> Path | None:
    """The one drop folder every DW reads (`DW_MAIL_DROP_DIR`), or None;
    refused at startup when named and not a directory."""
    if settings.mail_drop_dir is None:
        return None
    folder = Path(settings.mail_drop_dir)
    if not folder.is_dir():
        raise RuntimeError(f"DW_MAIL_DROP_DIR is not a directory: {folder}")
    return folder


def build_mail_folder_watch(
    settings: WorkerSettings,
    sessions: async_sessionmaker[AsyncSession],
    *,
    scopes: frozenset[str],
    ids: IdGenerator,
) -> MailFolderWatch | None:
    """The platform's watch over the folders a mail-drop lane of this host
    reads, or None where none does: ``scopes`` are the
    reading scopes of the lanes registered, so a folder is
    watched exactly when some lane reads it. The workspace is the one those
    lanes store into, the demo pair every lane here runs in. Where this host
    has the outbox share, each watched person's outbound folder is looked at
    too, for the admin's page of each mailbox."""
    demo = settings.served_scope()
    folder = _drop_root(settings)
    if not scopes or demo is None or folder is None:
        return None
    holders = SqlScopeHolders(sessions)
    outbox = _outbox_dir(settings)
    return MailFolderWatch(
        folder=LocalDropFolder(folder),
        workspaces=(
            WatchedWorkspace(demo[0], demo[1], HolderMailboxes(holders, demo[0], demo[1], scopes)),
        ),
        states=SqlMailFolderWatch(sessions),
        book=mail_watch_book(MAIL_WATCH_POLICY_PATH, SqlRuleVersionLookup(sessions)),
        admins=holders,
        notices=SqlNotificationRepository(sessions),
        ids=ids,
        outbox=None if outbox is None else FolderOutbox(outbox),
    )


def build_approval_followups(
    sessions: async_sessionmaker[AsyncSession],
    *,
    ids: IdGenerator,
    guards: Mapping[str, object] | None = None,
    elsewhere: Mapping[str, FollowedElsewherePort] | None = None,
) -> ApprovalFollowups:
    """The platform's reminders of pending approvals, in every workspace that
    has one, of every type but those a context says it reminds of itself
    (``elsewhere``).

    Reminded: only whom each type's guard admits. This process's own approval
    flow holds none of the API's guards, so a context whose types the API
    guards passes what answers the same for its prefix in ``guards``; without
    it the lane would invite people the API then refuses."""
    store = SqlApprovalFollowups(sessions)
    return ApprovalFollowups(
        store=store,
        book=approval_followups_book(
            APPROVAL_FOLLOWUPS_POLICY_PATH, SqlRuleVersionLookup(sessions)
        ),
        holders=SqlScopeHolders(sessions),
        managers=store,
        people=store,
        notices=SqlNotificationRepository(sessions),
        ids=ids,
        guards=DeciderEligibility(guards={MEMORY_REVIEW: MemoryReviewGuard(), **(guards or {})}),
        members=SqlMembershipLookup(sessions),
        elsewhere=dict(elsewhere or {}),
    )


def web_push(
    settings: WorkerSettings, sessions: async_sessionmaker[AsyncSession]
) -> WebPushService | None:
    """The pushes the follow-ups send, or None where this
    deployment has them off. Only to the push services the outbound
    allow-list names, the API's subscribe check and this send's alike."""
    sender = settings.web_push_sender()
    if sender is None:
        return None
    return WebPushService(
        store=SqlPushSubscriptions(sessions),
        sender=sender,
        public_key=vapid_public_key(sender.private_key),
        allowed_hosts=frozenset(settings.outbound_allowed_hosts),
    )


def notification_preferences(
    sessions: async_sessionmaker[AsyncSession],
    clock: UtcClock,
    kinds: Sequence[tuple[NotificationKind, ...]],
) -> NotificationPreferences:
    """What each person chose about pushes, over the kinds every context
    hosted here declares."""
    return NotificationPreferences(
        kinds=NotificationKinds(*kinds),
        store=SqlNotificationPreferences(sessions),
        clock=clock,
    )


def build_registry(
    settings: WorkerSettings, telemetry: TelemetryPort | None = None
) -> ConsumerRegistry:
    """Wire the lanes this process hosts, skipping any whose infra is absent.

    ``telemetry``: the one `main` also hands `run_worker`; built here when a
    caller (a test) has none."""
    registry = ConsumerRegistry()
    clock = SystemClock()
    # Uuid7: a memory id that sorts by when it was learned makes the
    # keyset page over `created_at` stable without a second column.
    ids = Uuid7Generator()
    if telemetry is None:
        telemetry = _build_worker_telemetry(settings)

    # Every queue this process wired, with the window its jobs deserve. A queue
    # this host did not wire stays absent rather than being reaped with a
    # guessed window: the rows still exist and another process owns them, and
    # two reapers disagreeing about what counts as stale is worse than one that
    # is silent.
    reap_targets: list[ReapTarget] = []
    # What this deployment considers expired. ``None`` means nothing is pruned,
    # which is the correct default: deleting rows on a schedule nobody asked for
    # is not a safe guess.
    # What this deployment considers expired. No longer `None`: memory carries a
    # `retention_policy` per row and, until now, nothing read it — a lifecycle
    # commitment that a compliance review reads as a promise and that expired
    # nothing. The rules are a versioned artifact, not a constant, because the
    # question it answers ("how long do you keep our data") gets asked about the
    # past as well as the present.
    # Two lanes, not one: memory expires items on a per-class schedule and
    # knowledge expires documents somebody deleted, and a pass that failed would
    # otherwise take the other's work down with it.
    retention: RetentionPrunePort | None = None
    knowledge_retention: RetentionPrunePort | None = None
    partitions: RetentionPrunePort | None = None
    # Run checkpoints of finished threads, on the same policy file's
    # `checkpoints` terms. Its own lane for the same reason memory and knowledge
    # have theirs: a failing pass must not take the others down with it.
    checkpoint_retention: RetentionPrunePort | None = None
    # The spend guard's own housekeeping (Ops hardening Phase 3) — a technical
    # constant, not a legal term, so it is not on retention_policy's cadence
    # or file; see SqlSpendGuardRetention's docstring.
    spend_guard_retention: RetentionPrunePort | None = None
    # The in-app inbox's own bound: 90 days, the database's constant.
    notifications_retention: RetentionPrunePort | None = None
    # Web Push subscriptions not renewed for 90 days, the database's constant.
    push_subscriptions_retention: RetentionPrunePort | None = None
    # Channel deliveries: 90 days, never a pending one, the database's constant.
    channel_deliveries_retention: RetentionPrunePort | None = None
    # Ops hardening Phase 4. Needs object storage too, not just a database -
    # export/purge touch three buckets and the vector index alongside Postgres.
    offboarding_consumer: Callable[[], Awaitable[None]] | None = None
    # The bundles that lane writes, deleted past `offboarding_exports.retain_days`
    # (retention 1.8.0). With the lane, so only with object storage.
    offboarding_exports_retention: RetentionPrunePort | None = None
    # Superseded document versions beyond `knowledge.superseded_versions_kept`
    # (retention 1.8.0). Only with object storage: a version is its vectors,
    # its rows AND its stored file, and a host that cannot reach the file would
    # leave that half behind.
    knowledge_versions_retention: RetentionPrunePort | None = None
    sessions: async_sessionmaker[AsyncSession] | None = None
    # Filled at the seam below, read after it: each context's kinds of notice,
    # the scopes its mail-drop lane reads folders by, the guards of its
    # approval types, and the types it reminds of itself.
    notice_kinds: list[tuple[NotificationKind, ...]] = [PLATFORM_NOTIFICATION_KINDS]
    mail_folder_scopes: set[str] = set()
    approval_guards: dict[str, object] = {}
    followed_elsewhere: dict[str, FollowedElsewherePort] = {}
    # What an outbox event's handler is, by event type. A context adds its own
    # at the seam; an event with no handler is left in the table rather than
    # dropped, so adding the handler later drains the backlog.
    handlers: dict[str, EventHandler] = {}

    if settings.database_url:
        # ---- transactional outbox ----------------------------------------
        engine = create_async_engine(
            settings.database_url, pool_pre_ping=True, hide_parameters=True
        )
        sessions = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        # Runs any process of this deployment, the API included, left behind.
        reap_targets.append(
            ReapTarget(
                "worker_runs",
                SqlAbandonedRuns(sessions, clock, ids, lane=REAPER_LANE),
                timedelta(
                    seconds=load_worker_run_policy(WORKER_RUN_POLICY).stale_run_after_seconds
                ),
            )
        )
        # Remembering runs here rather than on the request that produced the
        # fact: a run that stops to decide what is worth keeping is a run someone
        # is waiting on. The handler is idempotent because the outbox delivers at
        # least once — see `dw_worker.consumers.memory`.
        # Absent without Qdrant, and absent is survivable: the memory is stored
        # and recalled either way, it simply sorts with the ones nothing has an
        # opinion about — and there are no points to purge.
        memory_vectors = _build_memory_vectors(settings)
        handlers.update(
            memory_handlers(
                MemoryService(
                    session_factory=sessions,
                    policy=MemoryWritePolicy(),
                    clock=clock,
                    id_generator=ids,
                    evidence_store=SqlEvidenceStore(clock=clock),
                    # A superseded memory's point goes with it.
                    vector_purge=memory_vectors,
                ),
                # Writes the vector that lets a later recall order a long list.
                memory_vectors,
            )
        )
        # Pinned by filename, like every other versioned artifact here: the
        # answer to a retention question has to name the version that gave it.
        # One file read once — the two sweeps are two halves of one commitment,
        # and a build where they disagreed would be a build that answers the
        # compliance question two ways.
        retention_policy = load_retention_policy(RETENTION_POLICY_PATH)
        retention = SqlMemoryRetention(
            session_factory=sessions,
            policy=retention_policy,
            clock=clock,
            vector_index=memory_vectors,
        )
        # Not retention in the sense of deleting: mostly it CREATES next
        # month's partitions, which is what keeps rows out of the DEFAULT one.
        # It shares the lane's port and cadence because it is the same kind of
        # slow housekeeping and answers the same policy file.
        partitions = SqlPartitionMaintenance(
            session_factory=sessions, policy=retention_policy, clock=clock
        )
        knowledge_retention = SqlKnowledgeRetention(
            session_factory=sessions,
            policy=retention_policy,
            clock=clock,
            # Deleting the rows without the points would leave the text of a
            # deleted document in the only store that can still return it.
            vector_index=build_vector_index(settings),
        )
        checkpoint_retention = SqlCheckpointRetention(
            session_factory=sessions, policy=retention_policy, clock=clock
        )
        spend_guard_retention = SqlSpendGuardRetention(session_factory=sessions, clock=clock)
        notifications_retention = SqlNotificationRetention(session_factory=sessions)
        push_subscriptions_retention = SqlPushSubscriptionRetention(session_factory=sessions)
        # Rows are queued whether or not this host sends them, so they are
        # pruned whether or not it does.
        channel_deliveries_retention = SqlChannelDeliveryRetention(
            session_factory=sessions,
            pending_expiry=timedelta(days=retention_policy.channel_deliveries.pending_expiry_days),
        )
        if settings.s3_endpoint_url:
            # The decided lines' vectors: one gateway for the
            # lane that writes them, the readings that search them, and the
            # retention and offboarding that delete them.
            examples = _build_examples(settings)
            offboarding_exports_retention = OffboardingExportRetention(
                exports=build_export_bucket(settings),
                audit=SqlOffboardingExportAudit(
                    session_factory=sessions, lane=OFFBOARDING_EXPORTS_LANE
                ),
                retain=timedelta(days=retention_policy.offboarding_exports.retain_days),
                policy_version=retention_policy.policy_version,
                batch_limit=retention_policy.batch_limit,
                clock=clock,
            )
            knowledge_versions_retention = SqlSupersededVersionRetention(
                session_factory=sessions,
                policy=retention_policy,
                clock=clock,
                vector_index=build_vector_index(settings),
                object_storage=build_object_storage(settings),
            )
            offboarding_consumer = build_offboarding_consumer(
                TenantOffboardingLane(
                    store=SqlTenantOffboarding(session_factory=sessions),
                    artifacts=build_object_storage(settings),
                    exports=build_export_bucket(settings),
                    attachments=build_feedback_bucket(settings),
                    vector_index=build_vector_index(settings),
                    memory_vectors=memory_vectors,
                    clock=clock,
                    example_vectors=examples,
                )
            )
        # What the dispatcher gave up on, told to the tenant's administrators: a stopped event is
        # never only a log line.
        registry.register(
            OUTBOX_ALARMS_LANE,
            build_outbox_alarms_consumer(
                OutboxAlarms(
                    events=SqlOutboxDrain(sessions, clock),
                    admins=SqlScopeHolders(sessions),
                    notices=SqlNotificationRepository(sessions),
                    max_attempts=OUTBOX_MAX_ATTEMPTS,
                )
            ),
            interval_seconds=OUTBOX_ALARMS_INTERVAL_SECONDS,
        )

    # ---- knowledge ingestion ---------------------------------------------
    # Needs a database and object storage both; without either, files are
    # staged by nobody and this lane would spin on an empty queue.
    ingest = build_ingest_components(settings)
    if ingest is not None:
        registry.register(
            "ingest",
            build_ingest_consumer(
                ingest,
                batch_size=settings.ingest_batch_size,
                lease_seconds=settings.ingest_lease_seconds,
                job_timeout_seconds=settings.ingest_job_timeout_seconds,
                heartbeat_seconds=settings.ingest_heartbeat_seconds,
            ),
            # Its jobs run side by side under a timeout of their own, a
            # setting that may be hours: the limit stays past it.
            silence_seconds=SILENCE_LIMIT_SECONDS + settings.ingest_job_timeout_seconds,
        )

    # ---- BOUNDED CONTEXT LANES REGISTER HERE -----------------------------
    # build_<context>_components(settings) → registry.register(...), and append
    # a ReapTarget per job queue the context owns. Its outbox handlers go to
    # `handlers`, its kinds of notice to `notice_kinds` (the API's wiring holds
    # the same ones), its mail-drop lane's scopes to `mail_folder_scopes`. A
    # lane that reads what a person is waiting for registers with
    # `intake=True`. A context whose graph pauses on an approval builds
    # `build_workflow_runtime(...)` and registers `APPROVAL_RESUME_LANE` with
    # `build_approval_resume_consumer`, so a decision whose process died before
    # resuming its run is taken up again.

    if sessions is not None:
        registry.register(
            "outbox",
            build_outbox_consumer(
                SqlOutboxDrain(sessions, clock),
                handlers,
                batch_size=settings.outbox_batch_size,
                max_attempts=OUTBOX_MAX_ATTEMPTS,
                telemetry=telemetry,
                clock=clock,
            ),
        )
        # Whether mail still arrives in the folders the mail-drop lanes above
        # read: a person's stopped flow is told to the
        # workspace's member admins, and counted for `DwMailFolderQuiet`.
        mail_folder_watch = build_mail_folder_watch(
            settings,
            sessions,
            scopes=frozenset(mail_folder_scopes),
            ids=ids,
        )
        if mail_folder_watch is not None:
            registry.register(
                MAIL_FOLDER_WATCH_LANE,
                build_mail_folder_watch_consumer(mail_folder_watch, telemetry, clock.now),
                interval_seconds=MAIL_FOLDER_WATCH_INTERVAL_SECONDS,
            )
        # A pending approval nobody decides, reminded to who may decide it and
        # taken further up, but those the worker's follow-ups
        # remind of by their case's own milestones.
        registry.register(
            APPROVAL_FOLLOWUPS_LANE,
            build_approval_followups_consumer(
                build_approval_followups(
                    sessions, ids=ids, guards=approval_guards, elsewhere=followed_elsewhere
                ),
                clock.now,
            ),
            interval_seconds=APPROVAL_FOLLOWUPS_INTERVAL_SECONDS,
        )

    # ---- channels ----------------------------------------------------------
    # In-app notifications out to the devices people turned push on from, where
    # this deployment has a VAPID key. Claims rows with SKIP LOCKED and holds no
    # lease, so it needs no ReapTarget: a row a dead worker held is pending
    # again the moment its transaction ends.
    if sessions is not None and (pusher := web_push(settings, sessions)) is not None:
        registry.register(
            "web_push_delivery",
            build_web_push_delivery_consumer(
                SqlChannelOutbox(sessions),
                pusher,
                notification_preferences(sessions, clock, notice_kinds),
                telemetry=telemetry,
            ),
            interval_seconds=settings.channel_delivery_interval_seconds,
        )

    # ---- periodic repair --------------------------------------------------
    # Registered last because both sweeps act on what everything above created,
    # and both are skipped when there is nothing for them to act on.
    if reap_targets:
        registry.register(
            REAPER_LANE,
            build_reaper_consumer(reap_targets, clock, telemetry),
            interval_seconds=REAP_INTERVAL_SECONDS,
        )
    if retention is not None:
        registry.register(
            "retention",
            build_retention_consumer(retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if knowledge_retention is not None:
        registry.register(
            "retention_knowledge",
            build_retention_consumer(knowledge_retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if partitions is not None:
        registry.register(
            "partitions",
            build_retention_consumer(partitions),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if checkpoint_retention is not None:
        registry.register(
            "checkpoint_retention",
            build_retention_consumer(checkpoint_retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if spend_guard_retention is not None:
        registry.register(
            "spend_guard_retention",
            build_retention_consumer(spend_guard_retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if notifications_retention is not None:
        registry.register(
            "notifications_retention",
            build_retention_consumer(notifications_retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if push_subscriptions_retention is not None:
        registry.register(
            "push_subscriptions_retention",
            build_retention_consumer(push_subscriptions_retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if channel_deliveries_retention is not None:
        registry.register(
            "channel_deliveries_retention",
            build_retention_consumer(channel_deliveries_retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if offboarding_consumer is not None:
        registry.register(
            "offboarding", offboarding_consumer, interval_seconds=OFFBOARDING_INTERVAL_SECONDS
        )
    if offboarding_exports_retention is not None:
        registry.register(
            OFFBOARDING_EXPORTS_LANE,
            build_retention_consumer(offboarding_exports_retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    if knowledge_versions_retention is not None:
        registry.register(
            KNOWLEDGE_VERSIONS_LANE,
            build_retention_consumer(knowledge_versions_retention),
            interval_seconds=RETENTION_INTERVAL_SECONDS,
        )
    return registry


async def run_worker(
    settings: WorkerSettings,
    registry: ConsumerRegistry,
    shutdown_event: asyncio.Event,
    *,
    telemetry: TelemetryPort,
    watch: LaneWatch | None = None,
) -> HungLane | None:
    """Run the lanes until told to stop. Returns the lane found hung, when
    that is why: its task is left as it stands, so the job it holds is counted
    as tried and settled by the reaper instead of handed back to hang again."""
    logger.info("worker starting, consumers=%s", sorted(registry.all()))
    await registry.run_start_checks()
    watch = watch or LaneWatch()

    async def heartbeat_loop() -> None:
        while not shutdown_event.is_set():
            beat(settings.heartbeat_file)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(
                    shutdown_event.wait(), timeout=settings.heartbeat_interval_seconds
                )

    async def consumer_loop(name: str) -> None:
        consumer = registry.all()[name]
        interval = registry.interval_for(name, settings.poll_interval_seconds)
        lane = {"lane": name}
        # This lane's calls to the model server wait in its queue at the
        # lane's priority (each lane is its own task, so its own context).
        if registry.is_intake(name):
            model_priority.set(ModelPriority.INTAKE)
        # Lane health: the start time first, so a lane that
        # never once succeeds goes stale instead of being absent; then the
        # time of each clean tick. A tick that raises or never returns leaves
        # it where it was, and `DwLaneStale` compares it with the interval.
        telemetry.set_gauge(DW_LANE_INTERVAL_SECONDS, interval, lane)
        telemetry.set_gauge(DW_LANE_LAST_OK_TIMESTAMP_SECONDS, time.time(), lane)
        silence = registry.silence_for(name, SILENCE_LIMIT_SECONDS)
        task = asyncio.current_task()

        def where() -> str:
            return standing_at(None if task is None else task.get_coro())

        while not shutdown_event.is_set():
            # One scope per tick, so a failure names the case it was at.
            with log_scope(lane=name):
                try:
                    with watch.tick(name, silence, where):
                        await consumer()
                except Exception:
                    # Broad on purpose: one lane's bad tick must not take the
                    # process down and stop every other lane with it.
                    logger.exception("consumer %s failed; backing off", name)
                else:
                    telemetry.set_gauge(DW_LANE_LAST_OK_TIMESTAMP_SECONDS, time.time(), lane)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(shutdown_event.wait(), timeout=interval)

    tasks = [asyncio.create_task(heartbeat_loop(), name="heartbeat")]
    tasks.extend(
        asyncio.create_task(consumer_loop(name), name=f"consumer:{name}") for name in registry.all()
    )
    loop = asyncio.get_running_loop()
    watch.start(lambda: loop.call_soon_threadsafe(shutdown_event.set))
    await shutdown_event.wait()
    hung = watch.hung
    stopping = [t for t in tasks if hung is None or t.get_name() != f"consumer:{hung.name}"]
    for task in stopping:
        task.cancel()
    # A lane told to stop hands back what it holds; one that does not come
    # back in time must not cost the others the seconds Docker allows.
    _, late = await asyncio.wait(stopping, timeout=STOP_WITHIN_SECONDS)
    watch.close()
    if late:
        logger.error("lanes still stopping: %s", sorted(t.get_name() for t in late))
    else:
        logger.info("worker stopped cleanly")
    return hung


async def resolve_served(settings: WorkerSettings) -> ServedWorkspace | None:
    """The company this worker serves, decided once at startup:
    deployed, the database's binding, read as `dw_app` over a connection of
    its own; elsewhere the pair the settings name. The worker records
    nothing: the API, which holds the provisioner's connection, does."""
    named = settings.named_scope()
    named_served = None if named is None else ServedWorkspace(*named)
    if not settings.is_deployed or not settings.database_url:
        return await resolve_served_workspace(
            named=named_served, deployed=settings.is_deployed, store=None
        )
    engine = create_async_engine(settings.database_url, poolclass=NullPool, hide_parameters=True)
    try:
        return await resolve_served_workspace(
            named=named_served,
            deployed=True,
            store=SqlServedWorkspace(async_sessionmaker(engine, expire_on_commit=False)),
        )
    finally:
        await engine.dispose()


def main() -> None:
    log_to_stderr(logging.INFO)
    settings = WorkerSettings()
    settings.validate_for_profile()
    served = asyncio.run(resolve_served(settings))
    settings = settings.serving(served)
    # A background thread, not the asyncio loop: prometheus_client's server
    # predates asyncio support and reads the global REGISTRY per request, so
    # starting it before the loop exists is fine — there is nothing to race.
    # No setting gates this off: metrics are wired unconditionally now (Ops
    # hardening Phase 5, see `dw_observability.otel`), and a scrape target
    # nobody points Prometheus at costs nothing.
    from prometheus_client import start_http_server

    start_http_server(settings.metrics_port)
    telemetry = ProgressTelemetry(_build_worker_telemetry(settings))
    registry = build_registry(settings, telemetry)
    shutdown_event = asyncio.Event()

    async def runner() -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):  # Windows lacks add_signal_handler
                loop.add_signal_handler(sig, shutdown_event.set)
        # Deployed, another company bound on /platform stops this process
        # cleanly, and compose's `restart: unless-stopped` starts it again on
        # the new binding. Locally nothing would restart it.
        watch: asyncio.Task[None] | None = None
        if settings.is_deployed and settings.database_url:
            watch_engine = create_async_engine(
                settings.database_url,
                pool_size=1,
                max_overflow=0,
                pool_pre_ping=True,
                hide_parameters=True,
            )
            watch = asyncio.create_task(
                watch_served_workspace(
                    SqlServedWorkspace(async_sessionmaker(watch_engine, expire_on_commit=False)),
                    built=served,
                    on_change=shutdown_event.set,
                ),
                name="served_workspace_watch",
            )
        try:
            if await run_worker(settings, registry, shutdown_event, telemetry=telemetry):
                # Now, and not by returning: closing the loop would cancel the
                # hung lane too, and wait for a thread that may never end.
                logging.shutdown()
                os._exit(EXIT_LANE_HUNG)
        finally:
            if watch is not None:
                watch.cancel()
                await asyncio.gather(watch, return_exceptions=True)
                await watch_engine.dispose()

    asyncio.run(runner())


if __name__ == "__main__":
    main()
