"""Worker composition root: wires the knowledge ingest pipeline from settings,
and the runner for the graphs a context hosts here.

Mirrors the API's knowledge wiring but on the worker side, where the parse
layer lives. Only the composition root imports concrete adapters
(Clean/Hexagonal rule); consumers receive already-wired ports.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from dw_agent_runtime.adapters.agent_turn import AgentTurnKit
from dw_agent_runtime.adapters.chat_model import ChatModelFactory
from dw_agent_runtime.adapters.checkpoint import SqlAlchemyCheckpointSaver
from dw_agent_runtime.adapters.langgraph_runner import LangGraphWorkflowRunner
from dw_agent_runtime.adapters.model_stack import (
    ModelProviderConfig,
    ModelStack,
    build_model_stack,
    gateway_chat_models,
    onprem_chat_models,
)
from dw_agent_runtime.adapters.run_store import SqlWorkerRunStore
from dw_agent_runtime.adapters.spend_guard import SqlSpendGuardStore
from dw_agent_runtime.adapters.tool_execution_store import SqlToolExecutionStore
from dw_agent_runtime.allowance import DailyAllowance
from dw_agent_runtime.approval_flow import ApproveAndResumeService
from dw_agent_runtime.autonomy import AutonomyApprovalPolicy
from dw_agent_runtime.executor import ToolExecutor
from dw_agent_runtime.model.copy import load_runtime_copy
from dw_agent_runtime.model.gateway import RoutingModelGateway
from dw_agent_runtime.model.profiles import ModelProfileRegistry
from dw_agent_runtime.model.prompts import PromptRegistry
from dw_agent_runtime.model.run_policy import load_worker_run_policy
from dw_agent_runtime.model.single_call import SingleCallModelGateway
from dw_agent_runtime.model.slots import ModelPriority
from dw_agent_runtime.registry import GraphRegistry, WorkerRegistry
from dw_agent_runtime.tool_specs import ToolSpecRegistry
from dw_agent_runtime.tools import ToolRegistry
from dw_agent_runtime.toolsets import ToolsetRegistry
from dw_kernel.net_guard import ensure_allowed_outbound_url
from dw_kernel.ports import IdGenerator, SystemClock, UtcClock, Uuid7Generator
from dw_knowledge.adapters.api_parsers import (
    DeepgramTranscriptParser,
    GatewayFileParser,
    PlaintextAttachmentParser,
)
from dw_knowledge.adapters.composite_parser import CompositeParser
from dw_knowledge.adapters.embedding_factory import build_embeddings as shared_build_embeddings
from dw_knowledge.attachment_policy import load_attachment_policy
from dw_knowledge.gateway import KnowledgeGateway
from dw_knowledge.ingest_jobs import IngestJobStore
from dw_knowledge.ports import DocumentParserPort, EmbeddingPort, ObjectStoragePort, VectorIndexPort
from dw_observability.telemetry import TelemetryPort
from dw_platform.adapters.clamd import malware_scanner
from dw_platform.adapters.persistence.tenant_plan import SqlTenantPlan
from dw_platform.adapters.persistence.uow import SqlPlatformUnitOfWorkFactory
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.malware import MalwareScanPort
from dw_platform.domain.entities import Plan
from dw_worker.settings import WorkerSettings

if TYPE_CHECKING:
    from minio import Minio

    from dw_knowledge.adapters.minio_storage import MinioObjectStorageAdapter

# The image sets DW_REPO_ROOT=/app; outside a container the checkout root is
# four levels up from this file.
REPO_ROOT = Path(os.environ.get("DW_REPO_ROOT", str(Path(__file__).resolve().parents[4])))
ATTACHMENT_POLICY = "attachment_ingest@1.1.0.yaml"


@dataclass
class IngestComponents:
    engine: AsyncEngine
    gateway: KnowledgeGateway
    job_store: IngestJobStore
    parser: DocumentParserPort
    object_storage: ObjectStoragePort
    # Reads each file's bytes before the parser does.
    scanner: MalwareScanPort


def _build_minio_client(settings: WorkerSettings) -> Minio:
    from minio import Minio

    assert settings.s3_endpoint_url is not None
    endpoint = settings.s3_endpoint_url.replace("http://", "").replace("https://", "")
    return Minio(
        endpoint,
        access_key=settings.s3_access_key or "",
        secret_key=settings.s3_secret_key or "",
        secure=settings.s3_endpoint_url.startswith("https://"),
    )


def build_object_storage(settings: WorkerSettings) -> ObjectStoragePort:
    """Public: a context's own lane may stage artifacts in the same bucket."""
    from dw_knowledge.adapters.minio_storage import MinioObjectStorageAdapter

    return MinioObjectStorageAdapter(
        client=_build_minio_client(settings), bucket=settings.s3_bucket
    )


