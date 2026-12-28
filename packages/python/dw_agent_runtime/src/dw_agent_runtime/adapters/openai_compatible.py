"""OpenAI-compatible chat-completions adapter (real provider path).

Works with any endpoint speaking the /chat/completions dialect (OpenAI, Azure
OpenAI with base_url, vLLM, Ollama-openai, ...). Enabled via configuration;
the production profile refuses to run with the mock instead of this.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any

import httpx

from dw_agent_runtime.model.gateway import ModelAnswerCutOffError, ModelUsage
from dw_agent_runtime.model.profiles import ModelRoute, Provider
from dw_agent_runtime.model.prompts import RenderedPrompt
from dw_agent_runtime.model.scoring import TokenLogprob
from dw_agent_runtime.model.streaming import StreamedAnswer
from dw_agent_runtime.ports import ModelOutputInvalidError
from dw_kernel.errors import InfrastructureError
from dw_kernel.resilience import CircuitBreaker

_LOG = logging.getLogger("dw_agent_runtime.model")


@dataclass
class OpenAICompatibleAdapter:
    """Implements ``ModelProviderAdapter`` over HTTP.

    ``structured_mode``:
    - "json_schema": native structured output (OpenAI, vLLM >= 0.6, ...)
    - "json_object": JSON mode + schema embedded in the prompt (DeepSeek, older
      providers). Output is still validated against the schema by the gateway.
    """

    base_url: str
    api_key: str
    provider: Provider = Provider.OPENAI_COMPATIBLE
    structured_mode: str = "json_schema"
    breaker: CircuitBreaker | None = None  # trips on repeated provider failures
    # The deployment's own server is reached through its queue
    # (`adapters.model_slots.GatedTransport`); None: httpx's own, per call.
    transport: httpx.AsyncBaseTransport | None = None
    # The name this server serves its model under, where it is not the
    # route's: a site whose server runs another file of the same model
    # (`ModelProviderConfig.onprem_model_name`). None: the route's own.
    model_name: str | None = None

    @property
    def provider_name(self) -> str:
        return self.provider

    @property
    def reads_images(self) -> bool:
        """Implements `ImageProviderAdapter`: a prompt's images are sent as
        ``image_url`` parts. Whether the route's model reads them is the
        profile's declaration (`ModelProfile.vision`), measured per model."""
        return True

    async def complete_json(
        self,
        prompt: RenderedPrompt,
        json_schema: dict[str, object],
        route: ModelRoute,
        *,
        max_output_tokens: int | None,
    ) -> tuple[dict[str, object], ModelUsage, str | None]:
        parsed, usage, reasoning, _tokens = await self._complete(
            prompt, json_schema, route, max_output_tokens=max_output_tokens, logprobs=False
        )
        return parsed, usage, reasoning

    async def complete_json_scored(
        self,
        prompt: RenderedPrompt,
        json_schema: dict[str, object],
        route: ModelRoute,
        *,
        max_output_tokens: int | None,
    ) -> tuple[dict[str, object], ModelUsage, str | None, tuple[TokenLogprob, ...] | None]:
        """Implements `ScoringProviderAdapter`: `complete_json`, asking for each
        token's log-probability where the route says its server returns them
        (`ModelRoute.logprobs`). None when it was not asked, or the server sent
        none: the answer is the same either way."""
        return await self._complete(
            prompt,
            json_schema,
            route,
            max_output_tokens=max_output_tokens,
            logprobs=route.logprobs,
        )

    async def _complete(
        self,
        prompt: RenderedPrompt,
        json_schema: dict[str, object],
        route: ModelRoute,
        *,
        max_output_tokens: int | None,
        logprobs: bool,
    ) -> tuple[dict[str, object], ModelUsage, str | None, tuple[TokenLogprob, ...] | None]:
        route = served_route(route, self.model_name)
        body = _build_request_body(
            prompt,
            json_schema,
            route,
            structured_mode=self.structured_mode,
            max_output_tokens=max_output_tokens,
        )
        if logprobs:
            body["logprobs"] = True

        if self.breaker is not None:
            self.breaker.before_call()
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=route.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await _asked(client, body)
                if route.thinking_off == "token_budget" and _refuses_budget(response):
                    body = _build_request_body(
                        prompt,
                        json_schema,
                        _by_template(prompt, route),
                        structured_mode=self.structured_mode,
                        max_output_tokens=max_output_tokens,
                    )
                    if logprobs:
                        body["logprobs"] = True
                    response = await _asked(client, body)
                if logprobs and _refuses_logprobs(response):
                    # A server may refuse them for a reply this long: the model server
                    # run with --parallel answers 400 past one token
                    # (measured 2026-12-09). The answer is the same without
                    # them, so it is asked for again unscored, and nothing
                    # it reads applies itself (no confidence). Said in the
                    # log, so a deployment can see its threshold is inert.
                    _LOG.warning(
                        "model server refused logprobs; answered unscored (model=%s prompt=%s@%s)",
                        route.model,
                        prompt.prompt_id,
                        prompt.version,
                    )
                    del body["logprobs"]
                    logprobs = False
                    response = await _asked(client, body)
                response.raise_for_status()
                data = response.json()
        except ModelOutputInvalidError:
            self._answered_off_schema(prompt, route)
            raise
        except httpx.TimeoutException as exc:
            if self.breaker is not None:
                self.breaker.record_failure()
            raise InfrastructureError(
                "model provider timed out",
                details={"provider": self.provider, "model": route.model},
            ) from exc
        except httpx.HTTPError as exc:
            if self.breaker is not None:
                self.breaker.record_failure()
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            # The status alone, never the body, which may quote the prompt; a
            # connection that broke says how (httpx's words or `_joined`'s).
            _LOG.warning(
                "model server request failed: %s (model=%s prompt=%s@%s)",
                status if status is not None else f"{type(exc).__name__}: {exc}",
                route.model,
                prompt.prompt_id,
                prompt.version,
            )
            raise InfrastructureError(
                "model provider request failed",
                details={"provider": self.provider, "error": type(exc).__name__, "status": status},
            ) from exc
        if self.breaker is not None:
            self.breaker.record_success()

        usage = _usage(self.provider, route.model, data.get("usage"))
        if _cut(data):
            _LOG.warning(
                "model answer cut at the output limit (model=%s prompt=%s@%s, asked %s tokens)",
                route.model,
                prompt.prompt_id,
                prompt.version,
                # What was sent: the step's room and its route's thinking.
                body.get("max_tokens", body.get("max_completion_tokens")),
            )
            # A `ModelAnswerCutError` that carries what the call spent, so the
            # gateway charges it.
            raise ModelAnswerCutOffError(usage)

        try:
            choice = data["choices"][0]
            message = choice["message"]
            parsed = _extract_json_object(str(message.get("content") or ""))
        except (KeyError, IndexError, ValueError, json.JSONDecodeError) as exc:
            raise InfrastructureError(
                "model provider returned an unparseable response",
                details={"provider": self.provider},
            ) from exc

        reasoning = message.get("reasoning_content")
        tokens = _token_logprobs(choice, str(message.get("content") or "")) if logprobs else None
        return parsed, usage, str(reasoning) if reasoning else None, tokens

    async def stream_json(
        self,
        prompt: RenderedPrompt,
        json_schema: dict[str, object],
        route: ModelRoute,
        *,
        max_output_tokens: int | None,
    ) -> AsyncGenerator[str | StreamedAnswer, None]:
        """`complete_json` with ``stream: true``: the visible text as the
        server sends it (a thinking model's reasoning is not visible text),
        then the parsed answer. ``timeout_seconds`` is the longest silence,
        so a model still loading is waited for as long as an unstreamed call
        waits, and closing this generator closes the connection, which ends
        the generation on the server. A server that refuses the thinking
        budget is asked by its chat template, and an answer that breaks off
        or stops at its limit is never the answer, both as `complete_json`
        has it; the refusal comes before any text, so nothing is shown
        twice."""
        route = served_route(route, self.model_name)
        if self.breaker is not None:
            self.breaker.before_call()
        written: list[str] = []
        usage: ModelUsage | None = None
        finish: str | None = None
        asked: ModelRoute | None = route
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=route.timeout_seconds,
                transport=self.transport,
            ) as client:
                while asked is not None:
                    body = {
                        **_build_request_body(
                            prompt,
                            json_schema,
                            asked,
                            structured_mode=self.structured_mode,
                            max_output_tokens=max_output_tokens,
                        ),
                        "stream": True,
                        "stream_options": {"include_usage": True},
                    }
                    async with client.stream("POST", "/chat/completions", json=body) as response:
                        if response.is_error:
                            await response.aread()
                            if asked.thinking_off == "token_budget" and _refuses_budget(response):
                                asked = _by_template(prompt, route)
                                continue
                            _raise_off_schema(_body(response))
                        response.raise_for_status()
                        async for line in response.aiter_lines():
                            chunk = _chunk(line)
                            if chunk is None:
                                continue
                            if chunk.get("usage"):
                                usage = _usage(self.provider, route.model, chunk["usage"])
                            for choice in chunk.get("choices") or []:
                                finish = choice.get("finish_reason") or finish
                                text = (choice.get("delta") or {}).get("content")
                                if text:
                                    written.append(text)
                                    yield text
                    asked = None
            if finish is None:
                raise httpx.RemoteProtocolError("the answer ended before it was finished")
        except ModelOutputInvalidError:
            self._answered_off_schema(prompt, route)
            raise
        except httpx.TimeoutException as exc:
            if self.breaker is not None:
                self.breaker.record_failure()
            raise InfrastructureError(
                "model provider timed out",
                details={"provider": self.provider, "model": route.model},
            ) from exc
        except httpx.HTTPError as exc:
            if self.breaker is not None:
                self.breaker.record_failure()
            raise InfrastructureError(
                "model provider request failed",
                details={"provider": self.provider, "error": type(exc).__name__},
            ) from exc
        if self.breaker is not None:
            self.breaker.record_success()
        if finish == "length":
            raise ModelAnswerCutOffError(usage or _usage(self.provider, route.model, None))
        try:
            parsed = _extract_json_object("".join(written))
        except (ValueError, json.JSONDecodeError) as exc:
            raise InfrastructureError(
                "model provider returned an unparseable response",
                details={"provider": self.provider},
            ) from exc
        yield StreamedAnswer(parsed, usage)

    def _answered_off_schema(self, prompt: RenderedPrompt, route: ModelRoute) -> None:
        """The server worked and refused its model's answer: said in the log,
        and never a failure of the server's."""
        if self.breaker is not None:
            self.breaker.record_success()
        _LOG.warning(
            "model server refused its answer as off the schema (model=%s prompt=%s@%s)",
            route.model,
            prompt.prompt_id,
            prompt.version,
        )


