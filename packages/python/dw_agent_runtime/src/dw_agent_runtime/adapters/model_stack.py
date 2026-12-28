"""The one place a process builds its model gateway, spend ledger and usage
recorders.

The API calls models in its requests and runs; the worker calls them in lanes no
request ever touched. Both
must spend against the same per-run ceiling, record into the same daily spend
guard, and refuse once the tenant's plan day is spent. Two builders agree only
until one of them is edited, so there is one — the same reason
`dw_knowledge.adapters.embedding_factory` exists for embedders.

It takes a `ModelProviderConfig`, not a settings object: each process has its
own settings class, and mapping it is the composition root's business.

What it builds:

- the provider adapters (`build_model_adapters`), with the SSRF guard on the
  endpoint and the mock refused in a deployed profile;
- ONE `RunBudgetLedger` for the process, shared by the gateway, an agent's
  budget middleware and the runner that frees a run's entry;
- the usage recorders: the daily spend guard and telemetry, behind the
  composite that lets no recorder take a call down;
- `ModelStack.one_call(allowance)`: the gateway for a caller whose run is one
  call, which checks the plan's daily allowance first and frees its ledger
  entry after (`SingleCallModelGateway`);
- the deployment's own server's queue (`onprem_transport`): every call to it,
  structured or tool-calling, from the API or the worker, waits its turn in
  one queue held in Valkey (`dw_agent_runtime.model.slots`).
"""

from __future__ import annotations

import functools
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_agent_runtime.adapters.chat_model import (
    OnPremChatModelFactory,
    OpenAICompatibleChatModelFactory,
)
from dw_agent_runtime.adapters.mock_model import MockModelAdapter
from dw_agent_runtime.adapters.model_slots import GatedTransport, ValkeyModelSlots
from dw_agent_runtime.adapters.openai_compatible import OpenAICompatibleAdapter
from dw_agent_runtime.adapters.openai_responses import OpenAIResponsesAdapter
from dw_agent_runtime.adapters.spend_guard import SqlSpendGuardRecorder
from dw_agent_runtime.adapters.systemone import SystemOneValueScorer
from dw_agent_runtime.adapters.telemetry_usage import TelemetryUsageRecorder
from dw_agent_runtime.adapters.usage_recorders import CompositeUsageRecorder
from dw_agent_runtime.allowance import DailyAllowance
from dw_agent_runtime.model.budget import RunBudgetLedger
from dw_agent_runtime.model.gateway import (
    ModelProviderAdapter,
    RoutingModelGateway,
    UsageRecorderPort,
)
from dw_agent_runtime.model.profiles import ModelProfileRegistry, Provider
from dw_agent_runtime.model.prompts import PromptRegistry
from dw_agent_runtime.model.single_call import SingleCallModelGateway
from dw_agent_runtime.model.slots import ModelPriority
from dw_agent_runtime.model.usage_tap import UsageTap
from dw_kernel.net_guard import ensure_allowed_outbound_url
from dw_kernel.ports import SystemClock, UtcClock
from dw_kernel.resilience import CircuitBreaker
from dw_observability.telemetry import TelemetryPort


class MockModelForbiddenError(RuntimeError):
    """A deployed profile asked for the fixture model."""


@dataclass(frozen=True)
class ModelProviderConfig:
    """What a process's settings say about its model provider."""

    # "mock" (fixtures, local/test only) or anything else for a real gateway.
    provider: str
    # Which profile a request naming none runs on.
    model_profile: str
    profile: str
    is_deployed: bool
    openai_api_key: str | None
    openai_base_url: str | None
    openai_structured_mode: str = "json_schema"
    openai_strict_schema: bool = True
    outbound_allowed_hosts: tuple[str, ...] = field(default_factory=tuple)
    # A model server the deployment runs itself, reached as provider
    # ``onprem`` (`Provider.ONPREM`). Unset: no ``onprem`` adapter, and a route
    # naming it fails as "provider not configured", which a caller that
    # degrades to a person treats as the model being down.
    onprem_base_url: str | None = None
    # Ollama ignores the key; vLLM and a proxy in front of either may not.
    onprem_api_key: str | None = None
    # The name that server serves its model under, sent in place of every
    # ``onprem`` route's own: a site whose server runs another file of the
    # same model names it here (DW_ONPREM_MODEL_NAME; the customer site's IQ3_XXS,
    # where the profile names another quantisation). None: the profile's.
    onprem_model_name: str | None = None
    # The queue in front of that server (`model.slots`): the Valkey holding it
    # (None: no queue, each call goes straight to the server), the requests
    # the server answers at once (the model server's `--parallel`, 1 on the customer site:
    # `the model server's watchdog`; keep the two equal),
    # and whose calls this process makes when a task does not say.
    model_queue_url: str | None = None
    onprem_slots: int = 1
    model_priority: ModelPriority = ModelPriority.BACKGROUND
    # A decision model's System One endpoint (`model.decision`), which scores
    # a reading whose server gives no token probabilities. Unset: none, and
    # such a reading carries no confidences.
    decision_base_url: str | None = None
    decision_api_key: str | None = None
    decision_model: str = "nvidia-nemotron-3.5-decision-8b"

    @property
    def allow_private_endpoints(self) -> bool:
        """Local/test may call a localhost provider; a deployed profile never does."""
        return not self.is_deployed


