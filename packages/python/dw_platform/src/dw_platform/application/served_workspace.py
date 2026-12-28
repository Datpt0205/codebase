"""Which company this deployment serves: one (tenant, workspace), in the database.

The API and the worker are built once per process for one (tenant, workspace). Where
deployed, that pair is the one row of `platform.served_workspace`:
the first company created on /platform is bound to it by itself, and a
Platform Operator switches it there. Nobody edits `.env` for it.

Each process resolves the pair once at startup (`resolve_served_workspace`),
then watches the row (`watch_served_workspace`) and, when an operator binds
another company, stops so compose's restart policy starts it again on the new
binding: a process never serves two companies, and never one it was not built
for.

Outside a deployed profile nothing here reads the database: local, test and
CI keep the pair the settings name (or the first-login tenant), unchanged.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

_LOG = logging.getLogger(__name__)

# The 503 every context's route answers, and the startup log line, while no
# company is bound. It names what to do, on the portal, never `.env`.
NO_COMPANY_SERVED = "chưa có công ty nào để DW phục vụ: tạo công ty trên trang /platform"
# The provisioning audit action of every binding, by a person or at startup.
SERVED_WORKSPACE_SET = "platform.served_workspace.set"
# The non-person actor of a binding recorded at startup from the pair `.env`
# still names (the customer site's migration path), as a lane audits as itself.
SEED_ACTOR = "served_workspace_seed"
# How often a running process looks at the row.
WATCH_INTERVAL_SECONDS = 30.0


@dataclass(frozen=True, slots=True)
class ServedWorkspace:
    tenant_id: UUID
    workspace_id: UUID

    def pair(self) -> tuple[UUID, UUID]:
        return self.tenant_id, self.workspace_id


class ServedWorkspaceReadPort(Protocol):
    async def current(self) -> ServedWorkspace | None:
        """The bound pair, or None while no company is bound."""
        ...


class ServedWorkspaceSeedPort(Protocol):
    async def seed(self, served: ServedWorkspace) -> ServedWorkspace | None:
        """Record ``served`` where no pair is bound yet, audited, and return
        the pair bound afterwards (another one where something bound first).
        None where ``served`` names no workspace of that tenant."""
        ...


async def resolve_served_workspace(
    *,
    named: ServedWorkspace | None,
    deployed: bool,
    store: ServedWorkspaceReadPort | None,
    seeder: ServedWorkspaceSeedPort | None = None,
) -> ServedWorkspace | None:
    """The pair this process serves, decided once at startup.

    ``named`` is what the settings name: `DW_TENANT_ID` / `DW_WORKSPACE_ID`,
    or, off a deployed profile, the first-login tenant. Not deployed, it is
    the answer and the database is not asked. Deployed, the database row is:
    named and not yet recorded, it is recorded once (by a process that holds
    a ``seeder``; one that does not serves the named pair until the row
    appears, which its watcher reads as no change); named and different from
    the row, the row wins. ``store`` is None only for a process with no
    database, which a deployed profile refuses at startup.
    """
    if not deployed:
        return named
    if store is None:
        raise RuntimeError("a deployed process resolves the served company from its database")
    bound = await store.current()
    if bound is None and named is None:
        _LOG.warning("the workers are not served: %s", NO_COMPANY_SERVED)
        return None
    if bound is None:
        assert named is not None
        if seeder is None:
            _LOG.info(
                "served company %s / workspace %s from DW_TENANT_ID / DW_WORKSPACE_ID, "
                "until the API records it",
                named.tenant_id,
                named.workspace_id,
            )
            return named
        recorded = await seeder.seed(named)
        if recorded is None:
            _LOG.error(
                "DW_TENANT_ID %s / DW_WORKSPACE_ID %s name no workspace of that company; "
                "nothing is served: %s",
                named.tenant_id,
                named.workspace_id,
                NO_COMPANY_SERVED,
            )
            return None
        if recorded == named:
            _LOG.warning(
                "recorded DW_TENANT_ID %s / DW_WORKSPACE_ID %s as the served company; "
                "both lines may now leave .env (switch it on /platform)",
                named.tenant_id,
                named.workspace_id,
            )
        else:
            _conflict(named, recorded)
        return recorded
    if named is not None and named != bound:
        _conflict(named, bound)
    return bound


def _conflict(named: ServedWorkspace, bound: ServedWorkspace) -> None:
    _LOG.warning(
        "DW_TENANT_ID %s / DW_WORKSPACE_ID %s differ from the company bound on /platform "
        "(%s / %s): the bound one is served; remove both lines from .env",
        named.tenant_id,
        named.workspace_id,
        bound.tenant_id,
        bound.workspace_id,
    )


async def watch_served_workspace(
    store: ServedWorkspaceReadPort,
    *,
    built: ServedWorkspace | None,
    on_change: Callable[[], None],
    interval: float = WATCH_INTERVAL_SECONDS,
    sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
) -> None:
    """Return after calling ``on_change`` once the bound pair is one this
    process was not built for. No row is no change: the row is never deleted
    by the application, and a process serving the named pair before the API
    recorded it must not restart over the gap."""
    while True:
        await sleep(interval)
        try:
            bound = await store.current()
        except Exception:
            # A database blip must not stop a process that serves correctly;
            # the next look tries again.
            _LOG.exception("could not read the served company; looking again later")
            continue
        if bound is None or bound == built:
            continue
        _LOG.warning(
            "the served company is now %s / %s (this process was built for %s): "
            "stopping so it starts again on the new one",
            bound.tenant_id,
            bound.workspace_id,
            "none" if built is None else f"{built.tenant_id} / {built.workspace_id}",
        )
        on_change()
        return
