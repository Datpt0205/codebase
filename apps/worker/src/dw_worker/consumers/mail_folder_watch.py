"""The `mail_folder_watch` lane: every 15 minutes, each
watched mail folder stepped by `dw_platform.application.mail_folder_watch.
MailFolderWatch`, which decides and tells; this module paces it and sets
`dw_mail_folders_quiet` per tenant for the operator's `DwMailFolderQuiet`.

A quarter of an hour is noise beside a quiet time counted in working hours,
and one directory listing and one small read per workspace each tick.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Final, Protocol

from dw_observability.metrics import DW_MAIL_FOLDERS_QUIET
from dw_observability.telemetry import TelemetryPort
from dw_platform.application.mail_folder_watch import WatchTick

logger = logging.getLogger("dw_worker.mail_folder_watch")

INTERVAL_SECONDS: Final = 15 * 60.0


class WatchPort(Protocol):
    async def tick(self, now: datetime) -> WatchTick: ...


def build_mail_folder_watch_consumer(
    watch: WatchPort, telemetry: TelemetryPort, clock: Callable[[], datetime]
) -> Callable[[], Awaitable[None]]:
    async def consume() -> None:
        tick = await watch.tick(clock())
        for tenant_id, quiet in tick.quiet.items():
            telemetry.set_gauge(DW_MAIL_FOLDERS_QUIET, quiet, {"tenant_id": str(tenant_id)})
        if total := sum(tick.quiet.values()):
            logger.warning("mail_folder_watch: %d mail folder(s) quiet", total)

    return consume
