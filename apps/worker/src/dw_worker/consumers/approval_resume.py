"""The `approval_resume` lane: a decision whose run nobody resumed.

`ApproveAndResumeService.decide` commits the decision, then resumes the run in
the same process. A process that died between the two (a deploy, an OOM kill)
left the run waiting on an approval already decided, which nobody can decide
again. This lane finds those a minute after the decision and resumes them the
way `decide` does (`resume_decided`): with the requester's authority, the
decider's own answer, and an audit row in this lane's name.

Safe beside the API resuming the same run: the run is taken by one UPDATE
that names the state it leaves, so whoever comes second runs nothing. A
resume that could not finish waits longer before each next try and is given
up after a few (`dw_agent_runtime.model.run_policy`); a run whose graph no
process here hosts any more is put off, and said in the log.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Final, Protocol

from dw_agent_runtime.approval_flow import DecidedRun
from dw_worker.consumers.scope_failures import raise_if_failed
from dw_worker.watchdog import mark_progress

logger = logging.getLogger("dw_worker.approval_resume")

# The lane's worker registry name, and so its audit actor
# (ADR 0011-a-background-lane-audits-as-itself).
APPROVAL_RESUME_LANE: Final = "approval_resume"
# A decided run is waited on by a person; an empty tick is one indexed read.
INTERVAL_SECONDS: Final = 60.0
# Runs per tick; the next tick takes the rest.
BATCH: Final = 20
# Before a run this process could not take up is asked about again.
PUT_OFF_SECONDS: Final = 15 * 60.0


class DecidedRunsPort(Protocol):
    async def due(self, limit: int) -> Sequence[DecidedRun]: ...

    async def postpone(self, run: DecidedRun, seconds: float) -> None: ...


class HostsPort(Protocol):
    def hosts(self, *, worker_id: str, worker_version: str, graph_version: str) -> bool: ...


class ResumePort(Protocol):
    async def resume_decided(self, run: DecidedRun, *, lane: str) -> bool: ...


def build_approval_resume_consumer(
    runs: DecidedRunsPort, flow: ResumePort, hosted: HostsPort
) -> Callable[[], Awaitable[None]]:
    async def take_up(run: DecidedRun) -> None:
        if not hosted.hosts(
            worker_id=run.worker_id,
            worker_version=run.worker_version,
            graph_version=run.graph_version,
        ):
            logger.error(
                "approval_resume: no process here runs %s@%s, graph %s; run %s stays decided"
                " and not applied",
                run.worker_id,
                run.worker_version,
                run.graph_version,
                run.run_id,
            )
            await runs.postpone(run, PUT_OFF_SECONDS)
            return
        if await flow.resume_decided(run, lane=APPROVAL_RESUME_LANE):
            logger.warning("approval_resume: resumed decided run %s", run.run_id)

    async def consume() -> None:
        failed = 0
        for run in await runs.due(BATCH):
            try:
                await take_up(run)
            except Exception:
                # Broad on purpose: the next run still gets its turn.
                logger.exception("approval_resume: run %s was not resumed", run.run_id)
                failed += 1
                # Whatever refused it before the run was claimed would refuse
                # it again next minute; a claimed run carries its own backoff.
                await runs.postpone(run, PUT_OFF_SECONDS)
            mark_progress()
        raise_if_failed(APPROVAL_RESUME_LANE, failed)

    return consume
