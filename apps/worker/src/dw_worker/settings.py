"""Worker process settings."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Literal, Self

from pydantic import (
    AliasChoices,
    Field,
    PrivateAttr,
    SecretStr,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from dw_agent_runtime.model.profiles import DEFAULT_PROFILE_ID
from dw_knowledge.contracts import DEFAULT_COLLECTION
from dw_knowledge.ingest_jobs import (
    DEFAULT_HEARTBEAT_SECONDS,
    DEFAULT_JOB_TIMEOUT_SECONDS,
    DEFAULT_LEASE_SECONDS,
    DEFAULT_RETRY_BACKOFF_SECONDS,
)
from dw_platform.adapters.web_push import PyWebPushSender, WebPushSwitch, web_push_sender
from dw_platform.application.malware import MalwareScanMode
from dw_platform.application.served_workspace import ServedWorkspace

# Mirrors dw_api.settings: the same four profiles, and the same rule that
# anything forbidden in production is forbidden in UAT, because the difference
# between them is who a mistake reaches, not how strict the configuration is.
Profile = Literal["local", "test", "uat", "production"]
DEPLOYED_PROFILES: frozenset[str] = frozenset({"uat", "production"})
# The mailbox variables, by every name a value may arrive under.


class WorkerSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DW_WORKER_",
        extra="ignore",
        populate_by_name=True,
    )

    profile: Profile = Field(
        default="local",
        validation_alias=AliasChoices("DW_WORKER_PROFILE", "DW_API_PROFILE"),
    )

    # The cache the API reads a source page from: the worker reads a new case's pages
    # into it ahead of the person who opens them. Absent → no
    # reading ahead; the API reads each page when it is opened.
    redis_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKER_REDIS_URL", "REDIS_URL"),
    )

    # Where configs/, evals/fixtures/ and the rest of the repo live. In dev this
    # is the source tree; the image ships them at /app and sets DW_REPO_ROOT.
    repo_root: Path = Field(
        default=Path(__file__).resolve().parents[4],
        validation_alias=AliasChoices("DW_WORKER_REPO_ROOT", "DW_REPO_ROOT"),
    )

    heartbeat_file: Path = Path("/tmp/dw-worker-heartbeat")  # nosec B108  # container liveness probe path
    heartbeat_interval_seconds: float = Field(default=5.0, gt=0, le=60)
    poll_interval_seconds: float = Field(default=1.0, gt=0, le=60)
    # How often the `web_push_delivery` lane looks for notifications to push.
    # Thirty seconds: a push trails its in-app notification by at most that.
    channel_delivery_interval_seconds: float = Field(default=30.0, ge=5, le=3600)

    # Prometheus scrape target for this process (Ops hardening Phase 5). 9464
    # is the OTel/Prometheus exporter's own convention default; dw-api has no
    # equivalent setting because it serves `/metrics` on its existing HTTP port.
    metrics_port: int = Field(default=9464, ge=1, le=65535)

    # Infrastructure for the knowledge ingest consumer (B5). When database_url /
    # s3_endpoint_url are unset, the consumer is skipped (heartbeat-only worker).
    # database_url takes no alias: DW_DATABASE_URL names the migrator connection,
    # which holds BYPASSRLS and would disable every row-level policy silently.
    # The other fields still accept the plain env vars compose already provides.
    database_url: str | None = None
    qdrant_url: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_WORKER_QDRANT_URL", "QDRANT_URL")
    )
    # Required when the server enforces QDRANT__SERVICE__API_KEY (shared dev
    # server override); None keeps plain local Qdrant working.
    qdrant_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKER_QDRANT_API_KEY", "QDRANT_API_KEY"),
    )
    s3_endpoint_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKER_S3_ENDPOINT_URL", "S3_ENDPOINT_URL"),
    )
    s3_access_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKER_S3_ACCESS_KEY", "MINIO_ROOT_USER"),
    )
    s3_secret_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKER_S3_SECRET_KEY", "MINIO_ROOT_PASSWORD"),
    )
    s3_bucket: str = Field(
        default="dw-artifacts",
        validation_alias=AliasChoices("DW_WORKER_S3_BUCKET", "S3_BUCKET_ARTIFACTS"),
    )
    # Tenant offboarding's export destination — the bucket already exists
    # (infra/compose/docker-compose.yml's minio-setup), matched here rather
    # than a new one made for this feature.
    s3_bucket_exports: str = Field(
        default="dw-exports",
        validation_alias=AliasChoices("DW_WORKER_S3_BUCKET_EXPORTS", "S3_BUCKET_EXPORTS"),
    )

    # Which Qdrant alias this process reads and writes. Behind it is a
    # collection named by its embedding model: moving to a different model is
    # a rebuild that moves the alias (scripts/knowledge_reindex.py), and a
    # process with another model or width is refused rather than resolved.
    # The bucket the feedback screenshots went to before those routes were
    # deleted: offboarding still exports and purges what a tenant left there.
    feedback_bucket: str = Field(
        default="feedback", validation_alias=AliasChoices("DW_WORKER_FEEDBACK_BUCKET")
    )

    qdrant_collection: str = Field(
        default=DEFAULT_COLLECTION,
        validation_alias=AliasChoices("DW_WORKER_QDRANT_COLLECTION", "QDRANT_COLLECTION"),
    )

    # "hash" (offline default) | "openai_compatible" (the configured gateway;
    # model and width come from the profile below). Anything else is refused
    # at startup rather than quietly read as "hash".
    embedding_provider: str = Field(
        default="hash", validation_alias=AliasChoices("DW_WORKER_EMBEDDING_PROVIDER")
    )
    model_profile: str = Field(
        default=DEFAULT_PROFILE_ID,
        validation_alias=AliasChoices("DW_WORKER_MODEL_PROFILE", "DW_API_MODEL_PROFILE"),
    )
    # Observability → Langfuse (OTLP). Empty = NullTelemetry (no export). Same four
    # knobs api/chat read, so every research/scoring/news run traces to one project.
    otel_endpoint: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKER_OTEL_ENDPOINT", "OTEL_EXPORTER_OTLP_ENDPOINT"),
    )
    langfuse_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("DW_WORKER_LANGFUSE_ENABLED", "LANGFUSE_ENABLED"),
    )
    langfuse_host: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_WORKER_LANGFUSE_HOST", "LANGFUSE_HOST")
    )
    langfuse_public_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKER_LANGFUSE_PUBLIC_KEY", "LANGFUSE_PUBLIC_KEY"),
    )
    langfuse_secret_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKER_LANGFUSE_SECRET_KEY", "LANGFUSE_SECRET_KEY"),
    )
    openai_base_url: str = Field(
        default="", validation_alias=AliasChoices("DW_WORKER_OPENAI_BASE_URL", "OPENAI_BASE_URL")
    )
    openai_api_key: str = Field(
        default="", validation_alias=AliasChoices("DW_WORKER_OPENAI_API_KEY", "OPENAI_API_KEY")
    )
    # The model server the deployment runs itself (provider ``onprem``), read
    # under the same names the API reads it, so the worker's mailbox lane and the
    # run a person asked for read a description on the same model.
    onprem_model_base_url: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DW_WORKER_ONPREM_MODEL_BASE_URL",
            "DW_API_ONPREM_MODEL_BASE_URL",
            "DW_ONPREM_MODEL_BASE_URL",
        ),
    )
    onprem_model_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DW_WORKER_ONPREM_MODEL_API_KEY",
            "DW_API_ONPREM_MODEL_API_KEY",
            "DW_ONPREM_MODEL_API_KEY",
        ),
    )
    # The decision model that scores a reading whose server gives no token
    # probabilities, read under the API's names too.
    decision_base_url: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DW_WORKER_DECISION_BASE_URL", "DW_API_DECISION_BASE_URL", "DW_DECISION_BASE_URL"
        ),
    )
    decision_api_key: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DW_WORKER_DECISION_API_KEY", "DW_API_DECISION_API_KEY", "DW_DECISION_API_KEY"
        ),
    )
    decision_model: str = Field(
        default="nvidia-nemotron-3.5-decision-8b",
        min_length=1,
        validation_alias=AliasChoices(
            "DW_WORKER_DECISION_MODEL", "DW_API_DECISION_MODEL", "DW_DECISION_MODEL"
        ),
    )
    # As the API's: the name that server serves its model under, where it is
    # not the profile's. Empty: the profile's.
    onprem_model_name: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DW_WORKER_ONPREM_MODEL_NAME",
            "DW_API_ONPREM_MODEL_NAME",
            "DW_ONPREM_MODEL_NAME",
        ),
    )
    # The requests that server answers at once (the model server's `--parallel`), for the
    # queue every process's calls to it wait in, held in `redis_url`
    # (`dw_agent_runtime.model.slots`). Keep equal to the server's own.
    onprem_model_slots: int = Field(
        default=1,
        ge=1,
        le=64,
        validation_alias=AliasChoices(
            "DW_WORKER_ONPREM_MODEL_SLOTS", "DW_API_ONPREM_MODEL_SLOTS", "DW_ONPREM_MODEL_SLOTS"
        ),
    )
    # As the API's: the embedding route's server when the chat server serves
    # none (the model server). Unset, the chat server embeds; set, this one, keyless.
    onprem_embedding_base_url: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DW_WORKER_ONPREM_EMBEDDING_BASE_URL",
            "DW_API_ONPREM_EMBEDDING_BASE_URL",
            "DW_ONPREM_EMBEDDING_BASE_URL",
        ),
    )
    # The structured-output model a chat command reads a message with. Same
    # names and defaults the API reads, mapped onto the one builder both
    # processes use (`dw_agent_runtime.adapters.model_stack`, through
    # `dw_worker.composition.build_model_stack_for`), which refuses "mock" in
    # a deployed profile.
    model_provider: str = Field(
        default="mock",
        validation_alias=AliasChoices(
            "DW_WORKER_MODEL_PROVIDER", "DW_API_MODEL_PROVIDER", "DW_MODEL_PROVIDER"
        ),
    )
    openai_structured_mode: str = Field(
        default="json_schema",
        validation_alias=AliasChoices(
            "DW_WORKER_OPENAI_STRUCTURED_MODE", "DW_API_OPENAI_STRUCTURED_MODE"
        ),
    )
    openai_strict_schema: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "DW_WORKER_OPENAI_STRICT_SCHEMA", "DW_API_OPENAI_STRICT_SCHEMA"
        ),
    )
    outbound_allowed_hosts: list[str] = Field(
        default=[],
        validation_alias=AliasChoices(
            "DW_WORKER_OUTBOUND_ALLOWED_HOSTS", "DW_API_OUTBOUND_ALLOWED_HOSTS"
        ),
    )
    # --- web push ---
    # On: a person may turn pushes on from their profile, and the worker
    # pushes their reminders to the phone. The VAPID private key comes from
    # the deployment's secrets only (never the repository); the API derives
    # the public key the browser subscribes with from it, the worker signs
    # with it, so one value serves both. The subject is who runs the
    # deployment (``mailto:`` or ``https:``), as the push services ask. A
    # deployed profile with pushes on refuses to start without both. Unset,
    # pushes are on where the private key is set and off where it is not; `true`/`false` decide
    # whatever the key.
    web_push_enabled: WebPushSwitch = Field(
        default=None, validation_alias=AliasChoices("DW_WEB_PUSH_ENABLED")
    )
    web_push_vapid_private_key: SecretStr = Field(
        default=SecretStr(""), validation_alias=AliasChoices("DW_WEB_PUSH_VAPID_PRIVATE_KEY")
    )
    web_push_subject: str = Field(default="", validation_alias=AliasChoices("DW_WEB_PUSH_SUBJECT"))

    # Reads uploaded documents and images. Verified per modality, not chosen by
    # tier: gpt-4.1-mini reads a PDF correctly through this gateway but does NOT
    # receive images - asked the colour of a solid blue square it answered
    # "Green", and asked to transcribe one it invented a book cover. A model
    # that cannot see the image still answers, so this is only ever caught by
    # asking it something the image alone can answer.
    extraction_model: str = Field(
        default="gpt-5.6-luna", validation_alias=AliasChoices("DW_WORKER_EXTRACTION_MODEL")
    )
    deepgram_api_key: str = Field(
        default="", validation_alias=AliasChoices("DW_WORKER_DEEPGRAM_API_KEY", "DEEPGRAM_API_KEY")
    )

    # Jobs drained concurrently per tick. More than one because a single slow
    # file must not hold up every other tenant's uploads.
    ingest_batch_size: int = Field(default=4, ge=1, le=16)
    # How long a claim is held. Must exceed the job timeout below, or a second
    # worker takes over a job the first is still running.
    ingest_lease_seconds: int = Field(default=DEFAULT_LEASE_SECONDS, ge=60, le=7200)
    # No longer capped by the lease: the consumer renews the lease on a
    # heartbeat, so this is the budget for the work itself. A four-hour customer
    # meeting is a real recording and needs tens of minutes end to end.
    ingest_job_timeout_seconds: float = Field(default=DEFAULT_JOB_TIMEOUT_SECONDS, gt=0, le=21600)
    ingest_heartbeat_seconds: float = Field(default=DEFAULT_HEARTBEAT_SECONDS, gt=0, le=3600)
    ingest_retry_backoff_seconds: float = Field(
        default=DEFAULT_RETRY_BACKOFF_SECONDS, gt=0, le=3600
    )

    # Outbox events are cheap to dispatch, so a batch keeps an import of many
    # accounts from taking one poll tick each.
    outbox_batch_size: int = Field(default=8, ge=1, le=64)
    # How many attempts an event gets is not a setting: the admin page that
    # lists what spent them reads the same `OUTBOX_MAX_ATTEMPTS`.

    @field_validator("embedding_provider", mode="before")
    @classmethod
    def _blank_means_unset(cls, value: object, info: ValidationInfo) -> object:
        """Compose reads ``${X:-default}``, so a blank line in .env is "unset" in
        a container; the same .env on the host must not mean something else."""
        if value == "" and info.field_name is not None:
            return cls.model_fields[info.field_name].default
        return value

    # --- The company this deployment serves ---
    # The one (tenant, workspace) the workers serve, read the way the API
    # reads it (`ApiSettings.served_scope`): the same variables, locally
    # the same first-login tenant and workspace, and deployed the database's
    # binding. Two processes bound to two different mailboxes
    # would be a lane processing mail nobody sees.
    served_tenant_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_TENANT_ID", "DW_API_TENANT_ID"),
    )
    served_workspace_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_WORKSPACE_ID", "DW_API_WORKSPACE_ID"),
    )

    @field_validator("served_tenant_id", "served_workspace_id", mode="before")
    @classmethod
    def _served_scope_blank_is_unset(cls, value: object) -> object:
        # As the API's: compose passes an unset variable as "".
        return None if value == "" else value

    default_tenant_id: str = Field(
        default="d6b43d0e-c3c6-5dbc-bc08-150621bd9a5d",
        validation_alias=AliasChoices("DW_WORKER_DEFAULT_TENANT_ID", "DW_API_DEFAULT_TENANT_ID"),
    )
    default_workspace_id: str = Field(
        default="64764894-718d-5558-ba17-9a2949214063",
        validation_alias=AliasChoices(
            "DW_WORKER_DEFAULT_WORKSPACE_ID", "DW_API_DEFAULT_WORKSPACE_ID"
        ),
    )

    # The one folder every DW's mail arrives in: every
    # person's flow writes their Inbox's `.eml` files into a subfolder named
    # by their own address, and each DW's lane reads the folders of the
    # members holding its scope (`dw_platform.application.drop_folder`).
    # Mounted read-only into this container alone. Unnamed,
    # nothing reads a folder.
    mail_drop_dir: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_MAIL_DROP_DIR")
    )

    # The share holding each person's outbox folder, written by this
    # container alone: one folder and one flow per person, whichever context
    # sends. Unnamed, nothing is sent.
    outbox_dir: str | None = Field(default=None, validation_alias=AliasChoices("DW_OUTBOX_DIR"))

    # --- The malware scanner ---
    # `clamd`: every attachment is scanned by the `clamav` compose service
    # before anything reads it. `off`: no scan, the deployment's own
    # decision, allowed deployed: each file's verdict says "not
    # scanned", never clean. `skip`:
    # files are handed over unscanned, for a host-run local process that
    # cannot reach a scanner publishing no port; refused in a deployed profile
    # (`dw_platform.adapters.clamd.malware_scanner`, the one rule both
    # processes read). Any other value refuses to start.
    malware_scan: MalwareScanMode = Field(
        default="clamd", validation_alias=AliasChoices("DW_MALWARE_SCAN")
    )
    clamd_host: str = Field(default="clamav", validation_alias=AliasChoices("DW_CLAMD_HOST"))
    clamd_port: int = Field(default=3310, validation_alias=AliasChoices("DW_CLAMD_PORT"))

    # The served pair once resolved at startup (`serving`); until then the
    # settings' own (`named_scope`).
    _served: tuple[uuid.UUID, uuid.UUID] | None = PrivateAttr(default=None)
    _resolved: bool = PrivateAttr(default=False)

    def served_scope(self) -> tuple[uuid.UUID, uuid.UUID] | None:
        """The one (tenant, workspace) the workers serve, or None, as the
        API's: the pair resolved at startup where `serving` gave one,
        otherwise the settings' own pair (`named_scope`)."""
        if self._resolved:
            return self._served
        return self.named_scope()

    def serving(self, served: ServedWorkspace | None) -> Self:
        """A copy of these settings for a process serving ``served``. A context
        whose connection is pinned to one company compares the two in its own
        wiring, and stays unconnected where they differ (fail closed)."""
        copy = self.model_copy()
        copy._served = None if served is None else served.pair()
        copy._resolved = True
        return copy

    def named_scope(self) -> tuple[uuid.UUID, uuid.UUID] | None:
        """The pair these settings name, or None.

        Named explicitly, it is that pair in any profile. Unnamed, a deployed
        profile has none, and local/test fall back to the first-login tenant
        and workspace, where the demo personas live.
        """
        if self.served_tenant_id is not None:
            if self.served_workspace_id is None:
                raise RuntimeError("DW_TENANT_ID needs DW_WORKSPACE_ID beside it")
            return uuid.UUID(self.served_tenant_id), uuid.UUID(self.served_workspace_id)
        if self.is_deployed:
            return None
        return uuid.UUID(self.default_tenant_id), uuid.UUID(self.default_workspace_id)

    @model_validator(mode="after")
    def _the_heartbeat_outruns_the_lease(self) -> WorkerSettings:
        """Caught at startup, because the failure mode is a silent double bill.

        The job budget used to be capped by the lease, which capped every upload
        at the shortest lease anybody would wait out - and a customer meeting
        runs three or four hours. The consumer now renews the lease while it
        works, so the budget is free and this is the invariant that replaces it:
        a heartbeat slower than the lease renews nothing. The lease lapses
        between beats, a second worker claims a job the first is still running,
        and the same file is parsed and transcribed twice - both writes landing
        on the same deterministic document id, so nothing downstream looks wrong.
        """
        if self.ingest_heartbeat_seconds >= self.ingest_lease_seconds:
            raise RuntimeError(
                "DW_WORKER_INGEST_HEARTBEAT_SECONDS must be shorter than "
                "DW_WORKER_INGEST_LEASE_SECONDS"
            )
        return self

    @property
    def is_deployed(self) -> bool:
        """True for profiles real people's data flows through."""
        return self.profile in DEPLOYED_PROFILES

    def web_push_sender(self) -> PyWebPushSender | None:
        """The push sender this deployment configures, or None where pushes
        are off (`dw_platform.adapters.web_push.web_push_sender`)."""
        return web_push_sender(
            enabled=self.web_push_enabled,
            private_key=self.web_push_vapid_private_key.get_secret_value(),
            subject=self.web_push_subject,
            deployed=self.is_deployed,
        )

    def validate_for_profile(self) -> None:
        """Fail fast on configurations that must never reach a deployed profile."""
        # Pushes on with no key: refused when deployed, off when local.
        self.web_push_sender()
        if not self.is_deployed:
            return
        if not self.database_url:
            raise RuntimeError(f"a database is required in the {self.profile} profile")
        # Whichever company the database binds, this process may read its
        # mailbox: neither is allowed deployed, company or not.
        if self.malware_scan == "skip":
            raise RuntimeError(
                f"unscanned attachments are forbidden in the {self.profile} profile:"
                " DW_MALWARE_SCAN=skip"
            )
        if self.embedding_provider == "hash":
            raise RuntimeError(
                "the hash embedding provider carries no meaning and is forbidden in the "
                f"{self.profile} profile - configure 'openai_compatible'"
            )
        if not self.qdrant_url:
            raise RuntimeError(
                f"a vector store is required in the {self.profile} profile - "
                "the in-memory index is not durable"
            )
