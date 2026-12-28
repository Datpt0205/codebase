"""A lane whose tick never returns stops the process, and compose starts it again.

The worker's lanes share one process, each its own loop. A tick that hangs (a
stalled share, a socket nobody closes) held its lane for ever: `DwLaneStale`
tells an operator, the container stays healthy because the heartbeat is
another task, and Docker restarts only a container that exits. So this watches
every tick and, when one has shown no sign of progress for its lane's limit,
says which lane and where it stands, lets the other lanes hand back what they
hold, and exits non-zero for `restart: unless-stopped`.

**Silence, not length.** Legitimate ticks are long: ten mails through a slow
model, a whole the ERP table, a hundred layout files. What they have in common
is that they keep getting somewhere, so the clock restarts at every sign:

- anything the lane's work tells telemetry (`ProgressTelemetry`): a model
  call answered, a run started or ended, a tool run;
- `mark_progress()`, called by a consumer between units of work telemetry
  does not see (an outbox event, a processing job, an answer from the ERP).

A job's own lease heartbeat is not a sign: it beats beside a hung job too.

**A thread, not a task.** A lane stuck in blocking code holds the event loop,
and a task on that loop would hang with it.
"""

from __future__ import annotations

import contextlib
import logging
import os
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager
from contextvars import ContextVar
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Final

from dw_observability.telemetry import TelemetryPort

logger = logging.getLogger("dw_worker.watchdog")

# How long a tick may go without a sign of progress. The longest silence a
# healthy lane was built to have is one background model call: 30 minutes for
# its turn on the model server (`MAX_WAIT_SECONDS`) and 10 for the answer (the
# `onprem` profile's longest timeout). Three hours is over four of those in a
# row, every one failing. A lane needing more states its own where it is
# registered (`ConsumerRegistry.register`, ``silence_seconds``).
SILENCE_LIMIT_SECONDS: Final = 3 * 3600.0
CHECK_SECONDS: Final = 30.0
# What the other lanes get to hand back what they hold before the process
# ends whether they did or not.
EXIT_GRACE_SECONDS: Final = 20.0
# EX_SOFTWARE: an exit code nothing else here uses, so `docker inspect` says why.
EXIT_LANE_HUNG: Final = 70
_FRAMES_SHOWN: Final = 5

_progress: ContextVar[Callable[[], None] | None] = ContextVar("dw_lane_progress", default=None)


def mark_progress() -> None:
    """The tick this runs in got somewhere. Nothing outside a watched lane."""
    mark = _progress.get()
    if mark is not None:
        mark()


@dataclass
class _Tick:
    limit: float
    since: float
    where: Callable[[], str]


@dataclass(frozen=True, slots=True)
class HungLane:
    name: str
    silent_seconds: float
    where: str


def _nowhere() -> str:
    return "unknown"


@dataclass
class LaneWatch:
    """The ticks under way, and the thread that ends the process over a hung one."""

    clock: Callable[[], float] = time.monotonic
    check_seconds: float = CHECK_SECONDS
    exit_grace_seconds: float = EXIT_GRACE_SECONDS
    exit_process: Callable[[int], None] = os._exit
    hung: HungLane | None = None
    _ticks: dict[str, _Tick] = field(default_factory=dict)
    _closed: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None

    @contextlib.contextmanager
    def tick(self, lane: str, limit: float, where: Callable[[], str] = _nowhere) -> Iterator[None]:
        """Watch one tick of ``lane``: from here until the block ends."""
        tick = _Tick(limit, self.clock(), where)

        def mark() -> None:
            tick.since = self.clock()

        self._ticks[lane] = tick
        token = _progress.set(mark)
        try:
            yield
        finally:
            _progress.reset(token)
            self._ticks.pop(lane, None)

    def find_hung(self) -> HungLane | None:
        """The lane silent longest past its limit, or None."""
        now = self.clock()
        over = [
            (now - tick.since, name, tick)
            for name, tick in list(self._ticks.items())
            if now - tick.since > tick.limit
        ]
        if not over:
            return None
        silent, name, tick = max(over, key=lambda found: found[0])
        try:
            where = tick.where()
        except Exception:
            # Read while the lane may be running: never what stops the watch.
            where = _nowhere()
        return HungLane(name, silent, where)

    def start(self, on_hung: Callable[[], object]) -> None:
        """Watch until `close`. ``on_hung`` asks the loop to stop, from the
        watching thread; it may be stuck, so the process ends either way."""

        def watch() -> None:
            while not self._closed.wait(self.check_seconds):
                hung = self.find_hung()
                if hung is None:
                    continue
                self.hung = hung
                logger.critical(
                    "lane %s has made no progress for %.0f s, at %s: stopping the worker so it"
                    " is started again",
                    hung.name,
                    hung.silent_seconds,
                    hung.where,
                )
                with contextlib.suppress(RuntimeError):  # the loop is already closed
                    on_hung()
                self._closed.wait(self.exit_grace_seconds)
                logging.shutdown()
                self.exit_process(EXIT_LANE_HUNG)
                return

        self._thread = threading.Thread(target=watch, name="lane_watchdog", daemon=True)
        self._thread.start()

    def close(self) -> None:
        """The lanes have stopped: end the watch, or the wait for them."""
        self._closed.set()


def standing_at(coroutine: Any) -> str:
    """Where a suspended coroutine waits: its innermost frames, the caller
    first, since the last is often the library's own wait. Read from another
    thread, for a log line."""
    frames: list[str] = []
    while coroutine is not None:
        frame = getattr(coroutine, "cr_frame", None) or getattr(coroutine, "gi_frame", None)
        if frame is not None:
            code = frame.f_code
            frames.append(
                f"{code.co_qualname} ({os.path.basename(code.co_filename)}:{frame.f_lineno})"
            )
        coroutine = getattr(coroutine, "cr_await", None) or getattr(coroutine, "gi_yieldfrom", None)
    return " > ".join(frames[-_FRAMES_SHOWN:]) or _nowhere()


@dataclass(frozen=True)
class _Marked(AbstractContextManager[None]):
    """A span that marks progress as it opens and as it closes."""

    inner: AbstractContextManager[None]

    def __enter__(self) -> None:
        mark_progress()
        self.inner.__enter__()

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        mark_progress()
        return self.inner.__exit__(kind, error, traceback)


@dataclass(frozen=True)
class ProgressTelemetry:
    """The process's telemetry, each thing told to it a sign of progress."""

    inner: TelemetryPort

    def span(self, name: str, attributes: Mapping[str, object]) -> AbstractContextManager[None]:
        return _Marked(self.inner.span(name, attributes))

    def add_metric(self, name: str, value: int | float, attributes: Mapping[str, object]) -> None:
        mark_progress()
        self.inner.add_metric(name, value, attributes)

    def set_gauge(self, name: str, value: int | float, attributes: Mapping[str, object]) -> None:
        mark_progress()
        self.inner.set_gauge(name, value, attributes)
