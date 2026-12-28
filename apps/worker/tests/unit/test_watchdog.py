"""A lane whose tick never returns ends the process; one that keeps getting
somewhere never does, however long it takes."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
import yaml
from reachability import REPO_ROOT

from dw_observability.telemetry import NullTelemetry
from dw_worker.consumers import ConsumerRegistry
from dw_worker.main import run_worker
from dw_worker.settings import WorkerSettings
from dw_worker.watchdog import (
    EXIT_LANE_HUNG,
    HungLane,
    LaneWatch,
    ProgressTelemetry,
    mark_progress,
)

pytestmark = pytest.mark.unit


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_only_a_tick_silent_past_its_own_limit_is_hung() -> None:
    clock = Clock()
    watch = LaneWatch(clock=clock)
    with watch.tick("quick", 10), watch.tick("slow", 100):
        clock.now = 10
        assert watch.find_hung() is None
        clock.now = 11
        hung = watch.find_hung()
        assert hung is not None and (hung.name, hung.silent_seconds) == ("quick", 11)
    assert watch.find_hung() is None, "a tick that returned is watched no more"


def test_progress_and_anything_told_to_telemetry_restart_the_clock() -> None:
    clock = Clock()
    watch = LaneWatch(clock=clock)
    telemetry = ProgressTelemetry(NullTelemetry())

    def spanned() -> None:
        with telemetry.span("dw.model.call", {}):
            pass

    signs = [
        mark_progress,
        lambda: telemetry.add_metric("m", 1, {}),
        lambda: telemetry.set_gauge("g", 1, {}),
        spanned,
    ]
    with watch.tick("sales_processing", 10):
        for sign in signs:
            clock.now += 9
            sign()
            clock.now += 9
            assert watch.find_hung() is None
            sign()
        clock.now += 11
        assert watch.find_hung() is not None


async def test_one_lanes_progress_is_not_anothers() -> None:
    clock = Clock()
    watch = LaneWatch(clock=clock)
    gate = asyncio.Event()

    async def hung() -> None:
        with watch.tick("hung", 10):
            await gate.wait()

    async def busy() -> None:
        with watch.tick("busy", 10):
            clock.now = 11
            mark_progress()
            await gate.wait()

    tasks = [asyncio.create_task(hung()), asyncio.create_task(busy())]
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    found = watch.find_hung()
    gate.set()
    await asyncio.gather(*tasks)
    assert found is not None and found.name == "hung"


def test_a_mark_outside_any_lane_does_nothing() -> None:
    mark_progress()


def test_a_lane_states_its_own_limit_and_the_rest_get_the_default() -> None:
    registry = ConsumerRegistry()

    async def consumer() -> None: ...

    registry.register("long", consumer, silence_seconds=99)
    registry.register("plain", consumer)
    assert registry.silence_for("long", 5) == 99
    assert registry.silence_for("plain", 5) == 5
    with pytest.raises(ValueError, match="silence"):
        registry.register("bad", consumer, silence_seconds=0)


async def _watched(
    registry: ConsumerRegistry, tmp_path: Path, **limits: float
) -> tuple[HungLane | None, list[int]]:
    exits: list[int] = []
    watch = LaneWatch(check_seconds=0.02, exit_grace_seconds=5, exit_process=exits.append)
    settings = WorkerSettings(
        heartbeat_file=tmp_path / "hb",
        heartbeat_interval_seconds=0.05,
        poll_interval_seconds=0.01,
    )
    shutdown = asyncio.Event()
    asyncio.get_running_loop().call_later(limits.get("stop_after", 3), shutdown.set)
    hung = await asyncio.wait_for(
        run_worker(settings, registry, shutdown, telemetry=NullTelemetry(), watch=watch), 10
    )
    await asyncio.sleep(0.1)
    return hung, exits


async def test_a_hung_lane_stops_the_worker_and_is_not_itself_told_to_hand_back(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """The others are cancelled, so they hand back what they hold. The hung
    one is not: its job must stay counted, or it would hang every worker."""
    registry = ConsumerRegistry()
    told: list[str] = []

    def lane(name: str) -> object:
        async def consume() -> None:
            try:
                while True:
                    await asyncio.sleep(0.01)
                    if name == "busy":
                        mark_progress()
            except asyncio.CancelledError:
                told.append(name)
                raise

        return consume

    registry.register("hung", lane("hung"), silence_seconds=0.2)  # type: ignore[arg-type]
    registry.register("busy", lane("busy"), silence_seconds=0.2)  # type: ignore[arg-type]
    hung, exits = await _watched(registry, tmp_path)

    assert hung is not None and hung.name == "hung"
    assert exits == [EXIT_LANE_HUNG]
    assert told == ["busy"]
    said = [r.getMessage() for r in caplog.records if r.name == "dw_worker.watchdog"]
    assert said and "lane hung has made no progress" in said[0]
    assert "consume" in said[0], "it says where the lane stands"


async def test_long_work_that_keeps_getting_somewhere_is_never_stopped(tmp_path: Path) -> None:
    registry = ConsumerRegistry()

    async def long_but_alive() -> None:
        for _ in range(100):
            await asyncio.sleep(0.02)
            mark_progress()

    registry.register("erp_sync", long_but_alive, silence_seconds=0.3)
    hung, exits = await _watched(registry, tmp_path, stop_after=1)
    assert (hung, exits) == (None, [])


async def test_a_lane_that_ignores_the_stop_does_not_hold_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("dw_worker.main.STOP_WITHIN_SECONDS", 0.2)
    registry = ConsumerRegistry()
    let_go = asyncio.Event()

    async def stubborn() -> None:
        while not let_go.is_set():
            try:
                await let_go.wait()
            except asyncio.CancelledError:
                continue

    registry.register("stubborn", stubborn)
    started = time.monotonic()
    hung, _ = await _watched(registry, tmp_path, stop_after=0.1)
    assert hung is None and time.monotonic() - started < 2
    let_go.set()


def test_a_lane_blocking_the_event_loop_still_ends_the_process(tmp_path: Path) -> None:
    """The case no task on the loop could catch, in a process of its own: the
    exit code is what Docker's restart policy sees."""
    script = textwrap.dedent(
        f"""
        import asyncio, time
        from pathlib import Path
        from dw_observability.telemetry import NullTelemetry
        from dw_worker.consumers import ConsumerRegistry
        from dw_worker.main import run_worker
        from dw_worker.settings import WorkerSettings
        from dw_worker.watchdog import LaneWatch

        async def blocks():
            time.sleep(600)

        registry = ConsumerRegistry()
        registry.register("blocks", blocks, silence_seconds=0.2)
        asyncio.run(run_worker(
            WorkerSettings(heartbeat_file=Path({str(tmp_path / "hb")!r})), registry,
            asyncio.Event(), telemetry=NullTelemetry(),
            watch=LaneWatch(check_seconds=0.1, exit_grace_seconds=0.3),
        ))
        """
    )
    ended = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=60,
        env=dict(os.environ),
        check=False,
    )
    assert ended.returncode == EXIT_LANE_HUNG, ended.stderr
    assert "lane blocks has made no progress" in ended.stderr


def test_every_stack_restarts_a_worker_that_exits() -> None:
    """An exit nobody restarts is a worse outage than the hang. The base file
    says so, and no overlay of any stack takes it back."""
    folder = REPO_ROOT / "infra" / "compose"
    policies = {}
    for path in sorted(folder.glob("docker-compose*.yml")):
        text = path.read_text(encoding="utf-8")
        loaded = yaml.load(text, Loader=_Compose) or {}
        worker = (loaded.get("services") or {}).get("worker") or {}
        if "restart" in worker:
            policies[path.name] = worker["restart"]
        assert "restart_policy" not in (worker.get("deploy") or {}), path.name
    assert policies == {"docker-compose.yml": "unless-stopped"}


class _Compose(yaml.SafeLoader):
    """Compose's own tags (`!reset`, `!override`) read as their value."""


def _untagged(loader: yaml.SafeLoader, _: str, node: yaml.Node) -> object:
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else None


_Compose.add_multi_constructor("!", _untagged)