def build_artifact_store(settings: WorkerSettings) -> MinioObjectStorageAdapter:
    """The same bucket as `build_object_storage`, typed as its adapter: Sales'
    file lane lists it by time, which no port of the
    knowledge context offers."""
    from dw_knowledge.adapters.minio_storage import MinioObjectStorageAdapter

    return MinioObjectStorageAdapter(
        client=_build_minio_client(settings), bucket=settings.s3_bucket
    )


def build_export_bucket(settings: WorkerSettings) -> ObjectStoragePort:
    """Tenant offboarding's export destination — the `dw-exports` bucket
    already used elsewhere, not a new one made for this feature."""
    from dw_knowledge.adapters.minio_storage import MinioObjectStorageAdapter

    return MinioObjectStorageAdapter(
        client=_build_minio_client(settings), bucket=settings.s3_bucket_exports
    )


def build_feedback_bucket(settings: WorkerSettings) -> ObjectStoragePort:
    """The bucket the API's feedback screenshots were written to before the
    feedback routes were deleted: offboarding still reads
    and deletes a leaving tenant's screenshots from it, through
    `dw_knowledge`'s generic adapter (see
    `dw_worker.consumers.offboarding.BucketPort`'s docstring)."""
    from dw_knowledge.adapters.minio_storage import MinioObjectStorageAdapter

    return MinioObjectStorageAdapter(
        client=_build_minio_client(settings), bucket=settings.feedback_bucket
    )


def build_embeddings(settings: WorkerSettings) -> EmbeddingPort:
    """Public because two lanes need it: knowledge ingestion, and the memory
    index. Built by `dw_knowledge`'s one builder, the one the API embeds
    questions with, so "which model embeds this deployment's text" has a
    single answer: the `embedding` route of the configured model profile.
    """
    profiles = ModelProfileRegistry()
    profiles.load_directory(REPO_ROOT / "configs" / "models")
    # A server of its own when the chat server embeds nothing (the model server).
    embed_url = settings.onprem_embedding_base_url or settings.onprem_model_base_url
    embed_key = None if settings.onprem_embedding_base_url else settings.onprem_model_api_key
    return shared_build_embeddings(
        settings.embedding_provider,
        profiles.resolve(settings.model_profile).embedding,
        base_url=settings.openai_base_url,
        api_key=settings.openai_api_key,
        profile_id=settings.model_profile,
        # Guarded as the chat routes on the same server are (`model_stack`).
        onprem_base_url=(
            ensure_allowed_outbound_url(
                embed_url,
                allow_private=not settings.is_deployed,
                allowed_hosts=tuple(settings.outbound_allowed_hosts),
            )
            if embed_url
            else None
        ),
        onprem_api_key=embed_key or None,
    )


