"""Shadow mode for any context's model step.

A step reads in shadow while it is not on and passing: the model reads, the
context keeps what it read, applies and shows nothing, and the decision a
person later takes on the context's own case labels it. This module owns
what every context's shadow is the same in:

- **Whether a step reads in shadow** (`ShadowReadings.shadows`): the
  tenant's switch is on (`ShadowSwitch`, the context's own tenant rule), the
  step has a shadow consumer in that context (`ShadowReadings.steps`), it is
  not on and passing (the caller asks its gate first: on and passing, the
  step runs as itself and never reaches here), a model is configured for it
  (`ShadowGatePort`), and the tenant's hour still has calls left
  (`ShadowBudget`): a reading in shadow never takes the model from work
  that is on.
- **Kept** (`ShadowReadings.keep`) in a transaction of its own.
- **Dropped** past `SHADOW_KEPT_FOR` by the context's retention lane
  (`ShadowRetention`), per workspace in its own scope, audited as the lane
  with the count in the drop's transaction.

What stays with each context: the readings' table (a reading is taken in the
transaction of a person's decision on that context's case, so it lives in
the context's unit of work), which steps have consumers, how a decision
labels a reading, and the rule its switch and cap are read from.

The log carries ids and counts, never a value.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import TracebackType
from typing import Final, Protocol, Self

from dw_kernel.ids import TenantId, WorkspaceId
from dw_kernel.ports import IdGenerator, UtcClock
from dw_platform.domain.audit import AuditEvent, lane_audit_event

__all__ = [
    "SHADOW_KEPT_FOR",
    "KeptReading",
    "ShadowAuditPort",
    "ShadowBudget",
    "ShadowGatePort",
    "ShadowReadingRepositoryPort",
    "ShadowReadings",
    "ShadowRetention",
    "ShadowScope",
    "ShadowSwitch",
    "ShadowWork",
    "retention_lane",
]

_LOG = logging.getLogger("dw_agent_runtime.shadow")

# How long a reading waits on a person's decision: a PO line is settled in
# days; one still open after this labels a decision too late to say much.
SHADOW_KEPT_FOR: Final = timedelta(days=60)


def retention_lane(context: str) -> str:
    """The worker lane that drops ``context``'s readings past the term: one
    lane per context, so each audits as itself."""
    return f"{context}_shadow_retention"


class ShadowScope(Protocol):
    """Whose readings a call is bound to: the verified tenant and workspace."""

    @property
    def tenant_id(self) -> TenantId: ...

    @property
    def workspace_id(self) -> WorkspaceId: ...


class ShadowSwitch(Protocol):
    """The tenant's shadow rule, as the context's rule version states it."""

    # Whether steps with a consumer read in shadow at all.
    @property
    def shadow(self) -> bool: ...

    # The most model calls shadow readings may make in an hour, for the
    # whole tenant. 0: none.
    @property
    def shadow_calls_per_hour(self) -> int: ...


class KeptReading(Protocol):
    """What this module reads of a context's reading: the step, for the log."""

    @property
    def step(self) -> str: ...


class ShadowGatePort[S, St](Protocol):
    """Whether a model is configured for a step now, measured or not.
    Unreadable is not configured: fail closed."""

    async def configured(self, scope: S, step: St) -> bool: ...


class ShadowReadingRepositoryPort[R](Protocol):
    """A workspace's shadow readings, in a unit of work, under its RLS: what
    this module writes. A context's own port adds how its decisions take
    them."""

    async def keep(self, readings: Sequence[R]) -> int:
        """Keeps each reading whose item holds none yet for its step (the
        first reading of an item stands); the number kept."""
        ...

    async def prune(self, before: datetime) -> int:
        """Drops the readings read before ``before``; the number."""
        ...


class ShadowAuditPort(Protocol):
    """Where the retention pass writes its audit event, in its transaction."""

    async def append(self, event: AuditEvent) -> None: ...