async def _asked(client: httpx.AsyncClient, body: dict[str, object]) -> httpx.Response:
    """The server's answer to ``body``, whole, asked for as a stream.

    Unstreamed, the server sends nothing until its last token, and a proxy in
    front of it ends a request that silent: the team's server is behind Cloudflare,
    which answered 524 after 126 s to every long reading (measured
    2026-12-23), so a PO of twenty lines could never be read, however often it
    was asked again. Streamed, the first bytes came in 0.7 s. The route's
    timeout is then the longest silence, and ``max_tokens`` bounds the answer.
    A refusal, and a server that answers whole all the same, are returned as
    they came."""
    asked = {**body, "stream": True, "stream_options": {"include_usage": True}}
    async with client.stream("POST", "/chat/completions", json=asked) as response:
        if "text/event-stream" not in response.headers.get("content-type", ""):
            await response.aread()
            _raise_off_schema(_body(response))
            return response
        whole = await _joined(response)
    return httpx.Response(response.status_code, json=whole, request=response.request)


async def _joined(response: httpx.Response) -> dict[str, object]:
    """A streamed answer as the one body the server sends unstreamed. One
    that breaks off (an error in the stream, no finish reason) is a failed
    request, never a shorter answer."""
    message: dict[str, str] = {}
    tokens: list[object] = []
    finish: str | None = None
    usage: object = None
    async for line in response.aiter_lines():
        chunk = _chunk(line)
        if chunk is None:
            continue
        usage = chunk.get("usage") or usage
        for choice in (chunk.get("choices") or [])[:1]:
            delta = choice.get("delta") or {}
            for part in ("content", "reasoning_content"):
                if delta.get(part):
                    message[part] = message.get(part, "") + str(delta[part])
            tokens.extend((choice.get("logprobs") or {}).get("content") or [])
            finish = choice.get("finish_reason") or finish
    if finish is None:
        raise httpx.RemoteProtocolError("the answer ended before it was finished")
    choice = {"message": message, "finish_reason": finish, "logprobs": {"content": tokens}}
    return {"choices": [choice], "usage": usage}


