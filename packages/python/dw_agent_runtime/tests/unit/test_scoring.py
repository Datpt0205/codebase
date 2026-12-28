"""A value's confidence from the tokens the model wrote.

The response below is in the shape the model server returned on 2026-11-16 for
``logprobs: true`` with a strict JSON schema (`docs/research/2026-11-16-less-
human-review.md`, "Measured after writing"): ``choices[0].logprobs.content``,
one ``{token, logprob, top_logprobs}`` per token. Its values are synthetic.
"""

from __future__ import annotations

import json
import math
import uuid
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from dw_agent_runtime.adapters.model_interpretation import GatewayInterpretation
from dw_agent_runtime.adapters.openai_compatible import OpenAICompatibleAdapter
from dw_agent_runtime.contracts import RunContext
from dw_agent_runtime.model.gateway import InMemoryUsageRecorder, RoutingModelGateway
from dw_agent_runtime.model.interpretation import PromptRef, ScoredInterpretationPort
from dw_agent_runtime.model.profiles import ModelProfile, ModelProfileRegistry, ModelRoute
from dw_agent_runtime.model.prompts import PromptArtifact, PromptRegistry, RenderedPrompt
from dw_agent_runtime.model.scoring import TokenLogprob, value_confidences, value_spans
from dw_agent_runtime.ports import ModelAnswerCutError
from dw_kernel.errors import InfrastructureError

_ANSWER = '{"lines": [{"line_no": 1, "family": "PVC", "colour": null, "span": ""}]}'
# How a tokenizer might cut the answer: the label "PVC" in two tokens, one of
# them carrying its opening quote.
_TOKENS = (
    ('{"lines": [{"line_no": ', -0.0),
    ("1", -0.01),
    (', "family": ', -0.0),
    ('"P', -0.2),
    ("VC", -0.1),
    ('", "colour": ', -0.0),
    ("null", -0.5),
    (', "span": ', -0.0),
    ('""', -0.3),
    ("}]}", -0.0),
)


def _tokens() -> list[TokenLogprob]:
    return [TokenLogprob(text, lp) for text, lp in _TOKENS]


def test_each_scalar_is_located_by_its_path() -> None:
    spans = value_spans(_ANSWER)
    assert _ANSWER[slice(*spans["lines.0.family"])] == "PVC"
    assert _ANSWER[slice(*spans["lines.0.line_no"])] == "1"
    assert _ANSWER[slice(*spans["lines.0.colour"])] == "null"
    start, end = spans["lines.0.span"]
    assert start == end


def test_a_value_is_scored_by_the_tokens_its_text_lies_in() -> None:
    scores = value_confidences(_tokens())
    # "P" and "VC": exp(-0.2 - 0.1).
    assert scores["lines.0.family"] == pytest.approx(math.exp(-0.3))
    assert scores["lines.0.colour"] == pytest.approx(math.exp(-0.5))
    assert scores["lines.0.line_no"] == pytest.approx(math.exp(-0.01))
    # An empty string by its quotes.
    assert scores["lines.0.span"] == pytest.approx(math.exp(-0.3))


def test_tokens_that_spell_no_object_score_nothing() -> None:
    assert value_confidences([TokenLogprob("not json", -0.1)]) == {}
    assert value_confidences([TokenLogprob('{"a": "unclosed', -0.1)]) == {}


def test_escapes_inside_a_string_do_not_end_it() -> None:
    text = '{"a": "say \\"hi\\"", "b": 2}'
    spans = value_spans(text)
    assert text[slice(*spans["a"])] == 'say \\"hi\\"'
    assert text[slice(*spans["b"])] == "2"


# ------------------------------------------------- the adapter and the door --


class _Line(BaseModel):
    line_no: int
    family: str | None
    colour: str | None
    span: str


class _Answer(BaseModel):
    lines: list[_Line]


