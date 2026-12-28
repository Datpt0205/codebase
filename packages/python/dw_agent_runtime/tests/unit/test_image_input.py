"""An image sent beside a prompt: only to the
profile's vision route, only through an adapter that sends it, never to a
text-only model and never down a fallback.

Each refusal here is the guard a scanned PO's page depends on: without it, a
text-only model would answer about a page it was never shown, and its answer
would read like a transcription.
"""

from __future__ import annotations

import base64
import uuid
from typing import Any

import pytest
from pydantic import BaseModel

from dw_agent_runtime.adapters.mock_model import MockModelAdapter
from dw_agent_runtime.adapters.model_interpretation import GatewayInterpretation
from dw_agent_runtime.adapters.openai_compatible import _build_request_body
from dw_agent_runtime.contracts import RunContext
from dw_agent_runtime.model.gateway import InMemoryUsageRecorder, RoutingModelGateway
from dw_agent_runtime.model.images import ModelImage
from dw_agent_runtime.model.interpretation import ModelUnavailableError, PromptRef
from dw_agent_runtime.model.profiles import ModelProfile, ModelProfileRegistry, ModelRoute
from dw_agent_runtime.model.prompts import PromptArtifact, PromptRegistry, RenderedPrompt
from dw_agent_runtime.ports import ModelRequest
from dw_kernel.errors import NotFoundError

pytestmark = pytest.mark.unit

RUN = RunContext(
    run_id=uuid.UUID(int=0x87),
    tenant_id=uuid.UUID(int=1),
    workspace_id=uuid.UUID(int=2),
    actor_id=uuid.UUID(int=0xA1),
    worker_id="ctx-dw",
    worker_version="1.0.0",
    channel="web",
    plan_id="professional",
    roles=frozenset(),
    scopes=frozenset(),
    trace_id="t87",
)
# A PNG's signature and nothing more: the adapters send bytes, they never decode them.
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16).decode("ascii")
IMAGE = ModelImage(media_type="image/png", data_b64=PNG)
PROMPT = PromptRef("ctx.page", "1.0.0")


class _Lines(BaseModel):
    lines: list[str]


def _prompts() -> PromptRegistry:
    registry = PromptRegistry()
    registry.register(
        PromptArtifact.model_validate(
            {
                "schema_version": "1.0",
                "prompt_id": "ctx.page",
                "version": "1.0.0",
                "system": "Chép lại trang.",
                "template": "Trang {page}",
                "variables": frozenset({"page"}),
            }
        )
    )
    return registry


def _profile(*, vision: str | None, fallback: str | None = None) -> ModelProfile:
    text = ModelRoute(provider="mock", model="text-only")
    return ModelProfile(
        schema_version="1.0",
        profile_id="p",
        routing_policy_version="1.0.0",
        structured_extraction=text,
        reasoning=text,
        vision=None if vision is None else ModelRoute(provider=vision, model="sees"),
        fallback=None if fallback is None else ModelRoute(provider=fallback, model="other"),
    )


def _gateway(profile: ModelProfile, adapters: dict[str, Any]) -> RoutingModelGateway:
    profiles = ModelProfileRegistry()
    profiles.register(profile)
    return RoutingModelGateway(
        profiles=profiles,
        prompts=_prompts(),
        adapters=adapters,
        usage_recorder=InMemoryUsageRecorder(),
        default_profile="p",
    )


def _request(images: tuple[ModelImage, ...] = (IMAGE,)) -> ModelRequest:
    return ModelRequest(
        task="structured_extraction",
        prompt_id="ctx.page",
        prompt_version="1.0.0",
        variables={"page": "1"},
        images=images,
    )


class _TextOnly:
    """An adapter that would drop images: no `reads_images`."""

    def __init__(self) -> None:
        self.calls = 0

    @property
    def provider_name(self) -> str:
        return "text"

    async def complete_json(self, *args: Any, **kwargs: Any) -> Any:
        self.calls += 1
        raise AssertionError("a call with an image reached an adapter that drops images")


def _seen(prompt: RenderedPrompt) -> dict[str, object]:
    return {"lines": [f"{len(prompt.images)} image(s) on {prompt.prompt_id}"]}


async def test_an_image_runs_on_the_vision_route_and_reaches_the_adapter() -> None:
    adapter = MockModelAdapter()
    adapter.register_builder("ctx.page", "1.0.0", _seen)
    gateway = _gateway(_profile(vision="mock"), {"mock": adapter})

    answer = await gateway.generate_structured(_request(), _Lines, run_context=RUN)

    assert answer.lines == ["1 image(s) on ctx.page"]
    (sent,) = adapter.calls
    assert sent.images == (IMAGE,)
    recorder = gateway.usage_recorder
    assert isinstance(recorder, InMemoryUsageRecorder)
    assert recorder.records[0][1].model == "sees"