def build_model_adapters(
    config: ModelProviderConfig, *, mock_fixtures_dir: Path
) -> dict[str, ModelProviderAdapter]:
    adapters: dict[str, ModelProviderAdapter] = {}
    if config.provider == "mock":
        if config.is_deployed:
            raise MockModelForbiddenError(
                f"the mock model provider is forbidden in the {config.profile} profile"
            )
        adapters[Provider.MOCK] = MockModelAdapter(fixtures_dir=mock_fixtures_dir)
    if config.openai_api_key and config.openai_base_url:
        # SSRF guard: a provider endpoint must be public outside local development.
        base_url = ensure_allowed_outbound_url(
            config.openai_base_url,
            allow_private=config.allow_private_endpoints,
            allowed_hosts=config.outbound_allowed_hosts,
        )
        adapters[Provider.OPENAI_COMPATIBLE] = OpenAICompatibleAdapter(
            base_url=base_url,
            api_key=config.openai_api_key,
            structured_mode=config.openai_structured_mode,
            breaker=CircuitBreaker(clock=SystemClock(), name="model.openai_compatible"),
        )
        # Responses-dialect adapter (real OpenAI only): same credentials, but
        # /v1/responses returns the model's reasoning summary for visible
        # thinking. Profiles opt in with `provider: openai_responses`.
        adapters[Provider.OPENAI_RESPONSES] = OpenAIResponsesAdapter(
            base_url=base_url,
            api_key=config.openai_api_key,
            strict_schema=config.openai_strict_schema,
            breaker=CircuitBreaker(clock=SystemClock(), name="model.openai_responses"),
        )
    if config.onprem_base_url:
        # The same guard as the gateway's: localhost and private addresses
        # only outside a deployed profile, or a host the deployment
        # allow-lists. A deployed on-prem server is named in
        # `outbound_allowed_hosts`, never admitted by being private.
        adapters[Provider.ONPREM] = OpenAICompatibleAdapter(
            base_url=ensure_allowed_outbound_url(
                config.onprem_base_url,
                allow_private=config.allow_private_endpoints,
                allowed_hosts=config.outbound_allowed_hosts,
            ),
            api_key=config.onprem_api_key or "onprem",
            provider=Provider.ONPREM,
            transport=onprem_transport(config),
            # Guided decoding against the schema; a local server that lacks it
            # is not one this provider supports.
            structured_mode="json_schema",
            breaker=CircuitBreaker(clock=SystemClock(), name="model.onprem"),
            model_name=config.onprem_model_name,
        )
    # A deployed process needs a real model: a gateway, or the deployment's own
    # server. An on-premises deployment has only the second, and no key for the
    # first (infra/onprem).
    if config.is_deployed and not {Provider.OPENAI_COMPATIBLE, Provider.ONPREM} & adapters.keys():
        raise RuntimeError(f"the {config.profile} profile requires a real model provider")
    return adapters


def build_value_scorer(config: ModelProviderConfig) -> SystemOneValueScorer | None:
    """The decision model that scores a reading with no token probabilities,
    or None with no endpoint named. Behind the same outbound guard as the
    model servers: a deployed one is named in `outbound_allowed_hosts`."""
    if config.provider == "mock" or not config.decision_base_url:
        return None
    return SystemOneValueScorer(
        base_url=ensure_allowed_outbound_url(
            config.decision_base_url,
            allow_private=config.allow_private_endpoints,
            allowed_hosts=config.outbound_allowed_hosts,
        ),
        api_key=config.decision_api_key or "decision",
        model=config.decision_model,
    )


