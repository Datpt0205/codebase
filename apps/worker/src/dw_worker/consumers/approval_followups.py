"""The `approval_followups` lane: every 15 minutes, each
pending approval stepped by `dw_platform.application.approval_followups.
ApprovalFollowups`, which decides and tells; this module paces it.

A quarter of an hour is noise beside a wait counted in working hours, and
one small read per workspace with a pending approval each tick.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Final, Protocol

from dw_platform.application.approval_followups import FollowupTick

logger = logging.getLogger("dw_worker.approval_followups")

INTERVAL_SECONDS: Final = 15 * 60.0


class FollowupsPort(Protocol):
    async def tick(self, now: datetime) -> FollowupTick: ...


def build_approval_followups_consumer(
    lane: FollowupsPort, clock: Callable[[], datetime]
) -> Callable[[], Awaitable[None]]:
    async def consume() -> None:
        tick = await lane.tick(clock())
        if tick.told:
            logger.info("approval_followups: %d person(s) told of a pending approval", tick.told)

    return consume