def build_vector_index(settings: WorkerSettings) -> VectorIndexPort:
    if settings.qdrant_url:
        from qdrant_client import AsyncQdrantClient

        from dw_knowledge.adapters.qdrant_index import QdrantVectorIndexAdapter

        return QdrantVectorIndexAdapter(
            client=AsyncQdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key),
            collection=settings.qdrant_collection,
        )
    from dw_knowledge.adapters.memory_index import InMemoryVectorIndexAdapter

    return InMemoryVectorIndexAdapter()


def build_parser(settings: WorkerSettings) -> DocumentParserPort:
    """Route by extension: plaintext in process, everything else to an API.

    Public because a context's own lane reads PDFs through the same parser: a
    report an agent fetches and the same report a person uploads must chunk
    identically, or a search returns two shapes of one document.

    Order matters only in that each parser answers `supports` for its own kinds;
    the policy is the single place that decides which kind a file is.
    """
    policy = load_attachment_policy(REPO_ROOT / "configs" / "policies" / ATTACHMENT_POLICY)
    readable = policy.readable(
        file_api=bool(settings.openai_base_url and settings.openai_api_key),
        transcription=bool(settings.deepgram_api_key),
    )
    parsers: list[DocumentParserPort] = [PlaintextAttachmentParser(policy=readable)]

    if readable.document_extensions:
        parsers.append(
            GatewayFileParser(
                base_url=settings.openai_base_url,
                api_key=settings.openai_api_key,
                model=settings.extraction_model,
                policy=policy,
            )
        )
    if readable.audio_extensions:
        parsers.append(DeepgramTranscriptParser(api_key=settings.deepgram_api_key, policy=policy))
    # A missing key is not silently a missing format: the upload door refuses
    # the file by the same `readable` answer, and a job queued another way is
    # failed by CompositeParser with that reason, which the page shows.
    return CompositeParser(parsers=parsers)


def build_ingest_components(settings: WorkerSettings) -> IngestComponents | None:
    """Return wired ingest components, or ``None`` if infra is not configured."""
    if not (settings.database_url and settings.s3_endpoint_url):
        return None

    # hide_parameters: scripts/verify_invariants.py check 4.
    engine = create_async_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    clock = SystemClock()
    id_generator = Uuid7Generator()
    storage = build_object_storage(settings)

    gateway = KnowledgeGateway(
        session_factory=session_factory,
        vector_index=build_vector_index(settings),
        embeddings=build_embeddings(settings),
        object_storage=storage,
        clock=clock,
        id_generator=id_generator,
    )
    job_store = IngestJobStore(
        session_factory=session_factory,
        clock=clock,
        id_generator=id_generator,
        retry_backoff_seconds=settings.ingest_retry_backoff_seconds,
    )
    return IngestComponents(
        engine=engine,
        gateway=gateway,
        job_store=job_store,
        parser=build_parser(settings),
        object_storage=storage,
        scanner=malware_scanner(
            settings.malware_scan,
            host=settings.clamd_host,
            port=settings.clamd_port,
            deployed=settings.is_deployed,
        ),
    )


# The recorded answers the mock provider replays, the directory the API reads.
MOCK_MODEL_FIXTURES = REPO_ROOT / "evals" / "fixtures" / "mock_model"


def model_provider_config(settings: WorkerSettings) -> ModelProviderConfig:
    """This process's settings, read for the model builder the API uses too."""
    return ModelProviderConfig(
        provider=settings.model_provider,
        model_profile=settings.model_profile,
        profile=settings.profile,
        is_deployed=settings.is_deployed,
        openai_api_key=settings.openai_api_key or None,
        openai_base_url=settings.openai_base_url or None,
        openai_structured_mode=settings.openai_structured_mode,
        openai_strict_schema=settings.openai_strict_schema,
        outbound_allowed_hosts=tuple(settings.outbound_allowed_hosts),
        onprem_base_url=settings.onprem_model_base_url or None,
        onprem_api_key=settings.onprem_model_api_key or None,
        decision_base_url=settings.decision_base_url or None,
        decision_api_key=settings.decision_api_key or None,
        decision_model=settings.decision_model,
        onprem_model_name=settings.onprem_model_name or None,
        # Nobody waits on a lane's call unless the lane says so (`main.py`,
        # `INTAKE_LANES`).
        model_queue_url=settings.redis_url,
        onprem_slots=settings.onprem_model_slots,
        model_priority=ModelPriority.BACKGROUND,
    )


