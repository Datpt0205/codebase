import json
from datetime import UTC, datetime

import httpx
import pytest

from dw_agent_runtime.adapters.openai_compatible import (
    OpenAICompatibleAdapter,
    _build_request_body,
    _extract_json_object,
)
from dw_agent_runtime.model.gateway import ModelAnswerCutOffError
from dw_agent_runtime.model.profiles import ModelRoute
from dw_agent_runtime.model.prompts import RenderedPrompt
from dw_agent_runtime.ports import ModelOutputInvalidError
from dw_kernel.errors import InfrastructureError
from dw_kernel.resilience import CircuitBreaker, CircuitState

pytestmark = pytest.mark.unit

SCHEMA: dict[str, object] = {"type": "object", "properties": {"answer": {"type": "string"}}}


def _prompt() -> RenderedPrompt:
    return RenderedPrompt(
        prompt_id="demo", version="1.0.0", system="Bạn là trợ lý.", user="Xin chào", checksum="abc"
    )


def _route(**overrides: object) -> ModelRoute:
    defaults: dict[str, object] = {"provider": "openai_compatible", "model": "gpt-4o-mini"}
    defaults.update(overrides)
    return ModelRoute(**defaults)


def test_json_schema_mode_sends_native_response_format() -> None:
    body = _build_request_body(
        _prompt(), SCHEMA, _route(), structured_mode="json_schema", max_output_tokens=None
    )
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "structured_output", "schema": SCHEMA},
    }
    assert "temperature" not in body


def test_reasoner_puts_schema_in_prompt_and_drops_response_format() -> None:
    body = _build_request_body(
        _prompt(),
        SCHEMA,
        _route(model="deepseek-reasoner"),
        structured_mode="json_schema",
        max_output_tokens=None,
    )
    assert "response_format" not in body
    messages = body["messages"]
    assert isinstance(messages, list)
    assert "answer" in messages[0]["content"]


def test_temperature_is_sent_only_when_configured() -> None:
    body = _build_request_body(
        _prompt(),
        SCHEMA,
        _route(temperature=0.4),
        structured_mode="json_schema",
        max_output_tokens=None,
    )
    assert body["temperature"] == 0.4


@pytest.mark.parametrize(
    ("model", "expected_key"),
    [("gpt-4o-mini", "max_tokens"), ("gpt-5", "max_completion_tokens")],
)
def test_output_token_key_depends_on_model_family(model: str, expected_key: str) -> None:
    body = _build_request_body(
        _prompt(), SCHEMA, _route(model=model), structured_mode="json_schema", max_output_tokens=800
    )
    assert body[expected_key] == 800


def test_a_thinking_route_adds_the_room_its_thinking_takes_to_the_answers() -> None:
    """The model server counts a thinking model's reasoning against ``max_tokens``
    (measured at the customer site, 2026-12-09): a route that thinks adds the room it
    declares, so the answer keeps the room its step sized; a route that does
    not think adds nothing."""
    thinking = _build_request_body(
        _prompt(),
        SCHEMA,
        _route(provider="onprem", model="qwen", reasoning_effort="low", reasoning_tokens=4000),
        structured_mode="json_schema",
        max_output_tokens=800,
    )
    assert thinking["max_tokens"] == 4800
    off = _build_request_body(
        _prompt(),
        SCHEMA,
        _route(provider="onprem", model="qwen", reasoning_effort="none"),
        structured_mode="json_schema",
        max_output_tokens=800,
    )
    assert off["max_tokens"] == 800


@pytest.mark.parametrize("effort", [None, "none"])
def test_room_for_thinking_on_a_route_that_does_not_think_is_refused(effort: str | None) -> None:
    with pytest.raises(ValueError, match="reasoning_tokens"):
        _route(reasoning_effort=effort, reasoning_tokens=4000)


def test_json_object_is_extracted_from_fenced_text() -> None:
    assert _extract_json_object('```json\n{"answer": "ok"}\n```') == {"answer": "ok"}


def test_non_object_json_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-object"):
        _extract_json_object("[1, 2]")


def test_thinking_is_switched_off_only_when_the_route_says_so() -> None:
    """A local thinking model answers a one-line extraction in minutes with
    thinking on; the route's ``reasoning_effort: none`` is what turns it off,
    and a route that says nothing sends nothing (the server's default)."""
    off = _build_request_body(
        _prompt(),
        SCHEMA,
        _route(provider="onprem", model="qwen3.5-9b-dw", reasoning_effort="none"),
        structured_mode="json_schema",
        max_output_tokens=None,
    )
    assert off["reasoning_effort"] == "none"
    unset = _build_request_body(
        _prompt(), SCHEMA, _route(), structured_mode="json_schema", max_output_tokens=None
    )
    assert "reasoning_effort" not in unset


