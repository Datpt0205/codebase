"""Shadow mode's engine, as any context uses it: whether a
step reads in shadow, the hourly budget per tenant, keeping in a transaction
of its own, and the retention pass audited as the context's lane.

A step on and passing never reaches `ShadowReadings.shadows`: the caller asks
its own gate first and runs the step as itself (Sales:
`test_a_step_on_and_passing_runs_as_itself_and_keeps_nothing_in_shadow`).
A context's own use of this engine is `dw_sales`'s `test_shadow_readings.py`.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Self

import pytest

from dw_agent_runtime.shadow import (
    SHADOW_KEPT_FOR,
    ShadowBudget,
    ShadowReadings,
    ShadowRetention,
    retention_lane,
)
from dw_kernel.ids import TenantId, WorkspaceId
from dw_kernel.ports import FixedClock, Uuid4Generator
from dw_platform.domain.audit import AuditEvent, system_actor

pytestmark = pytest.mark.unit

AT = datetime(2026, 11, 28, 9, 30, tzinfo=UTC)
A = TenantId(uuid.UUID(int=1))
B = TenantId(uuid.UUID(int=2))
STEP, OTHER = "mail_reading", "offer_reading"


@dataclass(frozen=True)
class Scope:
    tenant_id: TenantId
    workspace_id: WorkspaceId


SCOPE_A = Scope(A, WorkspaceId(uuid.UUID(int=11)))
SCOPE_A2 = Scope(A, WorkspaceId(uuid.UUID(int=12)))
SCOPE_B = Scope(B, WorkspaceId(uuid.UUID(int=21)))


@dataclass(frozen=True)
class Switch:
    shadow: bool = True
    shadow_calls_per_hour: int = 120


@dataclass(frozen=True)
class Reading:
    step: str
    read_at: datetime


@dataclass
class Gate:
    model: bool = True
    asked: list[tuple[Scope, str]] = field(default_factory=list)

    async def configured(self, scope: Scope, step: str) -> bool:
        self.asked.append((scope, step))
        return self.model


@dataclass
class Readings:
    held: list[Reading]

    async def keep(self, readings: Sequence[Reading]) -> int:
        self.held.extend(readings)
        return len(readings)

    async def prune(self, before: datetime) -> int:
        old = [r for r in self.held if r.read_at < before]
        self.held[:] = [r for r in self.held if r.read_at >= before]
        return len(old)


@dataclass
class Audit:
    events: list[AuditEvent]

    async def append(self, event: AuditEvent) -> None:
        self.events.append(event)


@dataclass
class Store:
    """One list of readings and events per workspace, written on commit
    only, as a rolled-back transaction would leave nothing."""

    readings: dict[Scope, list[Reading]] = field(default_factory=dict)
    audits: dict[Scope, list[AuditEvent]] = field(default_factory=dict)

    def __call__(self, scope: Scope) -> Work:
        return Work(self, scope)


class Work:
    def __init__(self, store: Store, scope: Scope) -> None:
        self._store, self._scope = store, scope
        self.shadow_readings = Readings(list(store.readings.get(scope, [])))
        self.audit = Audit([])

    async def commit(self) -> None:
        self._store.readings[self._scope] = self.shadow_readings.held
        self._store.audits.setdefault(self._scope, []).extend(self.audit.events)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None


def _readings(
    gate: Gate | None = None, store: Store | None = None
) -> ShadowReadings[Scope, str, Reading]:
    return ShadowReadings(
        gate=gate or Gate(), steps=frozenset({STEP}), uow=store or Store(), clock=FixedClock(AT)
    )


# ---------------------------------------------------------- the decision --


async def test_a_step_with_a_consumer_reads_in_shadow_where_the_tenant_has_it_on() -> None:
    gate = Gate()
    assert await _readings(gate).shadows(SCOPE_A, Switch(), STEP)
    assert gate.asked == [(SCOPE_A, STEP)]


async def test_the_switch_off_reads_nothing_and_asks_nothing() -> None:
    gate = Gate()
    assert not await _readings(gate).shadows(SCOPE_A, Switch(shadow=False), STEP)
    assert gate.asked == []


async def test_a_step_with_no_consumer_never_reads_in_shadow() -> None:
    assert not await _readings().shadows(SCOPE_A, Switch(), OTHER)


async def test_no_model_configured_no_shadow_and_no_call_taken() -> None:
    """Fail closed; and the hour is not spent on a reading that never ran."""
    readings = _readings(Gate(model=False))
    assert not await readings.shadows(SCOPE_A, Switch(shadow_calls_per_hour=1), STEP)
    assert readings.budget.used == {}


async def test_one_tenants_spent_hour_never_stops_another() -> None:
    readings = _readings()
    one = Switch(shadow_calls_per_hour=1)
    assert await readings.shadows(SCOPE_A, one, STEP)
    assert not await readings.shadows(SCOPE_A, one, STEP)
    # The same tenant's other workspace shares its hour: the cap is the
    # tenant's, so a second workspace is not a second budget.
    assert not await readings.shadows(SCOPE_A2, one, STEP)
    assert await readings.shadows(SCOPE_B, one, STEP)


def test_the_hour_is_counted_per_tenant_and_starts_again() -> None:
    budget = ShadowBudget()
    assert budget.take(A, 2, AT) and budget.take(A, 2, AT + timedelta(minutes=29))
    assert not budget.take(A, 2, AT + timedelta(minutes=29))
    # Another tenant has its own hour; the next hour starts again.
    assert budget.take(B, 2, AT)
    assert budget.take(A, 2, AT + timedelta(hours=1))
    assert not budget.take(A, 0, AT + timedelta(hours=2))


# -------------------------------------------------------------- keeping --


async def test_readings_are_kept_in_their_own_scope_and_committed() -> None:
    store = Store()
    readings = _readings(store=store)
    await readings.keep(SCOPE_A, [Reading(STEP, AT)])
    await readings.keep(SCOPE_B, [])
    assert store.readings == {SCOPE_A: [Reading(STEP, AT)]}


# ------------------------------------------------------------- the term --


async def test_past_the_term_is_dropped_per_workspace_and_audited_as_the_lane() -> None:
    old, new = Reading(STEP, AT - SHADOW_KEPT_FOR - timedelta(hours=1)), Reading(STEP, AT)
    store = Store(readings={SCOPE_A: [old, new], SCOPE_B: [old, new]})
    lane: ShadowRetention[Scope, Reading] = ShadowRetention(
        context="purchasing", uow=store, clock=FixedClock(AT), ids=Uuid4Generator()
    )

    assert lane.lane == retention_lane("purchasing") == "purchasing_shadow_retention"
    assert await lane.tick(SCOPE_A) == 1
    assert store.readings[SCOPE_A] == [new]
    assert store.readings[SCOPE_B] == [old, new]
    (event,) = store.audits[SCOPE_A]
    assert (event.action, event.resource_type, event.resource_id) == (
        "purchasing.shadow_readings.pruned",
        "purchasing_shadow_reading",
        str(SCOPE_A.workspace_id.value),
    )
    assert (event.tenant_id, event.workspace_id) == (A, SCOPE_A.workspace_id)
    assert event.actor_id == system_actor("purchasing_shadow_retention")
    assert event.details == {
        "readings": 1,
        "kept_days": SHADOW_KEPT_FOR.days,
        "actor": "system:purchasing_shadow_retention",
    }


async def test_nothing_past_the_term_writes_no_audit() -> None:
    store = Store(readings={SCOPE_A: [Reading(STEP, AT)]})
    lane: ShadowRetention[Scope, Reading] = ShadowRetention(
        context="sales", uow=store, clock=FixedClock(AT), ids=Uuid4Generator()
    )
    assert await lane.tick(SCOPE_A) == 0
    assert store.audits.get(SCOPE_A, []) == []