def _response(*, logprobs: bool) -> dict[str, Any]:
    choice: dict[str, Any] = {"message": {"role": "assistant", "content": _ANSWER}}
    if logprobs:
        choice["logprobs"] = {
            "content": [{"token": text, "logprob": lp, "top_logprobs": []} for text, lp in _TOKENS]
        }
    return {"choices": [choice], "usage": {"prompt_tokens": 10, "completion_tokens": 10}}


def _serve(monkeypatch: pytest.MonkeyPatch, *, logprobs_back: bool) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=_response(logprobs=logprobs_back))

    real = httpx.AsyncClient

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return real(**{**kwargs, "transport": httpx.MockTransport(handler)})

    monkeypatch.setattr(httpx, "AsyncClient", client)
    return sent


def _route(*, logprobs: bool) -> ModelRoute:
    return ModelRoute(provider="onprem", model="m", logprobs=logprobs, max_input_tokens=1000)


_PROMPT = RenderedPrompt(prompt_id="p", version="1.0.0", system="s", user="u", checksum="c")


async def test_the_adapter_asks_for_logprobs_only_where_the_route_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent = _serve(monkeypatch, logprobs_back=True)
    adapter = OpenAICompatibleAdapter(base_url="http://model.test/v1", api_key="k")
    schema = _Answer.model_json_schema()
    _, _, _, tokens = await adapter.complete_json_scored(
        _PROMPT, schema, _route(logprobs=True), max_output_tokens=100
    )
    assert sent[-1]["logprobs"] is True
    assert tokens is not None and "".join(t.text for t in tokens) == _ANSWER
    _, _, _, none = await adapter.complete_json_scored(
        _PROMPT, schema, _route(logprobs=False), max_output_tokens=100
    )
    assert "logprobs" not in sent[-1] and none is None
    await adapter.complete_json(_PROMPT, schema, _route(logprobs=True), max_output_tokens=100)
    assert "logprobs" not in sent[-1]


async def test_a_server_that_sends_no_logprobs_gives_no_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, logprobs_back=False)
    adapter = OpenAICompatibleAdapter(base_url="http://model.test/v1", api_key="k")
    _, _, _, tokens = await adapter.complete_json_scored(
        _PROMPT, _Answer.model_json_schema(), _route(logprobs=True), max_output_tokens=100
    )
    assert tokens is None