def _magnitude(**overrides: object) -> ModelRoute:
    """A route on a server that stops thinking by its chat template
    (one server 0.3.41, the customer site 2026-12-21)."""
    return _route(provider="onprem", model="nemochonk", thinking_off="chat_template", **overrides)


@pytest.mark.parametrize("mode", ["json_schema", "json_object"])
def test_thinking_off_by_the_chat_template_carries_the_schema_in_its_slot(mode: str) -> None:
    """one server refuses `reasoning_effort: none` (400), refuses it beside a
    template switch (400 "conflicts"), and with thinking off refuses any
    `response_format` (400 "grammar binding failed"). What it answers: the
    template's switch and the schema in the template's own slot."""
    body = _build_request_body(
        _prompt(),
        SCHEMA,
        _magnitude(reasoning_effort="none"),
        structured_mode=mode,
        max_output_tokens=800,
    )
    assert body["chat_template_kwargs"] == {"enable_thinking": False, "json_schema": SCHEMA}
    assert "reasoning_effort" not in body
    assert "response_format" not in body
    # No thinking, so no room for it.
    assert body["max_tokens"] == 800
    # The schema is the template's, not a second copy in the prompt.
    assert body["messages"] == [
        {"role": "system", "content": "Bạn là trợ lý."},
        {"role": "user", "content": "Xin chào"},
    ]


def test_a_route_that_thinks_sends_its_effort_whatever_its_off_switch() -> None:
    """A thinking prompt on that server (`thinking_prompts`) runs as before:
    its effort, the grammar's schema and the room for its thinking, and no
    template switch."""
    body = _build_request_body(
        _prompt(),
        SCHEMA,
        _magnitude(reasoning_effort="low", reasoning_tokens=8000),
        structured_mode="json_schema",
        max_output_tokens=800,
    )
    assert "chat_template_kwargs" not in body
    assert body["reasoning_effort"] == "low"
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "structured_output", "schema": SCHEMA},
    }
    assert body["max_tokens"] == 8800


def test_by_default_thinking_off_is_the_effort_key_as_before() -> None:
    """The model server, Ollama and every other profile: `none` is sent as the key,
    the schema as the grammar's, and no template switch."""
    route = _route(provider="onprem", model="qwen", reasoning_effort="none")
    assert route.thinking_off == "reasoning_effort"
    body = _build_request_body(
        _prompt(), SCHEMA, route, structured_mode="json_schema", max_output_tokens=800
    )
    assert body["reasoning_effort"] == "none"
    assert "chat_template_kwargs" not in body
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "structured_output", "schema": SCHEMA},
    }


def test_thinking_keys_without_a_schema_are_the_template_switch_alone() -> None:
    from dw_agent_runtime.adapters.openai_compatible import thinking_fields

    assert thinking_fields(_magnitude(reasoning_effort="none")) == {
        "chat_template_kwargs": {"enable_thinking": False}
    }
    assert thinking_fields(_magnitude(reasoning_effort="low")) == {"reasoning_effort": "low"}
    assert thinking_fields(_magnitude()) == {}


@pytest.mark.parametrize("off", ["chat_template", "token_budget"])
def test_the_servers_off_switches_are_refused_on_the_responses_dialect(off: str) -> None:
    with pytest.raises(ValueError, match="chat-completions"):
        _route(provider="openai_responses", model="gpt-5", thinking_off=off)


NATIVE_SCHEMA = {
    "type": "json_schema",
    "json_schema": {"name": "structured_output", "schema": SCHEMA},
}


def _budgeted(**overrides: object) -> ModelRoute:
    """A route on a server that takes a thinking budget (one server on
    the team's server home lab, 2026-12-22)."""
    return _route(provider="onprem", model="nemochonk", thinking_off="token_budget", **overrides)