async def test_a_call_without_an_image_keeps_its_text_route() -> None:
    adapter = MockModelAdapter()
    adapter.register_builder("ctx.page", "1.0.0", _seen)
    gateway = _gateway(_profile(vision="mock"), {"mock": adapter})

    await gateway.generate_structured(_request(images=()), _Lines, run_context=RUN)

    assert adapter.calls[0].images == ()
    recorder = gateway.usage_recorder
    assert isinstance(recorder, InMemoryUsageRecorder)
    assert recorder.records[0][1].model == "text-only"


async def test_a_profile_with_no_vision_route_refuses_the_image_before_any_call() -> None:
    adapter = MockModelAdapter()
    adapter.register_builder("ctx.page", "1.0.0", _seen)
    gateway = _gateway(_profile(vision=None), {"mock": adapter})

    with pytest.raises(NotFoundError, match="no vision route"):
        await gateway.generate_structured(_request(), _Lines, run_context=RUN)
    assert adapter.calls == []


async def test_an_adapter_that_sends_no_image_is_never_handed_one() -> None:
    text = _TextOnly()
    gateway = _gateway(_profile(vision="text"), {"text": text})

    with pytest.raises(NotFoundError, match="sends no image"):
        await gateway.generate_structured(_request(), _Lines, run_context=RUN)
    assert text.calls == 0


async def test_an_image_never_goes_down_the_fallback_route() -> None:
    """The fallback is declared for text: a vision route that fails twice is
    a person's page, not another model's."""

    class _Down:
        calls = 0

        @property
        def provider_name(self) -> str:
            return "down"

        @property
        def reads_images(self) -> bool:
            return True

        async def complete_json(self, *args: Any, **kwargs: Any) -> Any:
            from dw_kernel.errors import InfrastructureError

            _Down.calls += 1
            raise InfrastructureError("down")

    fallback = MockModelAdapter()
    fallback.register_builder("ctx.page", "1.0.0", _seen)
    gateway = _gateway(
        _profile(vision="down", fallback="mock"), {"down": _Down(), "mock": fallback}
    )

    with pytest.raises(Exception, match="down"):
        await gateway.generate_structured(_request(), _Lines, run_context=RUN)
    assert _Down.calls == 2
    assert fallback.calls == []


def test_chat_completions_sends_each_image_as_an_image_url_part() -> None:
    prompt = RenderedPrompt(
        prompt_id="ctx.page",
        version="1.0.0",
        system="Chép lại trang.",
        user="Trang 1",
        checksum="c",
        images=(IMAGE,),
    )
    body = _build_request_body(
        prompt,
        {"type": "object"},
        ModelRoute(provider="onprem", model="sees"),
        structured_mode="json_schema",
        max_output_tokens=None,
    )
    messages = body["messages"]
    assert isinstance(messages, list)
    assert messages[1]["content"] == [
        {"type": "text", "text": "Trang 1"},
        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{PNG}"}},
    ]


def test_a_prompt_without_images_is_sent_as_plain_text_as_before() -> None:
    prompt = RenderedPrompt(
        prompt_id="ctx.page", version="1.0.0", system="s", user="Trang 1", checksum="c"
    )
    body = _build_request_body(
        prompt,
        {"type": "object"},
        ModelRoute(provider="onprem", model="m"),
        structured_mode="json_schema",
        max_output_tokens=None,
    )
    messages = body["messages"]
    assert isinstance(messages, list)
    assert messages[1]["content"] == "Trang 1"


async def test_the_door_turns_a_profile_that_cannot_see_into_unavailable() -> None:
    adapter = MockModelAdapter()
    gateway = _gateway(_profile(vision=None), {"mock": adapter})
    door = GatewayInterpretation(gateway, "p", 6000)

    with pytest.raises(ModelUnavailableError):
        await door.interpret_image(
            PROMPT, {"page": "1"}, [IMAGE], _Lines, run=RUN, max_output_tokens=100
        )


async def test_the_door_sends_the_images_with_the_request() -> None:
    adapter = MockModelAdapter()
    adapter.register_builder("ctx.page", "1.0.0", _seen)
    door = GatewayInterpretation(_gateway(_profile(vision="mock"), {"mock": adapter}), "p", 6000)

    answer = await door.interpret_image(
        PROMPT, {"page": "1"}, [IMAGE, IMAGE], _Lines, run=RUN, max_output_tokens=100
    )

    assert answer.lines == ["2 image(s) on ctx.page"]


def test_an_image_whose_bytes_are_not_base64_is_refused() -> None:
    with pytest.raises(ValueError):
        ModelImage(media_type="image/png", data_b64="not base64!")


def test_the_shipped_onprem_profile_declares_its_vision_route() -> None:
    from pathlib import Path

    profiles = ModelProfileRegistry()
    profiles.load_directory(Path(__file__).resolve().parents[5] / "configs" / "models")
    onprem = profiles.resolve("onprem")
    assert onprem.vision is not None and onprem.vision.provider == "onprem"