def _chunk(line: str) -> dict[str, Any] | None:
    """One line of a streamed answer, read; None for a line that carries no
    part of it. An error the server sent in the stream is a failed request."""
    payload = line.removeprefix("data:").strip()
    if not line.startswith("data:") or payload == "[DONE]":
        return None
    try:
        chunk = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise httpx.RemoteProtocolError("a streamed part is no JSON") from exc
    _raise_off_schema(chunk)
    if not isinstance(chunk, dict) or chunk.get("error"):
        error = chunk.get("error") if isinstance(chunk, dict) else None
        kind = (error.get("type") or error.get("code")) if isinstance(error, dict) else None
        raise httpx.RemoteProtocolError(f"the server broke off its answer ({kind})")
    return chunk


def _by_template(prompt: RenderedPrompt, route: ModelRoute) -> ModelRoute:
    """``route`` for a one server that will not take the thinking budget (an
    older one, or its grammar refusing the pair): asked the way every version
    takes, its chat template, where the schema is told and not enforced. Said
    in the log, so a site can see its answers are not held to the schema."""
    _LOG.warning(
        "model server refused the thinking budget; asked by its chat "
        "template (model=%s prompt=%s@%s)",
        route.model,
        prompt.prompt_id,
        prompt.version,
    )
    return route.model_copy(update={"thinking_off": "chat_template"})