def build_model_stack_for(
    settings: WorkerSettings,
    sessions: async_sessionmaker[AsyncSession],
    *,
    clock: UtcClock,
    telemetry: TelemetryPort,
) -> ModelStack:
    """The worker's model gateway, spend ledger and usage recorders, built by
    the same `build_model_stack` the API builds its own with: the profiles,
    the shipped prompts, the daily spend guard. A chat command's model call
    therefore spends against the same per-run ceiling and the same daily
    guard as a request's."""
    profiles = ModelProfileRegistry()
    profiles.load_directory(REPO_ROOT / "configs" / "models")
    prompts = PromptRegistry()
    prompts.load_directory(REPO_ROOT / "configs" / "prompts")
    return build_model_stack(
        model_provider_config(settings),
        profiles=profiles,
        prompts=prompts,
        session_factory=sessions,
        clock=clock,
        telemetry=telemetry,
        mock_fixtures_dir=MOCK_MODEL_FIXTURES,
    )


# ---- graphs this process hosts ---------------------------------------------

# Pinned like the API pins them (`dw_api.bootstrap.paths`): the stale-run rule
# both processes' runs are held to, and the release a run records. A test
# holds the two pins together (`test_worker_sales_settings.py`).
WORKER_RUN_POLICY = REPO_ROOT / "configs" / "policies" / "worker_runs@1.1.0.yaml"
# The words a tool's description and a failed tool call are framed in, as the
# API frames them (`dw_api.bootstrap.paths.RUNTIME_COPY_CONFIG`).
RUNTIME_COPY = REPO_ROOT / "configs" / "copy" / "runtime@1.7.0.yaml"
_RELEASE_MANIFEST_REF = REPO_ROOT / "contracts" / "release" / "manifest.ref"


def release_manifest_ref() -> str:
    """The content-addressed release this process serves; every run records it.
    Absent only in an unreleased development tree."""
    if _RELEASE_MANIFEST_REF.exists():
        return _RELEASE_MANIFEST_REF.read_text(encoding="utf-8").strip()
    return "unreleased"


@dataclass(frozen=True)
class WorkflowRuntime:
    """Where a context registers the graphs this process hosts, the runner
    that starts their runs, and the approvals those runs pause on."""

    graphs: GraphRegistry
    workers: WorkerRegistry
    runner: LangGraphWorkflowRunner
    approval_flow: ApproveAndResumeService
    # The process's model gateway, the one whose ledger the runner frees: a
    # context's step that reads a document through a model calls this one.
    gateway: RoutingModelGateway
    # The same gateway for a call made with no run around it (a template
    # drafted from an outbox event): the plan's daily allowance checked by
    # the runner's own rule before the call, the ledger entry freed after.
    one_call: SingleCallModelGateway
    # What a context builds an agent turn with (a reading with read-only
    # tools): None without a model server of the
    # deployment's own, whose chat route is the only one a turn talks to.
    agent_turns: AgentTurnKit | None = None
    # The same, over the OpenAI-compatible gateway: for a worker whose profile routes
    # its chat there (fictional mail only). None without the gateway's
    # URL and key. Never offered an `onprem` route, so the worker's input cannot reach it.
    gateway_agent_turns: AgentTurnKit | None = None