def onprem_chat_models(
    config: ModelProviderConfig, profiles: ModelProfileRegistry
) -> OnPremChatModelFactory | None:
    """The tool-calling path to the deployment's own model server, for a step
    that reads with tools; None without such a server.
    Behind the same outbound guard as the ``onprem`` adapter above."""
    if not config.onprem_base_url:
        return None
    return OnPremChatModelFactory(
        profiles=profiles,
        base_url=ensure_allowed_outbound_url(
            config.onprem_base_url,
            allow_private=config.allow_private_endpoints,
            allowed_hosts=config.outbound_allowed_hosts,
        ),
        api_key=config.onprem_api_key or "onprem",
        transport=onprem_transport(config),
        model_name=config.onprem_model_name,
    )


def onprem_transport(config: ModelProviderConfig) -> httpx.AsyncBaseTransport | None:
    """The deployment's own server's queue, or None with no Valkey named.
    One per process (`_gated`), shared by every client of that server."""
    if not config.model_queue_url:
        return None
    return _gated(config.model_queue_url, config.onprem_slots, config.model_priority)


@functools.cache
def _gated(url: str, slots: int, priority: ModelPriority) -> GatedTransport:
    # redis-py's from_url is not annotated, so the call reads as untyped.
    client: aioredis.Redis = aioredis.from_url(url, decode_responses=True)  # type: ignore[no-untyped-call]
    return GatedTransport(
        slots=ValkeyModelSlots(client=client, server="onprem", capacity=slots),
        default_priority=priority,
    )


def gateway_chat_models(
    config: ModelProviderConfig, profiles: ModelProfileRegistry
) -> OpenAICompatibleChatModelFactory | None:
    """The tool-calling path to the OpenAI-compatible gateway, for a worker whose
    profile routes its chat there (fictional mail only); None unless the provider is a real one
    and both its URL and its key are set. Behind the outbound guard, like the
    ``onprem`` path above. It serves ``openai_*`` routes only: an ``onprem`` route
    (the worker's) is refused by this factory, so nothing of the worker's goes to the gateway."""
    if config.provider == "mock" or not (config.openai_base_url and config.openai_api_key):
        return None
    return OpenAICompatibleChatModelFactory(
        profiles=profiles,
        base_url=ensure_allowed_outbound_url(
            config.openai_base_url,
            allow_private=config.allow_private_endpoints,
            allowed_hosts=config.outbound_allowed_hosts,
        ),
        api_key=config.openai_api_key,
    )


@dataclass(frozen=True)
class ModelStack:
    gateway: RoutingModelGateway
    # ONE per process. Two ledgers would split a run's spend so neither half
    # reaches the ceiling.
    budget: RunBudgetLedger
    usage_recorder: UsageRecorderPort

    def one_call(self, allowance: DailyAllowance) -> SingleCallModelGateway:
        """The gateway for a caller whose run is this one call: the plan's daily
        allowance checked before it, the ledger entry freed after it."""
        return SingleCallModelGateway(inner=self.gateway, ledger=self.budget, allowance=allowance)


def build_model_stack(
    config: ModelProviderConfig,
    *,
    profiles: ModelProfileRegistry,
    prompts: PromptRegistry,
    session_factory: async_sessionmaker[AsyncSession],
    clock: UtcClock,
    telemetry: TelemetryPort,
    mock_fixtures_dir: Path,
) -> ModelStack:
    # `tenant_daily_spend_guard` is one row per tenant per day, read by nothing
    # but the plan's spend check. The composite stays because a recorder that
    # raises must not take the call down.
    recorder = CompositeUsageRecorder(
        [
            SqlSpendGuardRecorder(session_factory=session_factory, clock=clock),
            TelemetryUsageRecorder(telemetry),
            # A step's own record of its calls, where its door collects
            # (`model.usage_tap`); nothing elsewhere.
            UsageTap(),
        ]
    )
    budget = RunBudgetLedger()
    gateway = RoutingModelGateway(
        profiles=profiles,
        prompts=prompts,
        adapters=build_model_adapters(config, mock_fixtures_dir=mock_fixtures_dir),
        usage_recorder=recorder,
        # Resolved here so a profile id nobody registered fails at startup,
        # not on the first model call.
        default_profile=profiles.resolve(config.model_profile).profile_id,
        budget=budget,
        value_scorer=build_value_scorer(config),
    )
    return ModelStack(gateway=gateway, budget=budget, usage_recorder=recorder)
