"""The `mail_folder_watch` lane sets `dw_mail_folders_quiet` per tenant from
each tick's count, the gauge `DwMailFolderQuiet` reads,
and hands the watch the clock's time."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from dw_observability.metrics import DW_MAIL_FOLDERS_QUIET
from dw_observability.telemetry import RecordingTelemetry
from dw_platform.application.mail_folder_watch import WatchTick
from dw_worker.consumers.mail_folder_watch import build_mail_folder_watch_consumer

pytestmark = pytest.mark.unit

A, B = uuid.uuid4(), uuid.uuid4()
NOW = datetime(2026, 11, 27, 3, 0, tzinfo=UTC)


class _Watch:
    def __init__(self, *ticks: dict[uuid.UUID, int]) -> None:
        self.ticks = list(ticks)
        self.asked: list[datetime] = []

    async def tick(self, now: datetime) -> WatchTick:
        self.asked.append(now)
        return WatchTick(self.ticks.pop(0))


async def test_each_tick_sets_each_tenants_quiet_count() -> None:
    telemetry = RecordingTelemetry()
    watch = _Watch({A: 2, B: 0}, {A: 0, B: 0})
    lane = build_mail_folder_watch_consumer(watch, telemetry, lambda: NOW)

    await lane()
    await lane()

    assert watch.asked == [NOW, NOW]
    assert telemetry.gauges == [
        (DW_MAIL_FOLDERS_QUIET, 2, {"tenant_id": str(A)}),
        (DW_MAIL_FOLDERS_QUIET, 0, {"tenant_id": str(B)}),
        (DW_MAIL_FOLDERS_QUIET, 0, {"tenant_id": str(A)}),
        (DW_MAIL_FOLDERS_QUIET, 0, {"tenant_id": str(B)}),
    ]
