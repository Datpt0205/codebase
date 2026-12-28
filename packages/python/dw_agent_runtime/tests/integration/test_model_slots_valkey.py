"""The model server's queue held in a real Valkey (`adapters.model_slots`):
two callers that would each be a process, one slot, the order `next_holder`
gives, and a holder that dies freeing its slot by its lease running out."""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator

import pytest
import redis.asyncio as aioredis

from dw_agent_runtime.adapters.model_slots import ValkeyModelSlots
from dw_agent_runtime.model.slots import ModelPriority, SlotWaitTimeoutError

pytestmark = pytest.mark.integration

# The compose stack's Valkey on the host (`make infra-up`, published on
# DW_VALKEY_HOST_PORT, 6379 unless set, as CI runs it), database 15.
URL = os.environ.get(
    "DW_TEST_VALKEY_URL",
    f"redis://localhost:{os.environ.get('DW_VALKEY_HOST_PORT', '6379')}/15",
)


@pytest.fixture
async def client() -> AsyncIterator[aioredis.Redis]:
    found: aioredis.Redis = aioredis.from_url(URL, decode_responses=True)  # type: ignore[no-untyped-call]
    await found.ping()  # unreachable fails here: an integration test never skips
    yield found
    await found.aclose()


def _slots(
    client: aioredis.Redis, server: str, capacity: int = 1, **kw: int | float
) -> ValkeyModelSlots:
    return ValkeyModelSlots(
        client=client,
        server=server,
        capacity=capacity,
        poll_seconds=0.02,
        **kw,  # type: ignore[arg-type]
    )


async def test_a_person_is_handed_the_slot_before_a_lane_that_waited_longer(
    client: aioredis.Redis,
) -> None:
    server = f"test-{uuid.uuid4().hex}"
    holder = await _slots(client, server).acquire(
        priority=ModelPriority.INTAKE, prefix="a", max_wait_seconds=1
    )
    order: list[str] = []

    async def wait(name: str, priority: ModelPriority) -> None:
        lease = await _slots(client, server).acquire(
            priority=priority, prefix="b", max_wait_seconds=5
        )
        order.append(name)
        await asyncio.sleep(0.05)
        await lease.release()

    lane = asyncio.create_task(wait("lane", ModelPriority.BACKGROUND))
    await asyncio.sleep(0.2)
    person = asyncio.create_task(wait("person", ModelPriority.INTERACTIVE))
    await asyncio.sleep(0.2)
    assert order == []  # one slot, held
    await holder.release()
    await asyncio.gather(lane, person)
    assert order == ["person", "lane"]


async def test_a_full_server_makes_a_caller_wait_then_time_out(client: aioredis.Redis) -> None:
    server = f"test-{uuid.uuid4().hex}"
    holder = await _slots(client, server).acquire(
        priority=ModelPriority.INTERACTIVE, prefix="a", max_wait_seconds=1
    )
    with pytest.raises(SlotWaitTimeoutError):
        await _slots(client, server).acquire(
            priority=ModelPriority.INTERACTIVE, prefix="a", max_wait_seconds=0.3
        )
    await holder.release()
    again = await _slots(client, server).acquire(
        priority=ModelPriority.INTERACTIVE, prefix="a", max_wait_seconds=1
    )
    await again.release()


async def test_a_holder_that_dies_frees_the_slot_when_its_lease_runs_out(
    client: aioredis.Redis,
) -> None:
    server = f"test-{uuid.uuid4().hex}"
    dead = _slots(client, server, lease_ms=300, renew_seconds=60)
    lease = await dead.acquire(priority=ModelPriority.INTAKE, prefix="a", max_wait_seconds=1)
    # The process dies: its renewing stops and it never releases.
    renewing = getattr(lease, "renewing", None)
    assert renewing is not None
    renewing.cancel()
    taken = await _slots(client, server).acquire(
        priority=ModelPriority.INTAKE, prefix="a", max_wait_seconds=2
    )
    await taken.release()


async def test_lanes_never_take_the_slot_kept_for_a_person(client: aioredis.Redis) -> None:
    server = f"test-{uuid.uuid4().hex}"
    slots = _slots(client, server, capacity=2)
    reading = await slots.acquire(priority=ModelPriority.INTAKE, prefix="a", max_wait_seconds=1)
    for lane in (ModelPriority.INTAKE, ModelPriority.BACKGROUND):
        with pytest.raises(SlotWaitTimeoutError):
            await slots.acquire(priority=lane, prefix="a", max_wait_seconds=0.2)
    person = await slots.acquire(
        priority=ModelPriority.INTERACTIVE, prefix="b", max_wait_seconds=0.5
    )
    await reading.release()
    # A person's question does not keep the lanes from their own slot.
    after = await slots.acquire(priority=ModelPriority.INTAKE, prefix="a", max_wait_seconds=0.5)
    await after.release()
    await person.release()
