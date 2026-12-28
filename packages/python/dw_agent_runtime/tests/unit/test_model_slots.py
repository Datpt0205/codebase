"""The model server's queue (`model.slots`): who goes next,
and the transport that waits its turn and holds its slot until the answer
is read."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field

import httpx
import pytest

from dw_agent_runtime.adapters.model_slots import GatedTransport, prefix_of
from dw_agent_runtime.model.slots import (
    AFFINITY_LIMIT_MS,
    ModelPriority,
    SlotWaitTimeoutError,
    Waiter,
    model_priority,
    next_holder,
)

pytestmark = pytest.mark.unit

CHAT, MAIL, BG = ModelPriority.INTERACTIVE, ModelPriority.INTAKE, ModelPriority.BACKGROUND


def _w(token: str, priority: ModelPriority, prefix: str, since: int) -> Waiter:
    return Waiter(token, priority, prefix, since)


def test_a_person_goes_before_mail_and_mail_before_background() -> None:
    waiters = [_w("bg", BG, "x", 0), _w("mail", MAIL, "y", 5), _w("chat", CHAT, "z", 9)]
    assert next_holder(waiters, "x", 10) == waiters[2]
    assert next_holder(waiters[:2], "x", 10) == waiters[1]


def test_within_a_priority_the_prompt_the_server_holds_goes_first() -> None:
    waiters = [_w("old", MAIL, "other", 0), _w("same", MAIL, "held", 5)]
    assert next_holder(waiters, "held", 10).token == "same"  # type: ignore[union-attr]
    # Not across priorities: a person never waits for a lane's warm prompt.
    assert next_holder([*waiters, _w("chat", CHAT, "cold", 9)], "held", 10).token == "chat"  # type: ignore[union-attr]


def test_the_oldest_is_never_passed_over_past_the_limit() -> None:
    waiters = [_w("old", MAIL, "other", 0), _w("same", MAIL, "held", 5)]
    assert next_holder(waiters, "held", AFFINITY_LIMIT_MS).token == "old"  # type: ignore[union-attr]
    assert next_holder([], "held", 0) is None


def test_the_prefix_is_the_system_message_only() -> None:
    def request(system: str, user: str) -> httpx.Request:
        body = {
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]
        }
        return httpx.Request("POST", "http://m/v1/chat/completions", json=body)

    assert (
        prefix_of(request("S", "a")) == prefix_of(request("S", "b")) != prefix_of(request("T", "a"))
    )
    assert prefix_of(httpx.Request("POST", "http://m", content=b"not json")) == ""


@dataclass
class _Lease:
    log: list[str]
    name: str

    async def release(self) -> None:
        self.log.append(f"release {self.name}")


@dataclass
class _Slots:
    """One slot, in memory: callers in the order `next_holder` picks."""

    log: list[str] = field(default_factory=list)
    asked: list[tuple[ModelPriority, str]] = field(default_factory=list)
    refuse: bool = False

    async def acquire(
        self, *, priority: ModelPriority, prefix: str, max_wait_seconds: float
    ) -> _Lease:
        self.asked.append((priority, prefix))
        if self.refuse:
            raise SlotWaitTimeoutError("busy")
        self.log.append(f"acquire {priority.name}")
        return _Lease(self.log, priority.name)


class _Server(httpx.AsyncBaseTransport):
    def __init__(self, log: list[str]) -> None:
        self.log = log

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.log.append("server")
        return httpx.Response(200, json={"ok": True})


def _body() -> dict[str, object]:
    return {"messages": [{"role": "system", "content": "S"}, {"role": "user", "content": "u"}]}


async def test_the_slot_is_held_until_the_answer_is_read_and_then_released() -> None:
    slots = _Slots()
    transport = GatedTransport(slots, ModelPriority.INTERACTIVE, inner=_Server(slots.log))
    async with httpx.AsyncClient(transport=transport, base_url="http://m") as client:
        response = await client.post("/v1/chat/completions", json=_body())
    assert response.json() == {"ok": True}
    assert slots.log == ["acquire INTERACTIVE", "server", "release INTERACTIVE"]
    # Closing a client keeps the shared pool: the transport serves the next one.
    async with httpx.AsyncClient(transport=transport, base_url="http://m") as client:
        await client.post("/v1/chat/completions", json=_body())
    assert slots.log.count("server") == 2


async def test_a_lane_says_its_priority_for_its_own_calls_only() -> None:
    slots = _Slots()
    transport = GatedTransport(slots, ModelPriority.BACKGROUND, inner=_Server(slots.log))

    async def call(priority: ModelPriority | None) -> None:
        if priority is not None:
            model_priority.set(priority)
        async with httpx.AsyncClient(transport=transport, base_url="http://m") as client:
            await client.post("/v1/chat/completions", json=_body())

    await asyncio.gather(
        asyncio.create_task(call(ModelPriority.INTAKE)), asyncio.create_task(call(None))
    )
    assert sorted(p for p, _ in slots.asked) == [ModelPriority.INTAKE, ModelPriority.BACKGROUND]
    # The prefix the queue is told is the system message's digest.
    assert {x for _, x in slots.asked} == {
        prefix_of(httpx.Request("POST", "http://m", json=_body()))
    }


async def test_no_slot_in_time_is_the_server_timing_out_and_nothing_is_sent() -> None:
    slots = _Slots(refuse=True)
    transport = GatedTransport(slots, ModelPriority.INTERACTIVE, inner=_Server(slots.log))
    async with httpx.AsyncClient(transport=transport, base_url="http://m") as client:
        with pytest.raises(httpx.TimeoutException):
            await client.post("/v1/chat/completions", content=json.dumps(_body()))
    assert "server" not in slots.log


async def test_a_server_that_fails_still_frees_the_slot() -> None:
    slots = _Slots()

    class _Down(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("down", request=request)

    transport = GatedTransport(slots, ModelPriority.INTAKE, inner=_Down())
    async with httpx.AsyncClient(transport=transport, base_url="http://m") as client:
        with pytest.raises(httpx.ConnectError):
            await client.post("/v1/chat/completions", json=_body())
    assert slots.log == ["acquire INTAKE", "release INTAKE"]