@pytest.mark.parametrize(
    ("route", "budget", "room"),
    [
        ({"reasoning_effort": "none"}, 1, 800),
        ({"reasoning_effort": "low", "reasoning_tokens": 2000}, 2000, 2800),
    ],
)
def test_a_thinking_budget_keeps_the_servers_grammar_on_the_answer(
    route: dict[str, object], budget: int, room: int
) -> None:
    """Not thinking is one token of it, thinking is at most its room, and
    either way the server holds the answer to the schema: with thinking off
    by the template it was only told the schema, and answered prose when the
    mail asked for prose."""
    body = _build_request_body(
        _prompt(),
        SCHEMA,
        _budgeted(**route),
        structured_mode="json_schema",
        max_output_tokens=800,
    )
    assert body["reasoning_effort"] == "low"
    assert body["thinking_budget_tokens"] == budget
    assert body["response_format"] == NATIVE_SCHEMA
    assert body["max_tokens"] == room
    assert "chat_template_kwargs" not in body


def _asked(refusal: str) -> tuple[list[dict[str, object]], OpenAICompatibleAdapter]:
    """A server answering 400 with ``refusal`` to a body that names a budget."""
    sent: list[dict[str, object]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        if "thinking_budget_tokens" in body:
            return httpx.Response(400, json={"error": {"message": refusal}})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"answer": "ok"}'}}], "usage": {}},
        )

    return sent, OpenAICompatibleAdapter(
        base_url="http://model.test", api_key="k", transport=httpx.MockTransport(answer)
    )


@pytest.mark.parametrize(
    "refusal", ["unknown field thinking_budget_tokens", "grammar binding failed: its prefix"]
)
async def test_a_server_that_refuses_the_budget_is_asked_by_its_template(
    refusal: str, caplog: pytest.LogCaptureFixture
) -> None:
    sent, adapter = _asked(refusal)
    parsed, _, _ = await adapter.complete_json(
        _prompt(), SCHEMA, _budgeted(reasoning_effort="none"), max_output_tokens=10
    )
    assert parsed == {"answer": "ok"}
    assert len(sent) == 2
    assert sent[1]["chat_template_kwargs"] == {"enable_thinking": False, "json_schema": SCHEMA}
    assert "response_format" not in sent[1]
    assert "refused the thinking budget" in caplog.text


async def test_a_400_about_anything_else_is_not_asked_again() -> None:
    sent, adapter = _asked("the prompt is longer than the context")
    with pytest.raises(InfrastructureError):
        await adapter.complete_json(
            _prompt(), SCHEMA, _budgeted(reasoning_effort="none"), max_output_tokens=10
        )
    assert len(sent) == 1


async def test_a_call_with_thinking_off_by_template_sends_and_reads_as_any_other() -> None:
    sent: list[dict[str, object]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"answer": "ok"}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    adapter = OpenAICompatibleAdapter(
        base_url="http://model.test", api_key="k", transport=httpx.MockTransport(answer)
    )
    parsed, _, _ = await adapter.complete_json(
        _prompt(), SCHEMA, _magnitude(reasoning_effort="none"), max_output_tokens=10
    )
    assert parsed == {"answer": "ok"}
    (body,) = sent
    assert body["chat_template_kwargs"] == {"enable_thinking": False, "json_schema": SCHEMA}
    assert "reasoning_effort" not in body and "response_format" not in body


def _served(content: str, finish_reason: str) -> httpx.MockTransport:
    """The dw2demo gateway's answer shape, measured 2026-12-11."""
    body = {
        "choices": [
            {"finish_reason": finish_reason, "message": {"content": content, "role": "assistant"}}
        ],
        "usage": {
            "prompt_tokens": 2712,
            "completion_tokens": 1500,
            "completion_tokens_details": {"reasoning_tokens": 1400},
        },
    }
    return httpx.MockTransport(lambda request: httpx.Response(200, json=body))


async def test_usage_carries_the_reasoning_tokens_the_server_reports() -> None:
    adapter = OpenAICompatibleAdapter(
        base_url="http://model.test", api_key="k", transport=_served('{"answer": "ok"}', "stop")
    )
    parsed, usage, _ = await adapter.complete_json(
        _prompt(), SCHEMA, _route(), max_output_tokens=7500
    )
    assert parsed == {"answer": "ok"}
    assert (usage.input_tokens, usage.output_tokens, usage.reasoning_tokens) == (2712, 1500, 1400)


async def test_a_site_serving_another_file_is_asked_by_its_own_name() -> None:
    # DW_ONPREM_MODEL_NAME: the server is asked for the model it serves, and
    # the usage names what answered, not the profile's file.
    sent: list[dict[str, object]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"answer": "ok"}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    adapter = OpenAICompatibleAdapter(
        base_url="http://model.test",
        api_key="k",
        transport=httpx.MockTransport(answer),
        model_name="site-file",
    )
    _, usage, _ = await adapter.complete_json(_prompt(), SCHEMA, _route(), max_output_tokens=10)
    assert [body["model"] for body in sent] == ["site-file"]
    assert usage.model == "site-file"


