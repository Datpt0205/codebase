"""Runtime settings; secrets only via environment (never hardcoded)."""

from __future__ import annotations

import uuid
from typing import Literal, Self

from pydantic import (
    AliasChoices,
    Field,
    PrivateAttr,
    SecretStr,
    ValidationInfo,
    field_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from dw_agent_runtime.model.profiles import DEFAULT_PROFILE_ID
from dw_knowledge.contracts import DEFAULT_COLLECTION
from dw_platform.adapters.web_push import PyWebPushSender, WebPushSwitch, web_push_sender
from dw_platform.application.served_workspace import ServedWorkspace

# Four profiles, two of them deployed.
#
#   local       a developer's machine. Mocks allowed, docs exposed, private
#               outbound targets allowed (Ollama/vLLM on localhost).
#   test        CI. Same permissiveness as local; no external services assumed.
#   uat         a real deployment that real people sign into with real data.
#               Held to production's rules, because the difference between UAT
#               and production is who is affected by a mistake, not how strict
#               the configuration is. A mock model or a dev-token issuer in UAT
#               is the same defect it would be in production.
#   production  the live deployment.
#
# Anything that must not reach a deployed environment is gated on
# ``is_deployed`` rather than on ``profile == "production"``, so adding a fifth
# environment later cannot silently reopen a hole.
Profile = Literal["local", "test", "uat", "production"]
DEPLOYED_PROFILES: frozenset[str] = frozenset({"uat", "production"})
# The deployed profiles where the OpenAPI schema and its Swagger and ReDoc
# pages may be switched on (`docs`, the team's UAT boxes,
# the staging server and the staging server). Named by allowing, never by refusing "production": a
# deployed profile added later refuses them too.
DOCS_ALLOWED_DEPLOYED: frozenset[str] = frozenset({"uat"})
AuthMode = Literal["dev", "oidc"]


class ApiSettings(BaseSettings):
    """API process configuration, validated at startup.

    In a deployed profile, unknown critical conditions fail fast; mocks and the
    development identity adapter are forbidden.
    """

    model_config = SettingsConfigDict(env_prefix="DW_API_", extra="ignore", populate_by_name=True)

    profile: Profile = "local"
    # The OpenAPI schema and its Swagger and ReDoc pages on a deployed profile
    # (`DW_API_DOCS`): off unless a site turns it on, and a
    # deployed profile outside `DOCS_ALLOWED_DEPLOYED` (production, the
    # site) refuses to start with it on. Local and test always serve them.
    docs: bool = False
    # The mail sandbox's SMTP ("host:port") and API URL (`DW_API_TEST_MAIL_*`): set only by the dev
    # and staging stacks' Mailpit
    # overlay, which the customer site never runs; the "Gửi thư thử" page exists
    # only where both are set, and production refuses to start with them.
    test_mail_smtp: str | None = None
    test_mail_api: str | None = None
    host: str = "0.0.0.0"  # nosec B104  # containerized API must bind all interfaces
    port: int = Field(default=8000, ge=1, le=65535)
    database_url: str | None = None
    # The provisioning role's connection: a separate role that can write across
    # tenants but reads no business schema. Absent means /api/v1/platform/* is
    # not mounted.
    provisioner_database_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "DW_API_PROVISIONER_DATABASE_URL", "DW_PROVISIONER_DATABASE_URL"
        ),
    )
    # The request-serving pool. SQLAlchemy's default (5/10) serialises past 15
    # concurrent DB-touching requests in an async app; 10/20 gives real headroom
    # and stays well under Postgres' default max_connections across all pools.
    db_pool_size: int = Field(
        default=10, ge=1, le=100, validation_alias=AliasChoices("DW_API_DB_POOL_SIZE")
    )
    db_max_overflow: int = Field(
        default=20, ge=0, le=200, validation_alias=AliasChoices("DW_API_DB_MAX_OVERFLOW")
    )
    cors_origins: list[str] = []

    # Valkey/Redis for caching (AccessContext, etc.). Absent → no cache, every
    # read hits the database. Compose sets REDIS_URL; the bare alias accepts it.
    redis_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_REDIS_URL", "REDIS_URL"),
    )

    # --- authentication ---
    auth_mode: AuthMode = "dev"
    dev_secret: str | None = None
    oidc_issuer_url: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_OIDC_ISSUER_URL", "OIDC_ISSUER_URL")
    )
    oidc_audience: str = "dw-api"
    # JWKS endpoint used to fetch signing keys. Decoupled from the issuer so the
    # API (inside Docker) can reach the IdP on the internal network while the
    # token issuer stays the browser-facing hostname. Defaults to
    # ``{issuer}/protocol/openid-connect/certs`` when unset.
    oidc_jwks_url: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_OIDC_JWKS_URL", "OIDC_JWKS_URL")
    )
    # Sign-in accounts an Org Admin creates from the members screen
    # (`member_accounts.py`): Keycloak as the API reaches it, and the realm's
    # `dw-accounts` client. Without a secret the feature answers 503 and the
    # screen says why; it never falls back to anything else.
    accounts_admin_url: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_ACCOUNTS_ADMIN_URL")
    )
    accounts_realm: str = Field(
        default="dw", validation_alias=AliasChoices("DW_API_ACCOUNTS_REALM")
    )
    accounts_client_id: str = Field(
        default="dw-accounts", validation_alias=AliasChoices("DW_API_ACCOUNTS_CLIENT_ID")
    )
    accounts_client_secret: SecretStr = Field(
        default=SecretStr(""), validation_alias=AliasChoices("DW_API_ACCOUNTS_CLIENT_SECRET")
    )

    # --- first-login provisioning ---
    default_tenant_id: str = Field(
        default="d6b43d0e-c3c6-5dbc-bc08-150621bd9a5d",
        validation_alias=AliasChoices("DW_API_DEFAULT_TENANT_ID"),
    )
    default_workspace_id: str = Field(
        default="64764894-718d-5558-ba17-9a2949214063",
        validation_alias=AliasChoices("DW_API_DEFAULT_WORKSPACE_ID"),
    )
    default_role: str = Field(
        default="member", validation_alias=AliasChoices("DW_API_DEFAULT_ROLE")
    )
    # Default-deny: a brand-new SSO identity gets no membership and must be
    # granted access by an admin. Turn on only for a self-serve tenant.
    auto_provision_default_membership: bool = Field(
        default=False,
        validation_alias=AliasChoices("DW_API_AUTO_PROVISION_MEMBERSHIP"),
    )

    # --- the (tenant, workspace) this deployment serves ---
    # Outside a deployed profile: the pair named here, else the first-login
    # tenant and workspace above, where the demo personas live. Deployed, the
    # database's binding decides (`platform.served_workspace`, set on
    # /platform); a pair still named here is recorded there once, and loses to
    # the binding after that.
    served_tenant_id: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_TENANT_ID", "DW_API_TENANT_ID")
    )
    served_workspace_id: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_WORKSPACE_ID", "DW_API_WORKSPACE_ID")
    )

    @field_validator("served_tenant_id", "served_workspace_id", mode="before")
    @classmethod
    def _served_scope_blank_is_unset(cls, value: object) -> object:
        # Compose passes an unset variable as "" (`${VAR:-}`): no tenant named.
        return None if value == "" else value

    # Whether the worker can transcribe a recording uploaded to "Tri thức": any
    # value for yes, never the worker's key itself. The upload door refuses a
    # kind of file nothing here reads.
    knowledge_transcription: str = Field(
        default="", validation_alias=AliasChoices("DW_KNOWLEDGE_TRANSCRIPTION")
    )

    # --- artifact storage (MinIO/S3) ---
    s3_endpoint_url: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_S3_ENDPOINT_URL", "S3_ENDPOINT_URL")
    )
    s3_access_key: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_S3_ACCESS_KEY", "MINIO_ROOT_USER")
    )
    s3_secret_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_S3_SECRET_KEY", "MINIO_ROOT_PASSWORD"),
    )
    s3_bucket: str = Field(
        default="dw-artifacts",
        # Both are env-var NAMES, not a key. The scanner reads the pair as an
        # assignment, hence the allow.
        validation_alias=AliasChoices("DW_API_S3_BUCKET", "S3_BUCKET_ARTIFACTS"),  # gitleaks:allow
    )

    # --- vector store ---
    qdrant_url: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_QDRANT_URL", "QDRANT_URL")
    )
    qdrant_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_QDRANT_API_KEY", "QDRANT_API_KEY"),
    )
    # An alias over a collection named by its embedding model: moving to
    # another model is a rebuild that moves the alias
    # (scripts/knowledge_reindex.py), never an edit of this.
    qdrant_collection: str = Field(
        default=DEFAULT_COLLECTION,
        validation_alias=AliasChoices("DW_API_QDRANT_COLLECTION", "QDRANT_COLLECTION"),
    )

    # --- embeddings / rerank ---
    # "hash" (offline default) | "openai_compatible" (the configured gateway;
    # model and width come from the model profile). Anything else is refused at
    # startup rather than quietly read as "hash".
    embedding_provider: str = Field(
        default="hash", validation_alias=AliasChoices("DW_API_EMBEDDING_PROVIDER")
    )
    # "none" (vector order, the default) | "cohere_compatible" (a hosted
    # `POST {base_url}/rerank` API, e.g. hosted marketplaces).
    rerank_provider: str = Field(
        default="none", validation_alias=AliasChoices("DW_API_RERANK_PROVIDER")
    )
    rerank_base_url: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_RERANK_BASE_URL")
    )
    rerank_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_RERANK_API_KEY")
    )
    rerank_model: str = Field(
        default="bge-reranker-v2-m3", validation_alias=AliasChoices("DW_API_RERANK_MODEL")
    )
    # A search waits on this, so it stays short: past it the gateway keeps the
    # vector order instead of failing the search.
    rerank_timeout_seconds: float = Field(
        default=10.0, gt=0, le=60, validation_alias=AliasChoices("DW_API_RERANK_TIMEOUT_SECONDS")
    )

    # --- model provider ---
    model_profile: str = Field(
        default=DEFAULT_PROFILE_ID,
        validation_alias=AliasChoices("DW_API_MODEL_PROFILE", "DW_MODEL_PROFILE_ID"),
    )
    model_provider: str = Field(
        default="mock", validation_alias=AliasChoices("DW_API_MODEL_PROVIDER", "DW_MODEL_PROVIDER")
    )
    openai_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_OPENAI_API_KEY", "OPENAI_API_KEY")
    )
    openai_base_url: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_OPENAI_BASE_URL", "OPENAI_BASE_URL")
    )
    openai_structured_mode: str = Field(
        default="json_schema",
        validation_alias=AliasChoices("DW_API_OPENAI_STRUCTURED_MODE"),
    )
    # A model server this deployment runs itself (provider ``onprem``): the
    # `onprem` profile's routes, which the worker's document readings run on. Unset
    # means no such server; a step that needs it degrades to a person.
    onprem_model_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_ONPREM_MODEL_BASE_URL", "DW_ONPREM_MODEL_BASE_URL"),
    )
    onprem_model_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_ONPREM_MODEL_API_KEY", "DW_ONPREM_MODEL_API_KEY"),
    )
    # A decision model's System One endpoint, which scores a reading whose
    # server gives no token probabilities (`dw_agent_runtime.model.decision`).
    # Unset: none, and such a reading carries no confidences.
    decision_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_DECISION_BASE_URL", "DW_DECISION_BASE_URL"),
    )
    decision_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_DECISION_API_KEY", "DW_DECISION_API_KEY"),
    )
    decision_model: str = Field(
        default="nvidia-nemotron-3.5-decision-8b",
        min_length=1,
        validation_alias=AliasChoices("DW_API_DECISION_MODEL", "DW_DECISION_MODEL"),
    )
    # The name that server serves its model under, where it is not the
    # `onprem` profile's (a test machine running a smaller file of the same
    # model). Unset: the profile's.
    # Compose forwards it unset as "", read as unset (`model_provider_config`).
    onprem_model_name: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_ONPREM_MODEL_NAME", "DW_ONPREM_MODEL_NAME"),
    )
    # The requests that server answers at once (the model server's `--parallel`), for the
    # queue every process's calls to it wait in, held in `redis_url`
    # (`dw_agent_runtime.model.slots`). Keep equal to the server's own.
    onprem_model_slots: int = Field(
        default=1,
        ge=1,
        le=64,
        validation_alias=AliasChoices("DW_API_ONPREM_MODEL_SLOTS", "DW_ONPREM_MODEL_SLOTS"),
    )
    # Where the `onprem` profile's embedding route goes when the chat server
    # serves no embeddings (the model server answers /v1/embeddings 403, 2026-11-16).
    # Unset: the chat server embeds too. Set: this server, with no key (the
    # key above is the chat server's, and an in-stack embedder asks for none).
    onprem_embedding_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "DW_API_ONPREM_EMBEDDING_BASE_URL", "DW_ONPREM_EMBEDDING_BASE_URL"
        ),
    )
    # Responses-API strict structured output. On by default because /responses
    # validates the schema either way: a Pydantic model with a defaulted field
    # omits it from `required`, and the endpoint answers 400. `strict` is what
    # makes the adapter fill it in. Two processes run the same graphs, so a
    # default they disagree on is a graph that works in one and not the other.
    openai_strict_schema: bool = Field(
        default=True,
        validation_alias=AliasChoices("DW_API_OPENAI_STRICT_SCHEMA"),
    )

    # --- hardening ---
    rate_limit_per_minute: int = Field(
        default=240,
        ge=0,  # 0 disables (tests); per-caller fixed window
        validation_alias=AliasChoices("DW_API_RATE_LIMIT_PER_MINUTE"),
    )
    outbound_allowed_hosts: list[str] = Field(
        default=[],
        validation_alias=AliasChoices("DW_API_OUTBOUND_ALLOWED_HOSTS"),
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

    public_web_url: str = Field(
        default="http://localhost:3000",
        validation_alias=AliasChoices("DW_API_PUBLIC_WEB_URL", "DW_PUBLIC_WEB_URL"),
    )

    # --- observability (Langfuse optional behind configuration) ---
    otel_endpoint: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_OTEL_ENDPOINT", "OTEL_EXPORTER_OTLP_ENDPOINT"),
    )
    langfuse_enabled: bool = Field(
        default=False, validation_alias=AliasChoices("DW_API_LANGFUSE_ENABLED", "LANGFUSE_ENABLED")
    )
    langfuse_host: str | None = Field(
        default=None, validation_alias=AliasChoices("DW_API_LANGFUSE_HOST", "LANGFUSE_HOST")
    )
    langfuse_public_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_LANGFUSE_PUBLIC_KEY", "LANGFUSE_PUBLIC_KEY"),
    )
    langfuse_secret_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("DW_API_LANGFUSE_SECRET_KEY", "LANGFUSE_SECRET_KEY"),
    )

    @field_validator("embedding_provider", "rerank_provider", mode="before")
    @classmethod
    def _blank_means_unset(cls, value: object, info: ValidationInfo) -> object:
        """Compose reads ``${X:-default}``, so a blank line in .env is "unset" in
        a container; the same .env on the host must not mean something else."""
        if value == "" and info.field_name is not None:
            return cls.model_fields[info.field_name].default
        return value

    @property
    def is_deployed(self) -> bool:
        """True for profiles real people sign into (``uat``, ``production``)."""
        return self.profile in DEPLOYED_PROFILES

    # The served pair once resolved at startup (`serving`); until then the
    # settings' own (`named_scope`).
    _served: tuple[uuid.UUID, uuid.UUID] | None = PrivateAttr(default=None)
    _resolved: bool = PrivateAttr(default=False)

    def served_scope(self) -> tuple[uuid.UUID, uuid.UUID] | None:
        """The one (tenant, workspace) this deployment serves, or None.

        The pair resolved at startup where `serving` gave one (deployed, the
        database's binding); otherwise the settings' own pair
        (`named_scope`)."""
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

    def outbound_allow_private(self) -> bool:
        """Local/test may call localhost providers; a deployed profile never does."""
        return not self.is_deployed

    def require_database_url(self) -> str:
        if not self.database_url:
            raise RuntimeError(
                "DW_API_DATABASE_URL is not configured; the API cannot serve tenant data"
            )
        return self.database_url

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
        if self.is_deployed:
            if self.auth_mode == "dev":
                raise RuntimeError(f"dev auth mode is forbidden in the {self.profile} profile")
            if self.docs and self.profile not in DOCS_ALLOWED_DEPLOYED:
                # A list of every route is a map for a scan (on the team's UAT boxes only, never at
                # the customer site).
                raise RuntimeError(
                    f"DW_API_DOCS is forbidden in the {self.profile} profile:"
                    " the API's schema and Swagger are never served there"
                )
            if self.test_mail_smtp and self.profile not in DOCS_ALLOWED_DEPLOYED:
                # Mail written by anyone as anyone (the team's
                # boxes only; the customer site's mail is the people's own flows).
                raise RuntimeError(
                    f"DW_API_TEST_MAIL_SMTP is forbidden in the {self.profile} profile:"
                    " the mail sandbox runs on the team's dev and staging stacks only"
                )
            if not self.oidc_issuer_url:
                raise RuntimeError(f"an OIDC issuer is required in the {self.profile} profile")
            self.require_database_url()
            if self.model_provider == "mock":
                raise RuntimeError(
                    f"the mock model provider is forbidden in the {self.profile} profile"
                )
            if self.embedding_provider == "hash":
                raise RuntimeError(
                    "the hash embedding provider carries no meaning and is forbidden in the "
                    f"{self.profile} profile — configure 'openai_compatible'"
                )
            if not self.qdrant_url:
                raise RuntimeError(
                    "a vector store is required in the "
                    f"{self.profile} profile — the in-memory index is not durable"
                )
            if not self.cors_origins:
                raise RuntimeError(
                    f"CORS origins must be listed explicitly in the {self.profile} profile"
                )
            # Real people sign in here (ADR 0009-hosting-on-three-hostnames-behind-caddy): a token,
            # a cookie or a cross-origin response over plain http is readable on the path.
            # The issuer is the URL the browser logs in through, so it must be
            # the TLS host too; the JWKS fetch stays internal and is not checked.
            plain = [
                name
                for name, url in (
                    ("DW_API_OIDC_ISSUER_URL", self.oidc_issuer_url or ""),
                    *(("DW_API_CORS_ORIGINS", origin) for origin in self.cors_origins),
                )
                if not url.startswith("https://")
            ]
            if plain:
                raise RuntimeError(
                    f"{', '.join(dict.fromkeys(plain))} must start with https:// "
                    f"in the {self.profile} profile"
                )
            # The client it unlocks can reset any password in the realm, and
            # Keycloak's token endpoint is on the internet behind Caddy. Compose
            # hands Keycloak the same value, so refusing it here refuses both.
            secret = self.accounts_client_secret.get_secret_value()
            if secret and (len(secret) < 32 or secret.startswith("change-me")):
                raise RuntimeError(
                    "DW_API_ACCOUNTS_CLIENT_SECRET must be 32+ random characters, not the "
                    f".env.example value, in the {self.profile} profile"
                )
        # Fails at startup, not on the first request.
        self.named_scope()
        if self.auth_mode == "oidc" and not self.oidc_issuer_url:
            raise RuntimeError("auth_mode=oidc requires DW_API_OIDC_ISSUER_URL")
        if self.langfuse_enabled and not (
            self.langfuse_host and self.langfuse_public_key and self.langfuse_secret_key
        ):
            raise RuntimeError(
                "LANGFUSE_ENABLED requires LANGFUSE_HOST, LANGFUSE_PUBLIC_KEY "
                "and LANGFUSE_SECRET_KEY"
            )
