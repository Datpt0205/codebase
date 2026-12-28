"""The model server's queue across processes, held in Valkey, and the HTTP
transport every call to that server goes through (`dw_agent_runtime.model.slots`).

Valkey holds only who waits and who holds a slot, each with a short life: a
holder renews its lease while its call runs, a waiter its mark while it
waits, so a process that dies frees its place within seconds. Nothing here
is a record of anything (CLAUDE.md: Valkey is never a source of truth).

When Valkey cannot be reached the call goes ahead ungated and the log says
so: the gate orders the work and keeps a person from waiting behind a lane,
it decides nothing about who may do what, and refusing every model call
because the queue's store is down would stop the worker's AI for an outage of a
cache.

The transport is shared by every client of one server, so its connection
pool lives with the process: closing a client does not close it.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final

import httpx
import redis.asyncio as aioredis
from redis.exceptions import RedisError

from dw_agent_runtime.model.slots import (
    ModelPriority,
    ModelSlotLease,
    ModelSlotsPort,
    SlotWaitTimeoutError,
    Waiter,
    model_priority,
    next_holder,
)

_LOG = logging.getLogger("dw_agent_runtime.model_slots")

# How long a caller of each priority waits for a slot before its call fails
# as the server being busy (an `InfrastructureError`, which a worker job retries
# and "Hỏi DW" says in words). A mail job waits under the processing queue's
# reaper (15 minutes, `PROCESSING_STALE_AFTER`).
MAX_WAIT_SECONDS: Final[Mapping[ModelPriority, float]] = MappingProxyType(
    {
        ModelPriority.INTERACTIVE: 120.0,
        ModelPriority.INTAKE: 600.0,
        ModelPriority.BACKGROUND: 1800.0,
    }
)


_PERSON: Final = "person-"


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class _NoLease:
    async def release(self) -> None:
        return None


@dataclass
class _ValkeyLease:
    slots: ValkeyModelSlots
    token: str
    renewing: asyncio.Task[None] | None = None
    released: bool = False

    async def release(self) -> None:
        if self.released:
            return
        self.released = True
        if self.renewing is not None:
            self.renewing.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.renewing
        with contextlib.suppress(RedisError):
            await self.slots.client.zrem(self.slots.holders_key, self.token)


@dataclass
class ValkeyModelSlots:
    """Implements `ModelSlotsPort` for one server, in Valkey. ``capacity`` is
    the slots the server answers at once (the model server's `--parallel`). With two or
    more, one is kept for a person waiting on a screen: a lane's reading runs
    for minutes, and lanes holding every slot would leave the person's
    question to time out behind them."""

    client: aioredis.Redis
    server: str
    capacity: int
    clock_ms: Callable[[], int] = _now_ms
    poll_seconds: float = 0.15
    # A holder's lease, renewed every `renew_seconds` while its call runs.
    lease_ms: int = 15_000
    renew_seconds: float = 5.0
    # A waiter not seen for this long has gone.
    waiter_ttl_ms: int = 5_000

    @property
    def holders_key(self) -> str:
        return f"dw:model-slots:{self.server}:holders"

    @property
    def _waiters_key(self) -> str:
        return f"dw:model-slots:{self.server}:waiters"

    @property
    def _last_key(self) -> str:
        return f"dw:model-slots:{self.server}:last"

    @property
    def _lock_key(self) -> str:
        return f"dw:model-slots:{self.server}:lock"

    async def acquire(
        self, *, priority: ModelPriority, prefix: str, max_wait_seconds: float
    ) -> ModelSlotLease:
        # The holders' list says who is a person's by the token itself.
        token = f"{_PERSON if priority is ModelPriority.INTERACTIVE else ''}{uuid.uuid4().hex}"
        since = self.clock_ms()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max_wait_seconds
        try:
            while True:
                if await self._try(token, priority, prefix, since):
                    lease = _ValkeyLease(self, token)
                    lease.renewing = asyncio.create_task(self._renew(token))
                    return lease
                if loop.time() >= deadline:
                    await self._forget(token)
                    raise SlotWaitTimeoutError(
                        f"no {self.server} model slot in {max_wait_seconds}s"
                    )
                await asyncio.sleep(self.poll_seconds)
        except RedisError as exc:
            _LOG.warning(
                "model slots for %s unreadable (%s): the call goes ungated",
                self.server,
                type(exc).__name__,
            )
            with contextlib.suppress(RedisError):
                await self._forget(token)
            return _NoLease()

    async def _try(self, token: str, priority: ModelPriority, prefix: str, since: int) -> bool:
        now = self.clock_ms()
        mark = json.dumps({"p": int(priority), "x": prefix, "s": since, "seen": now})
        await self.client.hset(self._waiters_key, token, mark)  # type: ignore[misc]
        if not await self.client.set(self._lock_key, token, nx=True, px=2_000):
            return False
        try:
            await self.client.zremrangebyscore(self.holders_key, "-inf", now)
            marks: dict[str, str] = await self.client.hgetall(self._waiters_key)  # type: ignore[misc]
            waiters: list[Waiter] = []
            gone: list[str] = []
            for other, raw in marks.items():
                seen = json.loads(raw)
                if now - int(seen["seen"]) > self.waiter_ttl_ms:
                    gone.append(other)
                    continue
                waiters.append(
                    Waiter(other, ModelPriority(int(seen["p"])), str(seen["x"]), int(seen["s"]))
                )
            if gone:
                await self.client.hdel(self._waiters_key, *gone)  # type: ignore[misc]
            holders: list[str] = await self.client.zrange(self.holders_key, 0, -1)
            if len(holders) >= self.capacity:
                return False
            lanes = sum(not holder.startswith(_PERSON) for holder in holders)
            if priority is not ModelPriority.INTERACTIVE and lanes >= max(1, self.capacity - 1):
                return False
            last = await self.client.get(self._last_key)
            chosen = next_holder(waiters, last, now)
            if chosen is None or chosen.token != token:
                return False
            async with self.client.pipeline(transaction=True) as pipe:
                pipe.zadd(self.holders_key, {token: now + self.lease_ms})
                pipe.hdel(self._waiters_key, token)
                pipe.set(self._last_key, prefix, px=600_000)
                await pipe.execute()
            return True
        finally:
            if await self.client.get(self._lock_key) == token:
                await self.client.delete(self._lock_key)

    async def _renew(self, token: str) -> None:
        while True:
            await asyncio.sleep(self.renew_seconds)
            with contextlib.suppress(RedisError):
                await self.client.zadd(
                    self.holders_key, {token: self.clock_ms() + self.lease_ms}, xx=True
                )

    async def _forget(self, token: str) -> None:
        await self.client.hdel(self._waiters_key, token)  # type: ignore[misc]


def prefix_of(request: httpx.Request) -> str:
    """A digest of the request's system message: equal digests share the
    prompt's fixed part. Empty for a body that has none."""
    try:
        body = json.loads(request.content or b"{}")
        first = (body.get("messages") or [{}])[0]
    except (ValueError, AttributeError, IndexError):
        return ""
    if not isinstance(first, dict) or first.get("role") != "system":
        return ""
    return hashlib.sha256(str(first.get("content") or "").encode("utf-8")).hexdigest()[:16]


@dataclass
class _ReleasingStream(httpx.AsyncByteStream):
    inner: httpx.AsyncByteStream
    lease: ModelSlotLease

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self.inner:
            yield chunk

    async def aclose(self) -> None:
        try:
            await self.inner.aclose()
        finally:
            await self.lease.release()


@dataclass
class GatedTransport(httpx.AsyncBaseTransport):
    """Every request to one model server waits its turn (`ModelSlotsPort`)
    and holds its slot until its response is closed, streamed or not.

    ``default_priority`` is the process's: the API's calls are a person's,
    the worker's a lane's unless the lane says (`model_priority`)."""

    slots: ModelSlotsPort
    default_priority: ModelPriority
    inner: httpx.AsyncBaseTransport = field(default_factory=httpx.AsyncHTTPTransport)
    max_wait_seconds: Mapping[ModelPriority, float] = MAX_WAIT_SECONDS

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        chosen = model_priority.get()
        priority = self.default_priority if chosen is None else chosen
        try:
            lease = await self.slots.acquire(
                priority=priority,
                prefix=prefix_of(request),
                max_wait_seconds=self.max_wait_seconds[priority],
            )
        except SlotWaitTimeoutError as exc:
            raise httpx.PoolTimeout("no model slot within the wait", request=request) from exc
        try:
            response = await self.inner.handle_async_request(request)
        except BaseException:
            await lease.release()
            raise
        assert isinstance(response.stream, httpx.AsyncByteStream)
        return httpx.Response(
            status_code=response.status_code,
            headers=response.headers,
            stream=_ReleasingStream(response.stream, lease),
            extensions=response.extensions,
            request=request,
        )

    async def aclose(self) -> None:
        """Kept open: the pool is the process's, shared by every client."""
        return None