def build_workflow_runtime(
    settings: WorkerSettings,
    sessions: async_sessionmaker[AsyncSession],
    *,
    clock: UtcClock,
    ids: IdGenerator,
    telemetry: TelemetryPort,
    plans: Mapping[str, Plan] = DEFAULT_PLANS,
) -> WorkflowRuntime:
    """A runner as the API builds its own, for a context whose graph runs here.

    Runs, checkpoints and approvals are PostgreSQL rows, so a run started in
    this process is a run like any other: counted against the tenant's plan
    where it begins (`allowance`, the daily spend guard beside it), recorded
    with this release, and resumable by either process that registered its
    graph. The per-run ledger is the one this process's model gateway holds
    (`build_model_stack_for`), not a second one. No approval prefix is made
    strict here beyond what a context registers: this process decides no
    approval through this flow.

    ``plans`` is the plan catalogue the runner counts a run against. The default is
    the platform's; a local demo composition may pass its own, a deployment
    never does.
    """
    stack = build_model_stack_for(settings, sessions, clock=clock, telemetry=telemetry)
    uow_factory = SqlPlatformUnitOfWorkFactory(sessions)
    # ONE approval policy for the process: the runner stamps its version on
    # every run, and a tool executor decides with the same one.
    approval_policy = AutonomyApprovalPolicy()
    run_store = SqlWorkerRunStore(
        sessions,
        stale_run_after_seconds=load_worker_run_policy(WORKER_RUN_POLICY).stale_run_after_seconds,
    )
    graphs = GraphRegistry()
    workers = WorkerRegistry(graph_registry=graphs)
    runner = LangGraphWorkflowRunner(
        worker_registry=workers,
        graph_registry=graphs,
        checkpoint_saver=SqlAlchemyCheckpointSaver(sessions),
        run_store=run_store,
        uow_factory=uow_factory,
        clock=clock,
        id_generator=ids,
        allowance=PlanEntitlementService(plans),
        budget=stack.budget,
        approval_policy=approval_policy,
        release_manifest_ref=release_manifest_ref(),
        telemetry=telemetry,
        spend_store=SqlSpendGuardStore(session_factory=sessions),
    )
    approval_flow = ApproveAndResumeService(
        uow_factory=uow_factory,
        runner=runner,
        run_store=run_store,
        clock=clock,
        id_generator=ids,
    )
    one_call = stack.one_call(
        DailyAllowance(
            allowance=runner.allowance,
            runs=run_store,
            spend=runner.spend_store,
            clock=clock,
            # Its callers are lanes, whose contexts name no plan of the tenant's.
            plans=SqlTenantPlan(sessions),
        )
    )
    config = model_provider_config(settings)
    copy = load_runtime_copy(RUNTIME_COPY)
    tool_specs = ToolSpecRegistry(copy=copy)
    tool_specs.load_directory(REPO_ROOT / "configs" / "tools")
    toolsets = ToolsetRegistry()
    toolsets.load_directory(REPO_ROOT / "configs" / "toolsets")

    def turn_kit(chat_models: ChatModelFactory | None) -> AgentTurnKit | None:
        """A kit over one server's chat models; each has its own tool registry, so
        what a context registers on one is never offered through the other."""
        if chat_models is None:
            return None
        tools = ToolRegistry()
        return AgentTurnKit(
            chat_models=chat_models,
            tools=tools,
            executor=ToolExecutor(
                registry=tools,
                execution_store=SqlToolExecutionStore(sessions),
                uow_factory=uow_factory,
                clock=clock,
                id_generator=ids,
                approval_policy=approval_policy,
                telemetry=telemetry,
            ),
            tool_specs=tool_specs,
            toolsets=toolsets,
            prompts=stack.gateway.prompts,
            copy=copy,
            budget=stack.budget,
            profiles=stack.gateway.profiles,
        )

    agent_turns = turn_kit(onprem_chat_models(config, stack.gateway.profiles))
    gateway_agent_turns = turn_kit(gateway_chat_models(config, stack.gateway.profiles))
    return WorkflowRuntime(
        graphs,
        workers,
        runner,
        approval_flow,
        stack.gateway,
        one_call,
        agent_turns,
        gateway_agent_turns,
    )