class ShadowWork[R](Protocol):
    """The context's unit of work, as far as this module uses it."""

    @property
    def shadow_readings(self) -> ShadowReadingRepositoryPort[R]: ...

    @property
    def audit(self) -> ShadowAuditPort: ...

    async def commit(self) -> None: ...

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...


@dataclass
class ShadowBudget:
    """The calls shadow readings made per tenant in the current hour, in this
    process (the worker reads mail in one). One entry per tenant, replaced
    when its hour turns: bounded by the tenants the process serves."""

    used: dict[TenantId, tuple[datetime, int]] = field(default_factory=dict)

    def take(self, tenant_id: TenantId, limit: int, now: datetime) -> bool:
        """One call taken from the tenant's hour, or False with none left."""
        hour = now.replace(minute=0, second=0, microsecond=0)
        start, count = self.used.get(tenant_id, (hour, 0))
        if start != hour:
            count = 0
        if count >= limit:
            return False
        self.used[tenant_id] = (hour, count + 1)
        return True


@dataclass(frozen=True)
class ShadowReadings[S: ShadowScope, St: str, R: KeptReading]:
    """A context's side: whether its step reads in shadow now, and where it
    keeps what it read."""

    gate: ShadowGatePort[S, St]
    # The context's steps with a shadow consumer: where they read and where
    # a person decides. A step with none never reads in shadow.
    steps: frozenset[St]
    uow: Callable[[S], ShadowWork[R]]
    # When a reading is read: what its term and the hour's budget count from.
    clock: UtcClock
    budget: ShadowBudget = field(default_factory=ShadowBudget)

    async def shadows(self, scope: S, switch: ShadowSwitch, step: St) -> bool:
        """Whether ``step`` reads in shadow for the tenant now, a call taken
        from its hour when it does; asked only where the step is not on and
        passing (module docstring)."""
        if not switch.shadow or step not in self.steps:
            return False
        if not await self.gate.configured(scope, step):
            return False
        if self.budget.take(scope.tenant_id, switch.shadow_calls_per_hour, self.clock.now()):
            return True
        _LOG.info(
            "shadow reading of %s skipped for tenant %s: %s calls this hour",
            step,
            scope.tenant_id.value,
            switch.shadow_calls_per_hour,
        )
        return False

    async def keep(self, scope: S, readings: Sequence[R]) -> None:
        if not readings:
            return
        async with self.uow(scope) as work:
            kept = await work.shadow_readings.keep(readings)
            await work.commit()
        _LOG.info(
            "kept %s of %s shadow readings of %s for tenant %s",
            kept,
            len(readings),
            sorted({str(r.step) for r in readings}),
            scope.tenant_id.value,
        )


@dataclass(frozen=True)
class ShadowRetention[S: ShadowScope, R]:
    """A context's retention lane's work for one scope: its readings past
    `SHADOW_KEPT_FOR` dropped and audited as the lane."""

    # The context's name: its lane is `retention_lane(context)` and its
    # audit action `<context>.shadow_readings.pruned`.
    context: str
    uow: Callable[[S], ShadowWork[R]]
    clock: UtcClock
    ids: IdGenerator

    @property
    def lane(self) -> str:
        return retention_lane(self.context)

    async def tick(self, scope: S) -> int:
        """Drops ``scope``'s readings past the term; how many."""
        now = self.clock.now()
        async with self.uow(scope) as work:
            dropped = await work.shadow_readings.prune(now - SHADOW_KEPT_FOR)
            if dropped:
                await work.audit.append(
                    lane_audit_event(
                        lane=self.lane,
                        event_id=self.ids.new_uuid(),
                        tenant_id=scope.tenant_id,
                        workspace_id=scope.workspace_id,
                        action=f"{self.context}.shadow_readings.pruned",
                        resource_type=f"{self.context}_shadow_reading",
                        resource_id=str(scope.workspace_id.value),
                        occurred_at=now,
                        details={"readings": dropped, "kept_days": SHADOW_KEPT_FOR.days},
                    )
                )
            await work.commit()
        return dropped
