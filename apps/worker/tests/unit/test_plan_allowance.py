"""The plan catalogue and the daily allowance as the worker composes them
(`dw_worker.composition`: `DailyAllowance(allowance=PlanEntitlementService(
DEFAULT_PLANS))`), so a plan's quota is tested where runs are refused.

The plan first setup gives a company has no daily run limit; a plan the catalogue does not know is
still refused, whatever its runs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from dw_agent_runtime.allowance import DailyAllowance
from dw_agent_runtime.contracts import RunContext
from dw_kernel.errors import QuotaExceededError
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.provisioning import FIRST_COMPANY_PLAN

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class _Used:
    runs: int

    async def started_since(self, tenant_id: uuid.UUID, since: datetime) -> int:
        return self.runs

    async def spend_today(self, tenant_id: uuid.UUID, day: date) -> Decimal:
        return Decimal(0)


class _Clock:
    def now(self) -> datetime:
        return datetime(2026, 12, 7, 9, 0, tzinfo=UTC)


@dataclass(frozen=True)
class _Holds:
    plan: str | None

    async def plan_of(self, tenant_id: uuid.UUID) -> str | None:
        return self.plan


def _allowance(runs: int, plans: _Holds | None = None) -> DailyAllowance:
    used = _Used(runs)
    return DailyAllowance(
        allowance=PlanEntitlementService(DEFAULT_PLANS),
        runs=used,
        spend=used,
        clock=_Clock(),
        plans=plans,
    )


def _context(plan_id: str) -> RunContext:
    return RunContext(
        run_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        actor_id=uuid.uuid4(),
        worker_id="sales.dw1",
        worker_version="1.0.0",
        channel="web",
        plan_id=plan_id,
        roles=frozenset(),
        scopes=frozenset(),
        trace_id="trace-1",
    )


async def test_the_first_companys_plan_is_never_refused_for_runs() -> None:
    assert FIRST_COMPANY_PLAN == "unlimited"

    await _allowance(runs=1_000_000).require(_context(FIRST_COMPANY_PLAN))


async def test_a_plan_the_catalogue_does_not_know_is_refused_before_its_first_run() -> None:
    with pytest.raises(QuotaExceededError):
        await _allowance(runs=0).require(_context("ghost"))


async def test_a_plan_with_a_limit_is_still_refused_at_it() -> None:
    limit = DEFAULT_PLANS["professional"].quotas["runs_per_day"]

    await _allowance(runs=limit - 1).require(_context("professional"))
    with pytest.raises(QuotaExceededError):
        await _allowance(runs=limit).require(_context("professional"))


async def test_a_lanes_call_is_counted_against_the_plan_its_tenant_holds() -> None:
    """A lane has no requester, so its context says "background", a plan the
    catalogue does not know: every lane reading was refused (KB51)."""
    limit = DEFAULT_PLANS["enterprise"].quotas["runs_per_day"]
    lane = _context("background")

    await _allowance(limit - 1, _Holds("enterprise")).require(lane)
    with pytest.raises(QuotaExceededError) as refused:
        await _allowance(limit, _Holds("enterprise")).require(lane)
    assert refused.value.details["plan_id"] == "enterprise"


@pytest.mark.parametrize("held", [None, "ghost"])
async def test_a_lane_of_a_tenant_without_a_known_plan_is_refused_and_logged(
    held: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    with pytest.raises(QuotaExceededError):
        # The context names a real plan: it must not stand in for the tenant's.
        await _allowance(0, _Holds(held)).require(_context("unlimited"))

    assert [r.getMessage() for r in caplog.records] == ["daily allowance refused a call"]
