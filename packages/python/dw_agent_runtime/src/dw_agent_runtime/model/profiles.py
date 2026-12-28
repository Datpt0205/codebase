"""Model profile configuration: routing + budgets per profile."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from dw_agent_runtime.registry import ConfigError
from dw_kernel.errors import NotFoundError
from dw_kernel.overlay import TenantOverlay


class Provider(StrEnum):
    """Providers this repo ships an adapter for. ``ModelRoute.provider`` stays
    ``str``: the adapter registry is an open seam."""

    MOCK = "mock"
    OPENAI_COMPATIBLE = "openai_compatible"
    OPENAI_RESPONSES = "openai_responses"
    # An OpenAI-compatible server the deployment runs itself (Ollama, vLLM,
    # llama.cpp): its own endpoint, apart from the gateway `openai_compatible`
    # reaches, so a profile can keep a step on a local model while every other
    # route stays on the gateway. Same adapter, same SSRF guard.
    ONPREM = "onprem"


class ModelRoute(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: str
    model: str
    timeout_seconds: int = Field(default=60, gt=0, le=600)
    # How much a reasoning model thinks before it answers. ``None`` sends
    # nothing and leaves the server's default. ``"none"`` switches thinking off,
    # which a local model needs on every structured route: a thinking call on
    # a 9B model measured about 80 s for a one-line extraction, against about
    # 4 s without (2026-10-12, Ollama, qwen3.5-9b). Sent by both dialects, so a
    # route says it once (`openai_compatible`, `openai_responses`).
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high"] | None = None
    # How this route's server is told not to think, read where the route says
    # ``none``. "reasoning_effort": the key itself (Ollama, the model server, vLLM).
    # "chat_template": ``chat_template_kwargs.enable_thinking=false``, the
    # step's schema in the template's own ``json_schema`` slot, and no
    # ``response_format``: one server 0.3.41 refuses ``reasoning_effort:
    # none`` and its grammar refuses any schema with thinking off (the
    # site, 2026-12-21, onprem 1.11.0): the schema is asked for, never
    # enforced. "token_budget": ``thinking_budget_tokens: 1`` at the lowest
    # effort, with ``response_format``: one token of thinking, and the
    # server's grammar holds the answer to the schema (one measured on the team's
    # home lab, 2026-12-22). Chat-completions only.
    thinking_off: Literal["reasoning_effort", "chat_template", "token_budget"] = "reasoning_effort"
    # Chat-completions routes that think: the room their thinking takes, added
    # to the room a step asks for its answer, since a server counts reasoning
    # against ``max_tokens`` (the customer site's the model server, 2026-12-09). On a
    # "token_budget" server also the most it may think: it then answers.
    # Refused on a route that does not think.
    reasoning_tokens: int | None = Field(default=None, gt=0)
    # Chat routes on the Responses dialect only: ask the provider to return a
    # readable summary of the reasoning it already did and charged for. Off by
    # default because the summary is extra output tokens on every call, and it
    # is worth paying for only where a human watches the answer being written.
    reasoning_summary: Literal["auto", "concise", "detailed"] | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    # Structured routes on the chat-completions dialect only: the route's
    # server returns each token's log-probability when asked (`logprobs:
    # true`), so a step can score its answer in the same call
    # (`dw_agent_runtime.model.scoring`). Off unless the
    # server was measured to return them: a server that ignores the key gives
    # no score, and then nothing a step read applies itself.
    logprobs: bool = False
    # Embedding routes only: the vector width to build the index at. Required
    # there because it decides the Qdrant collection's shape, and a shape is not
    # something to discover at runtime from whatever the provider returned.
    dimensions: int | None = Field(default=None, gt=0)
    # The most input one call on this route is sent. Read by context compaction,
    # which splits what it summarises into calls no larger than this; a route
    # used as a summariser must declare it, and compaction refuses to build
    # otherwise rather than fall back to a number nobody chose.
    max_input_tokens: int | None = Field(default=None, gt=0)
    # What this route costs, so a run's cost ceiling is computable. Declared per
    # route because price is a property of the model and the provider serving
    # it. Absent means unpriced: such a route is bounded by the token ceiling
    # rather than the cost one, which the budget code says out loud.
    price_per_million_input: float | None = Field(default=None, ge=0.0)
    price_per_million_output: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def _thinking_room_only_where_it_thinks(self) -> ModelRoute:
        if self.reasoning_tokens is not None and self.reasoning_effort in (None, "none"):
            raise ValueError("reasoning_tokens is room for thinking: the route must think")
        return self

    @model_validator(mode="after")
    def _off_switches_only_on_chat_completions(self) -> ModelRoute:
        # The Responses dialect has neither: the setting would be read by
        # nothing there.
        if self.thinking_off != "reasoning_effort" and self.provider == Provider.OPENAI_RESPONSES:
            raise ValueError(f"thinking_off {self.thinking_off} is a chat-completions setting")
        return self


class ModelBudgets(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    max_input_tokens_per_run: int = Field(default=120_000, gt=0)
    max_cost_usd_per_run: float = Field(default=2.0, gt=0)


class PromptThinking(BaseModel):
    """The prompts measured to read better with the model thinking, and how
    much it thinks for them. Read by the gateway on the reading routes
    (structured and vision), so the worker and the eval lane, which both call
    through it, run a step the same way."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reasoning_effort: Literal["minimal", "low", "medium", "high"]
    # Room for the thinking, added to the step's own (`ModelRoute.reasoning_tokens`).
    reasoning_tokens: int = Field(gt=0)
    # The wait for such a call where the route's own is too short for that
    # room; never shorter than the route's. None: the route's.
    timeout_seconds: int | None = Field(default=None, gt=0, le=600)
    prompts: tuple[str, ...] = Field(min_length=1)


