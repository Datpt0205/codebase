"""The `approval_followups` lane hands the platform's lane the clock's time
each tick; a failing tick is the registry's to count, so
it is raised, never swallowed."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from dw_platform.application.approval_followups import FollowupTick
from dw_worker.consumers.approval_followups import build_approval_followups_consumer

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 24, 1, 0, tzinfo=UTC)


class _Lane:
    def __init__(self, fail: bool = False) -> None:
        self.asked: list[datetime] = []
        self.fail = fail

    async def tick(self, now: datetime) -> FollowupTick:
        self.asked.append(now)
        if self.fail:
            raise RuntimeError("database gone")
        return FollowupTick(told=3)


async def test_each_tick_asks_the_lane_at_the_clocks_time() -> None:
    lane = _Lane()
    consume = build_approval_followups_consumer(lane, lambda: NOW)

    await consume()
    await consume()

    assert lane.asked == [NOW, NOW]


async def test_a_failing_tick_is_raised_for_the_registry_to_count() -> None:
    consume = build_approval_followups_consumer(_Lane(fail=True), lambda: NOW)

    with pytest.raises(RuntimeError, match="database gone"):
        await consume()