def _raise_off_schema(body: object) -> None:
    """Raises when ``body`` is a server saying its model's answer missed the
    schema: the model server tells the model the schema, checks the answer and sends
    ``structured_output_failed`` in its place, as a 502 or inside the stream
    (0.2.42, read 2026-12-25). Read as a broken server, the same request went
    out again and missed the same way."""
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict) and error.get("code") == "structured_output_failed":
        raise ModelOutputInvalidError("the model server refused its answer as off the schema")


def _body(response: httpx.Response) -> object:
    """A whole answer's JSON, or None: a proxy's error page is not one."""
    try:
        return response.json()
    except ValueError:
        return None


def _usage(provider: str, model: str, data: object) -> ModelUsage:
    """Chat-completions' ``usage``, reasoning tokens included where the
    server reports them (``completion_tokens_details.reasoning_tokens``).

    The server's numbers are its word, not ours: one that is not a count
    reads as 0, never as an error that would break the step, and reasoning
    is never more than the output it is part of (`ck_model_calls_usage`
    would refuse the whole call's record otherwise)."""
    usage = data if isinstance(data, dict) else {}
    details = usage.get("completion_tokens_details")
    output = _count(usage.get("completion_tokens"))
    return ModelUsage(
        provider=provider,
        model=model,
        input_tokens=_count(usage.get("prompt_tokens")),
        output_tokens=output,
        reasoning_tokens=min(
            output, _count(details.get("reasoning_tokens") if isinstance(details, dict) else None)
        ),
    )