async def test_an_answer_cut_off_at_its_cap_says_so_with_what_it_spent() -> None:
    adapter = OpenAICompatibleAdapter(
        base_url="http://model.test", api_key="k", transport=_served("", "length")
    )
    with pytest.raises(ModelAnswerCutOffError) as cut:
        await adapter.complete_json(_prompt(), SCHEMA, _route(), max_output_tokens=1500)
    assert (cut.value.usage.output_tokens, cut.value.usage.reasoning_tokens) == (1500, 1400)


async def test_an_unreadable_answer_that_was_not_cut_off_stays_a_plain_failure() -> None:
    adapter = OpenAICompatibleAdapter(
        base_url="http://model.test", api_key="k", transport=_served("not json", "stop")
    )
    with pytest.raises(InfrastructureError) as failed:
        await adapter.complete_json(_prompt(), SCHEMA, _route(), max_output_tokens=1500)
    assert not isinstance(failed.value, ModelAnswerCutOffError)


@pytest.mark.parametrize(
    ("reported", "expected"),
    [
        ({"prompt_tokens": "abc", "completion_tokens": -5}, (0, 0, 0)),
        (
            {
                "prompt_tokens": 10,
                "completion_tokens": 20,
                "completion_tokens_details": {"reasoning_tokens": 99},
            },
            (10, 20, 20),
        ),
        (None, (0, 0, 0)),
    ],
)
def test_a_servers_odd_token_counts_never_break_the_call(
    reported: object, expected: tuple[int, int, int]
) -> None:
    """The server's numbers are untrusted: not a count reads as 0, and the
    reasoning is never more than the output it is part of."""
    from dw_agent_runtime.adapters.openai_compatible import _usage

    usage = _usage("openai_compatible", "m", reported)
    assert (usage.input_tokens, usage.output_tokens, usage.reasoning_tokens) == expected


def _streamed(*chunks: object) -> tuple[list[dict[str, object]], OpenAICompatibleAdapter]:
    """A server that answers in parts, as one server does."""
    sent: list[dict[str, object]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream; charset=utf-8"},
            text=": waiting\n\n" + "".join(lines) + "data: [DONE]\n\n",
        )

    return sent, OpenAICompatibleAdapter(
        base_url="http://model.test", api_key="k", transport=httpx.MockTransport(answer)
    )


def _part(delta: dict[str, object], **choice: object) -> dict[str, object]:
    return {"choices": [{"index": 0, "delta": delta, **choice}]}


_SPENT = {"prompt_tokens": 32, "completion_tokens": 165}


async def test_a_long_reading_is_asked_for_in_parts_and_read_whole() -> None:
    """A proxy ends a request that stays silent (524 after 126 s)."""
    sent, adapter = _streamed(
        _part({"role": "assistant", "reasoning_content": "hm"}),
        _part({"reasoning_content": "m"}),
        _part({"content": '{"answer"'}, logprobs={"content": [_token('{"answer"')]}),
        _part({"content": ': "ok"}'}, logprobs={"content": [_token(': "ok"}')]}),
        _part({}, finish_reason="stop"),
        {"choices": [], "usage": _SPENT},
    )
    parsed, usage, reasoning, tokens = await adapter.complete_json_scored(
        _prompt(), SCHEMA, _route(logprobs=True), max_output_tokens=10
    )
    assert sent[0]["stream"] is True and sent[0]["stream_options"] == {"include_usage": True}
    assert parsed == {"answer": "ok"} and reasoning == "hmm"
    assert (usage.input_tokens, usage.output_tokens) == (32, 165)
    assert tokens is not None and [t.text for t in tokens] == ['{"answer"', ': "ok"}']


def _token(text: str) -> dict[str, object]:
    return {"token": text, "logprob": -0.1}


async def test_a_streamed_answer_cut_at_its_cap_says_so_with_what_it_spent() -> None:
    _, adapter = _streamed(
        _part({"content": '{"answer": "o'}),
        _part({}, finish_reason="length"),
        {"choices": [], "usage": _SPENT},
    )
    with pytest.raises(ModelAnswerCutOffError) as cut:
        await adapter.complete_json(_prompt(), SCHEMA, _route(), max_output_tokens=165)
    assert cut.value.usage.output_tokens == 165