class ModelProfile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = Field(pattern=r"^1\.0$")
    profile_id: str
    routing_policy_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    structured_extraction: ModelRoute
    reasoning: ModelRoute
    chat: ModelRoute | None = None
    deep_reasoning: ModelRoute | None = None
    # The route a call carrying images runs on (`ModelRequest.images`). None: this profile reads no
    # image, and such a call is
    # refused before it is made, never sent to a text-only model. No fallback
    # is taken for it: a page nobody declared a model able to see is a
    # person's to read.
    vision: ModelRoute | None = None
    fallback: ModelRoute | None = None
    # Retrieval, not generation. Absent means this profile cannot build an index,
    # which is deliberate for the mock profiles: an embedding route that silently
    # fell back to a default would produce a collection nobody chose the width of.
    embedding: ModelRoute | None = None
    budgets: ModelBudgets = ModelBudgets()
    # The profile an agent turn that must reason runs on, where this profile
    # keeps thinking off (one step measured better with
    # thinking on, the rest no better and slower). None: such a turn runs on
    # this profile. Read by `AgentTurnKit.turn(thinking=True)` only.
    thinking_profile: str | None = Field(default=None, min_length=1, max_length=64)
    # The prompts this profile's reading routes run with thinking on, where the
    # routes keep it off for every other prompt. None: no prompt thinks.
    thinking_prompts: PromptThinking | None = None

    @model_validator(mode="after")
    def _embedding_route_declares_its_width(self) -> ModelProfile:
        if self.embedding is not None and self.embedding.dimensions is None:
            raise ValueError("an embedding route must declare `dimensions`")
        return self

    def prompt_route(self, route: ModelRoute, prompt_id: str) -> ModelRoute:
        """``route`` as a call of ``prompt_id`` runs on it: with the thinking,
        its room and its wait where the prompt is one of `thinking_prompts`
        and the route is a reading one (structured or vision). Read by the
        gateway, so the worker and the eval lane run a step the same way."""
        thinking = self.thinking_prompts
        if (
            thinking is None
            or prompt_id not in thinking.prompts
            or route not in (self.structured_extraction, self.vision)
        ):
            return route
        return self.thinking_route(route)

    def thinking_route(self, route: ModelRoute) -> ModelRoute:
        """``route`` thinking as `thinking_prompts` says: its effort, room and
        wait; ``route`` itself where the profile names no prompt that thinks
        or the route already does."""
        thinking = self.thinking_prompts
        if thinking is None or route.reasoning_effort != "none":
            return route
        return route.model_copy(
            update={
                "reasoning_effort": thinking.reasoning_effort,
                "reasoning_tokens": thinking.reasoning_tokens,
                "timeout_seconds": max(
                    route.timeout_seconds, thinking.timeout_seconds or route.timeout_seconds
                ),
            }
        )


# The profile a process runs on when its environment names none. One constant,
# read by the API's and the worker's settings, because the two must agree: the
# worker embeds documents with its profile's embedding route and the API embeds
# the query with its own, so two defaults would search one vector space with
# vectors from another. It used to be "balanced" in one and "gateway" in the
# other; compose and .env.example name "balanced", so that is the default.
DEFAULT_PROFILE_ID = "balanced"


@dataclass
class ModelProfileRegistry:
    # Platform profiles plus per-tenant overrides. A customer on their own
    # model contract, or one whose data may not leave a region, routes through
    # its own profile rather than through a second deployment.
    _profiles: TenantOverlay[str, ModelProfile] = field(default_factory=TenantOverlay)

    def load_directory(self, directory: Path, *, tenant_id: UUID | None = None) -> None:
        for path in sorted(directory.glob("*.yaml")):
            self.load_file(path, tenant_id=tenant_id)

    def load_file(self, path: Path, *, tenant_id: UUID | None = None) -> ModelProfile:
        try:
            profile = ModelProfile.model_validate(yaml.safe_load(path.read_bytes()))
        except (yaml.YAMLError, ValidationError) as exc:
            raise ConfigError(f"model profile {path.name} invalid: {exc}") from exc
        self.register(profile, tenant_id=tenant_id)
        return profile

    def register(self, profile: ModelProfile, *, tenant_id: UUID | None = None) -> None:
        if self._profiles.existing(profile.profile_id, tenant_id=tenant_id) is not None:
            raise ConfigError(f"model profile already registered: {profile.profile_id}")
        self._profiles.put(profile.profile_id, profile, tenant_id=tenant_id)

    def resolve(self, profile_id: str, *, tenant_id: UUID | None = None) -> ModelProfile:
        profile = self._profiles.get(profile_id, tenant_id=tenant_id)
        if profile is None:
            raise NotFoundError("model profile not registered", details={"profile_id": profile_id})
        return profile