def _count(value: object) -> int:
    """A token count the server sent, or 0 when it is not one."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return 0
    try:
        return max(0, int(value))
    except ValueError:
        return 0


def served_route(route: ModelRoute, model_name: str | None) -> ModelRoute:
    """``route`` under the name its server serves the model by, so the call,
    its usage record and its log all name what actually answered."""
    return route if model_name is None else route.model_copy(update={"model": model_name})


def _build_request_body(
    prompt: RenderedPrompt,
    json_schema: dict[str, object],
    route: ModelRoute,
    *,
    structured_mode: str,
    max_output_tokens: int | None,
) -> dict[str, object]:
    is_reasoner = "reasoner" in route.model or route.model.endswith("-r1")
    if _off_by_template(route):
        # The schema rides in the template's own slot (`thinking_fields`):
        # with thinking off, one server's grammar refuses any
        # `response_format` (400 "grammar binding failed", the customer site
        # 2026-12-21). Nothing enforces it on the server, so the answer is
        # held to it after, by the gateway, as every answer is.
        messages = [
            {"role": "system", "content": prompt.system},
            {"role": "user", "content": _user_content(prompt)},
        ]
        response_format: dict[str, object] | None = None
    elif structured_mode == "json_object" or is_reasoner:
        schema_hint = (
            "\n\nTrả về DUY NHẤT một JSON object hợp lệ đúng schema sau, "
            "không kèm giải thích:\n" + json.dumps(json_schema, ensure_ascii=False)
        )
        messages = [
            {"role": "system", "content": prompt.system + schema_hint},
            {"role": "user", "content": _user_content(prompt)},
        ]
        response_format = None if is_reasoner else {"type": "json_object"}
    else:
        messages = [
            {"role": "system", "content": prompt.system},
            {"role": "user", "content": _user_content(prompt)},
        ]
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": "structured_output", "schema": json_schema},
        }

    body: dict[str, object] = {"model": route.model, "messages": messages}
    if response_format is not None:
        body["response_format"] = response_format
    if route.temperature is not None:
        body["temperature"] = route.temperature
    body.update(thinking_fields(route, json_schema))
    if max_output_tokens:
        reasoning_family = route.model.startswith(("gpt-5", "o1", "o3", "o4"))
        body["max_completion_tokens" if reasoning_family else "max_tokens"] = max_output_tokens + (
            route.reasoning_tokens or 0
        )
    return body


def thinking_fields(
    route: ModelRoute, json_schema: dict[str, object] | None = None
) -> dict[str, object]:
    """The keys that tell a chat-completions server how much ``route``
    thinks. Read by every caller that sends a route's thinking (this
    adapter, the agent turn's chat model, `scripts/warm_model.py`), so none
    sends a server a value it refuses.

    ``reasoning_effort`` is the key itself: "none" is how Ollama, the model server or
    vLLM with a Qwen3 template is told not to think; unset, the server's
    default applies, which for a thinking model is to think. A route whose
    server stops thinking by its chat template (`ModelRoute.thinking_off`)
    sends ``chat_template_kwargs`` in its place, never both (one server
    refuses the pair), with the step's schema, where it has one, in the
    template's ``json_schema`` slot. A "token_budget" server is told the most
    tokens it may think: one where the route does not think, else the room
    the route declares (`reasoning_tokens`)."""
    if route.thinking_off == "token_budget" and route.reasoning_effort is not None:
        if route.reasoning_effort == "none":
            return {"reasoning_effort": "low", "thinking_budget_tokens": 1}
        budget = (
            {"thinking_budget_tokens": route.reasoning_tokens} if route.reasoning_tokens else {}
        )
        return {"reasoning_effort": route.reasoning_effort, **budget}
    if _off_by_template(route):
        kwargs: dict[str, object] = {"enable_thinking": False}
        if json_schema is not None:
            kwargs["json_schema"] = json_schema
        return {"chat_template_kwargs": kwargs}
    if route.reasoning_effort is not None:
        return {"reasoning_effort": route.reasoning_effort}
    return {}


def _off_by_template(route: ModelRoute) -> bool:
    return route.reasoning_effort == "none" and route.thinking_off == "chat_template"


def _user_content(prompt: RenderedPrompt) -> object:
    """The user message: its text, and each image after it as an
    ``image_url`` part (chat-completions' multimodal content), when the
    prompt carries any."""
    if not prompt.images:
        return prompt.user
    return [
        {"type": "text", "text": prompt.user},
        *({"type": "image_url", "image_url": {"url": image.data_url}} for image in prompt.images),
    ]


def _cut(data: object) -> bool:
    """Whether the server stopped the first choice at its output limit."""
    try:
        return bool(data["choices"][0].get("finish_reason") == "length")  # type: ignore[index]
    except (KeyError, IndexError, TypeError, AttributeError):
        return False


def _refuses_budget(response: httpx.Response) -> bool:
    """A 400 about the thinking budget or the grammar beside it, not about
    the request otherwise (a prompt too long, an unknown model)."""
    text = response.text.lower() if response.status_code == 400 else ""
    return "thinking_budget" in text or "grammar" in text


def _refuses_logprobs(response: httpx.Response) -> bool:
    """A 400 whose message names ``logprobs``: the server will not send
    them, which says nothing about the request otherwise."""
    return response.status_code == 400 and "logprobs" in response.text.lower()


def _token_logprobs(choice: dict[str, object], content: str) -> tuple[TokenLogprob, ...] | None:
    """The answer's tokens with their log-probabilities, as chat-completions
    returns them (``choices[0].logprobs.content``, each ``{token, logprob}``),
    or None when the server sent none, or sent tokens that do not spell the
    answer: a score of other text would be a score of nothing."""
    logprobs = choice.get("logprobs")
    entries = logprobs.get("content") if isinstance(logprobs, dict) else None
    if not isinstance(entries, list) or not entries:
        return None
    tokens: list[TokenLogprob] = []
    for entry in entries:
        if not isinstance(entry, dict):
            return None
        token, logprob = entry.get("token"), entry.get("logprob")
        if not isinstance(token, str) or not isinstance(logprob, int | float):
            return None
        tokens.append(TokenLogprob(token, min(0.0, float(logprob))))
    if "".join(t.text for t in tokens) != content:
        return None
    return tuple(tokens)


def _extract_json_object(content: str) -> dict[str, object]:
    """Parse a JSON object from model text, tolerating code fences/preambles.

    Strict path first; reasoning models sometimes wrap the object in ```json
    fences or prepend prose, so fall back to the outermost {...} slice.
    """
    text = content.strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("model returned no JSON object") from None
        parsed = json.loads(text[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("model returned non-object JSON")
    return parsed
