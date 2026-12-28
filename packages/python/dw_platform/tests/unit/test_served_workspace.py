"""Which company a process serves: the order startup resolves it in,
the watch that stops a process built for another one, and the ERP tenant
that follows it, fail closed."""

from __future__ import annotations

import logging
import uuid

import pytest

from dw_platform.application.served_workspace import (
    NO_COMPANY_SERVED,
    ServedWorkspace,
    resolve_served_workspace,
    watch_served_workspace,
)

pytestmark = pytest.mark.unit

NAMED = ServedWorkspace(uuid.uuid4(), uuid.uuid4())
BOUND = ServedWorkspace(uuid.uuid4(), uuid.uuid4())


class Store:
    """The row, and every look at it, in memory."""

    def __init__(self, *rows: ServedWorkspace | Exception | None) -> None:
        self.rows = list(rows)
        self.reads = 0

    async def current(self) -> ServedWorkspace | None:
        self.reads += 1
        row = self.rows[0] if len(self.rows) == 1 else self.rows.pop(0)
        if isinstance(row, Exception):
            raise row
        return row


class Seeder:
    """Records like the SQL one: the first pair wins, a later one is ignored,
    and a pair naming no workspace of its tenant is refused (None)."""

    def __init__(self, store: Store, *, refuse: bool = False, raced: ServedWorkspace | None = None):
        self.store = store
        self.refuse = refuse
        self.raced = raced
        self.seeded: list[ServedWorkspace] = []

    async def seed(self, served: ServedWorkspace) -> ServedWorkspace | None:
        if self.refuse:
            return None
        self.seeded.append(served)
        self.store.rows = [self.raced or served]
        return self.raced or served


# --------------------------------------------------------------- resolve --


@pytest.mark.parametrize("deployed_row", [None, BOUND])
async def test_off_a_deployed_profile_the_named_pair_and_never_the_database(
    deployed_row: ServedWorkspace | None,
) -> None:
    store = Store(deployed_row)
    assert await resolve_served_workspace(named=NAMED, deployed=False, store=store) == NAMED
    assert await resolve_served_workspace(named=NAMED, deployed=False, store=None) == NAMED
    assert store.reads == 0


async def test_deployed_the_database_decides() -> None:
    assert await resolve_served_workspace(named=None, deployed=True, store=Store(BOUND)) == BOUND


async def test_deployed_a_named_pair_nobody_recorded_is_recorded_once() -> None:
    store = Store(None)
    seeder = Seeder(store)
    first = await resolve_served_workspace(named=NAMED, deployed=True, store=store, seeder=seeder)
    again = await resolve_served_workspace(named=NAMED, deployed=True, store=store, seeder=seeder)
    assert first == again == NAMED
    assert seeder.seeded == [NAMED]


async def test_a_process_that_cannot_record_serves_the_named_pair_until_the_row_exists() -> None:
    assert await resolve_served_workspace(named=NAMED, deployed=True, store=Store(None)) == NAMED


async def test_a_seed_that_loses_the_race_serves_what_was_bound() -> None:
    store = Store(None)
    served = await resolve_served_workspace(
        named=NAMED, deployed=True, store=store, seeder=Seeder(store, raced=BOUND)
    )
    assert served == BOUND


async def test_a_named_pair_of_no_workspace_of_its_company_serves_nothing() -> None:
    store = Store(None)
    served = await resolve_served_workspace(
        named=NAMED, deployed=True, store=store, seeder=Seeder(store, refuse=True)
    )
    assert served is None


async def test_the_database_wins_over_a_different_named_pair_and_says_so(
    caplog: pytest.LogCaptureFixture,
) -> None:
    store = Store(BOUND)
    seeder = Seeder(store)
    with caplog.at_level(logging.WARNING):
        served = await resolve_served_workspace(
            named=NAMED, deployed=True, store=store, seeder=seeder
        )
    assert served == BOUND
    assert seeder.seeded == []
    assert str(NAMED.tenant_id) in caplog.text and str(BOUND.tenant_id) in caplog.text


async def test_nothing_named_nor_bound_serves_nothing_and_points_at_the_portal(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        served = await resolve_served_workspace(named=None, deployed=True, store=Store(None))
    assert served is None
    assert NO_COMPANY_SERVED in caplog.text
    assert "/platform" in NO_COMPANY_SERVED and ".env" not in caplog.text


async def test_a_deployed_process_without_a_database_is_refused() -> None:
    with pytest.raises(RuntimeError):
        await resolve_served_workspace(named=NAMED, deployed=True, store=None)


# ----------------------------------------------------------------- watch --


async def _no_wait(_: float) -> None:
    return None


async def test_the_watch_stops_the_process_on_a_new_binding_only() -> None:
    changes: list[str] = []
    store = Store(BOUND, None, OSError("blip"), BOUND, NAMED)
    await watch_served_workspace(
        store, built=BOUND, on_change=lambda: changes.append("stop"), sleep=_no_wait
    )
    # The same pair, no row and a failed read are no change; the new pair is.
    assert changes == ["stop"]
    assert store.reads == 5


async def test_a_process_built_for_no_company_restarts_when_one_is_bound() -> None:
    changes: list[str] = []
    await watch_served_workspace(
        Store(None, BOUND), built=None, on_change=lambda: changes.append("stop"), sleep=_no_wait
    )
    assert changes == ["stop"]


async def test_the_watch_waits_its_interval_between_looks() -> None:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    await watch_served_workspace(
        Store(NAMED), built=BOUND, on_change=lambda: None, interval=30.0, sleep=sleep
    )
    assert waits == [30.0]


# ----------------------------------------------------------------- the ERP --