@pytest.mark.parametrize(
    "broken",
    [
        [_part({"content": '{"answer": "ok"}'})],
        [_part({"content": '{"answer": "ok"}'}), {"error": {"message": "slot lost"}}],
    ],
    ids=["no finish", "an error in the stream"],
)
async def test_an_answer_that_breaks_off_is_a_failed_call_however_whole_it_looks(
    broken: list[object],
) -> None:
    _, adapter = _streamed(*broken)
    with pytest.raises(InfrastructureError):
        await adapter.complete_json(_prompt(), SCHEMA, _route(), max_output_tokens=10)


class _Clock:
    def now(self) -> datetime:
        return datetime(2026, 12, 25, tzinfo=UTC)


_OFF_SCHEMA = {"type": "structured_output_failed", "code": "structured_output_failed"}


@pytest.mark.parametrize("live", [False, True], ids=["a reading", "shown as it is written"])
@pytest.mark.parametrize("in_stream", [False, True], ids=["502", "in the stream"])
@pytest.mark.parametrize("error", [_OFF_SCHEMA, {"type": "server_error"}], ids=["schema", "down"])
async def test_a_server_that_refuses_its_own_answer_misread_and_is_not_down(
    error: dict[str, str], in_stream: bool, live: bool
) -> None:
    """The model server checks the answer against the schema itself (0.2.42). Its refusal
    is a misread answer, so it never trips the breaker; any other failure
    still does."""
    if in_stream:
        _, adapter = _streamed({"error": error})
    else:
        adapter = OpenAICompatibleAdapter(
            base_url="http://model.test",
            api_key="k",
            transport=httpx.MockTransport(lambda _: httpx.Response(502, json={"error": error})),
        )
    breaker = CircuitBreaker(clock=_Clock(), name="model", failure_threshold=1)
    adapter.breaker = breaker
    missed = error is _OFF_SCHEMA
    with pytest.raises(ModelOutputInvalidError if missed else InfrastructureError):
        if live:
            async for _ in adapter.stream_json(_prompt(), SCHEMA, _route(), max_output_tokens=10):
                pass
        else:
            await adapter.complete_json(_prompt(), SCHEMA, _route(), max_output_tokens=10)
    assert breaker.state is (CircuitState.CLOSED if missed else CircuitState.OPEN)


async def _shown(adapter: OpenAICompatibleAdapter, route: ModelRoute) -> list[object]:
    return [p async for p in adapter.stream_json(_prompt(), SCHEMA, route, max_output_tokens=10)]


async def test_an_answer_shown_as_it_is_written_is_asked_by_its_template_too() -> None:
    """A server that will not take the thinking budget refused the whole
    streamed call, where an unstreamed one was asked again."""
    sent: list[dict[str, object]] = []
    parts = [_part({"content": '{"answer": "ok"}'}), _part({}, finish_reason="stop")]

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        if "thinking_budget_tokens" in sent[-1]:
            return httpx.Response(400, json={"error": {"message": "unknown thinking_budget"}})
        return httpx.Response(200, text="".join(f"data: {json.dumps(c)}\n\n" for c in parts))

    adapter = OpenAICompatibleAdapter(
        base_url="http://model.test", api_key="k", transport=httpx.MockTransport(answer)
    )
    shown = await _shown(adapter, _route(reasoning_effort="none", thinking_off="token_budget"))
    assert shown[0] == '{"answer": "ok"}' and len(shown) == 2
    assert [("thinking_budget_tokens" in b, "chat_template_kwargs" in b) for b in sent] == [
        (True, False),
        (False, True),
    ]


async def test_an_answer_that_breaks_off_while_it_is_shown_is_never_the_answer() -> None:
    _, adapter = _streamed(_part({"content": '{"answer": "ok"}'}))
    with pytest.raises(InfrastructureError):
        await _shown(adapter, _route())


async def test_an_answer_cut_while_it_is_shown_says_what_it_spent() -> None:
    _, adapter = _streamed(
        _part({"content": '{"answer": "ok"}'}),
        _part({}, finish_reason="length"),
        {"choices": [], "usage": _SPENT},
    )
    with pytest.raises(ModelAnswerCutOffError) as cut:
        await _shown(adapter, _route())
    assert cut.value.usage.output_tokens == 165


async def test_a_proxys_error_page_is_a_failed_call() -> None:
    adapter = OpenAICompatibleAdapter(
        base_url="http://model.test",
        api_key="k",
        transport=httpx.MockTransport(lambda _: httpx.Response(502, text="<html>Bad gateway")),
    )
    with pytest.raises(InfrastructureError):
        await adapter.complete_json(_prompt(), SCHEMA, _route(), max_output_tokens=10)