async def test_a_server_refusing_logprobs_still_answers_unscored(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The model server run with ``--parallel`` refuses ``logprobs`` past one token
    (measured 2026-12-09): the call is asked again without them, so a step
    still reads, with no confidence, instead of the whole reading failing."""
    sent: list[dict[str, Any]] = []
    refusal = (
        'logprobs is available with "parallel" (batch slots) only for max_tokens 1; '
        'run the server without "--parallel" for longer replies'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        if body.get("logprobs"):
            error = {"type": "invalid_request_error", "message": refusal}
            return httpx.Response(400, json={"error": error})
        return httpx.Response(200, json=_response(logprobs=False))

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real(**{**kwargs, "transport": httpx.MockTransport(handler)}),
    )
    adapter = OpenAICompatibleAdapter(base_url="http://model.test/v1", api_key="k")
    parsed, _, _, tokens = await adapter.complete_json_scored(
        _PROMPT, _Answer.model_json_schema(), _route(logprobs=True), max_output_tokens=100
    )
    assert parsed == json.loads(_ANSWER) and tokens is None
    assert [body.get("logprobs") for body in sent] == [True, None]
    # The fallback is said, not silent: the customer site could not tell.
    warned = [r for r in caplog.records if r.name == "dw_agent_runtime.model"]
    assert [r.levelname for r in warned] == ["WARNING"]
    assert "refused logprobs" in warned[0].getMessage()
    assert "model=m prompt=p@1.0.0" in warned[0].getMessage()


async def test_another_refusal_is_still_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "context length exceeded"}})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real(**{**kwargs, "transport": httpx.MockTransport(handler)}),
    )
    adapter = OpenAICompatibleAdapter(base_url="http://model.test/v1", api_key="k")
    with pytest.raises(InfrastructureError):
        await adapter.complete_json_scored(
            _PROMPT, _Answer.model_json_schema(), _route(logprobs=True), max_output_tokens=100
        )


def _door(*, route_logprobs: bool) -> GatewayInterpretation:
    profiles = ModelProfileRegistry()
    profiles.register(
        ModelProfile(
            schema_version="1.0",
            profile_id="local",
            routing_policy_version="1.0.0",
            structured_extraction=_route(logprobs=route_logprobs),
            reasoning=_route(logprobs=False),
        )
    )
    prompts = PromptRegistry()
    prompts.register(
        PromptArtifact(
            schema_version="1.0", prompt_id="p", version="1.0.0", system="s", template="u"
        )
    )
    gateway = RoutingModelGateway(
        profiles=profiles,
        prompts=prompts,
        adapters={"onprem": OpenAICompatibleAdapter(base_url="http://model.test/v1", api_key="k")},
        usage_recorder=InMemoryUsageRecorder(),
        default_profile="local",
    )
    return GatewayInterpretation(gateway, "local", 1000)


def _run() -> RunContext:
    return RunContext(
        run_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        actor_id=uuid.uuid4(),
        worker_id="w",
        worker_version="1.0.0",
        channel="web",
        plan_id="professional",
        roles=frozenset(),
        scopes=frozenset(),
        trace_id="t44",
    )


async def test_the_door_returns_each_values_confidence_by_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, logprobs_back=True)
    door = _door(route_logprobs=True)
    assert isinstance(door, ScoredInterpretationPort)
    scored = await door.interpret_scored(
        PromptRef("p", "1.0.0"), {}, _Answer, run=_run(), max_output_tokens=100
    )
    assert scored.answer.lines[0].family == "PVC"
    assert scored.confidences is not None
    assert scored.confidences["lines.0.family"] == pytest.approx(math.exp(-0.3))


async def test_a_route_not_measured_for_logprobs_gives_no_confidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, logprobs_back=True)
    door = _door(route_logprobs=False)
    scored = await door.interpret_scored(
        PromptRef("p", "1.0.0"), {}, _Answer, run=_run(), max_output_tokens=100
    )
    assert scored.answer.lines[0].family == "PVC"
    assert scored.confidences is None


async def test_an_answer_cut_at_the_output_limit_is_cut_never_busy(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """UAT 2026-12-09: a scanned page's answer stopped at 2,400 of 8,000
    tokens and was retried as a busy server five times. A server's
    ``finish_reason: length`` is `ModelAnswerCutError`, said in the log."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = _response(logprobs=False)
        body["choices"][0]["finish_reason"] = "length"
        return httpx.Response(200, json=body)

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real(**{**kwargs, "transport": httpx.MockTransport(handler)}),
    )
    adapter = OpenAICompatibleAdapter(base_url="http://model.test/v1", api_key="k")
    with pytest.raises(ModelAnswerCutError):
        await adapter.complete_json(
            _PROMPT, _Answer.model_json_schema(), _route(logprobs=False), max_output_tokens=100
        )
    warned = [r.getMessage() for r in caplog.records if r.name == "dw_agent_runtime.model"]
    assert warned == [
        "model answer cut at the output limit (model=m prompt=p@1.0.0, asked 100 tokens)"
    ]


async def test_a_refused_request_logs_its_status_alone(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="upstream said something about the prompt")

    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: real(**{**kwargs, "transport": httpx.MockTransport(handler)}),
    )
    adapter = OpenAICompatibleAdapter(base_url="http://model.test/v1", api_key="k")
    with pytest.raises(InfrastructureError) as raised:
        await adapter.complete_json(
            _PROMPT, _Answer.model_json_schema(), _route(logprobs=False), max_output_tokens=100
        )
    assert not isinstance(raised.value, ModelAnswerCutError)
    warned = [r.getMessage() for r in caplog.records if r.name == "dw_agent_runtime.model"]
    assert warned == ["model server request failed: 502 (model=m prompt=p@1.0.0)"]
