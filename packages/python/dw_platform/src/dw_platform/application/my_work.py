"""One "Việc của tôi" across every DW.

A person who works in the workers, or who decides platform approvals, had a
page per context to look at. The platform composes one list and each source
answers for its own items: a context registers a `WorkItemsPort` at the
composition root, and the platform's own source is the pending approvals the
caller may decide (`PendingApprovalsWork`).

- **Each source decides what is the caller's.** The platform merges, orders
  and names what failed; it never re-derives a context's rule. A context the
  caller holds no scope in answers nothing (each source checks its own read
  scope before reading), so its items never appear.
- **Nothing is decided here.** An item links into its own page, which carries
  the decision's buttons: one door per decision.
- **A failing source is named, not hidden.** One that raises or takes longer
  than `SOURCE_DEADLINE` is listed in `MyWorkList.unanswered` and the rest
  still show.
- **No amount.** An item carries codes, an identifier, dates and a link; a
  source never puts a price or a total in it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Final, Protocol

from dw_kernel.pagination import MAX_PAGE_SIZE, PageQuery, page_request
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_deciders import offered_to
from dw_platform.application.authorization import ApprovalAudience, ScopeAuthorizationService
from dw_platform.application.ports import PlatformUnitOfWorkFactory

_LOG = logging.getLogger(__name__)

# How long the list waits on one source before naming it as not answering:
# the portal home is read on every visit, and one slow context must not hold
# the others' items back.
SOURCE_DEADLINE: Final = 8.0

# The platform's own source: pending approvals.
APPROVALS: Final = "approvals"
# An approval read back without its time sorts first among its equals.
_LONG_AGO: Final = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class WorkItem:
    """One thing waiting on the caller, as its source says it.

    ``kind`` and ``action`` are the source's codes, worded by its own label
    table on the page; ``subject`` names the record (a PO number, a request
    number), never an amount. ``late`` is the source's own SLA, ``due`` the
    date the item is due by where it has one, ``since`` when it came in.
    ``link`` is a path in the web app to the item in its own page."""

    kind: str
    id: str
    action: str
    subject: str | None
    due: date | None
    late: bool
    since: datetime
    link: str


@dataclass(frozen=True, slots=True)
class WorkItems:
    """What one source answers: its items, and whether it has more than it
    gave (its own page lists them all)."""

    items: tuple[WorkItem, ...]
    more: bool = False


NOTHING: Final = WorkItems(items=())


class WorkItemsPort(Protocol):
    """What one source of work answers for the caller."""

    async def items(self, context: AccessContext) -> WorkItems:
        """The caller's items in this source; `NOTHING` when the caller holds
        no scope in it."""
        ...


@dataclass(frozen=True, slots=True)
class SourcedItem:
    source: str
    item: WorkItem


@dataclass(frozen=True, slots=True)
class MyWorkList:
    items: tuple[SourcedItem, ...]
    # Sources that failed or timed out, by key, in registration order.
    unanswered: tuple[str, ...]
    # Sources that hold more than they gave.
    more: tuple[str, ...]


def _order(entry: SourcedItem) -> tuple[bool, bool, date, datetime]:
    item = entry.item
    return (not item.late, item.due is None, item.due or date.max, item.since)


class MyWork:
    """The merged list: late first, then by due date (an item with none
    after), then the oldest first."""

    def __init__(
        self, sources: Mapping[str, WorkItemsPort], *, deadline: float = SOURCE_DEADLINE
    ) -> None:
        self._sources = dict(sources)
        self._deadline = deadline

    async def items(self, context: AccessContext) -> MyWorkList:
        keys = list(self._sources)
        answers = await asyncio.gather(*(self._ask(key, context) for key in keys))
        merged: list[SourcedItem] = []
        unanswered: list[str] = []
        more: list[str] = []
        for key, answer in zip(keys, answers, strict=True):
            if answer is None:
                unanswered.append(key)
                continue
            merged.extend(SourcedItem(key, item) for item in answer.items)
            if answer.more:
                more.append(key)
        return MyWorkList(
            items=tuple(sorted(merged, key=_order)),
            unanswered=tuple(unanswered),
            more=tuple(more),
        )

    async def _ask(self, key: str, context: AccessContext) -> WorkItems | None:
        try:
            return await asyncio.wait_for(self._sources[key].items(context), self._deadline)
        except Exception:  # one source failing never hides the others
            _LOG.warning("my_work: source %s did not answer", key, exc_info=True)
            return None


class PendingApprovalsWork:
    """The pending approvals the caller may decide: holds `approvals.decide`
    and the stamp (`ApprovalAudience.may_decide`, what the decision checks),
    and is neither its requester nor a maker the raiser named
    (`approval_deciders.offered_to`, which a chat's decision block reads too).

    A type a context already lists as its own work (the worker's quotation approval
    and order cross-check are rows of its work list) is left to it, so the
    same decision is not listed twice; the composition root adds those types
    to ``listed_elsewhere``. Each links to the approval's own page, which
    decides it or points to the context's page that does."""

    def __init__(
        self,
        uow_factory: PlatformUnitOfWorkFactory,
        authorization: ScopeAuthorizationService,
        *,
        page_size: int = MAX_PAGE_SIZE,
    ) -> None:
        self._uow = uow_factory
        self._authorization = authorization
        self._page_size = page_size
        self.listed_elsewhere: set[str] = set()

    async def items(self, context: AccessContext) -> WorkItems:
        audience = ApprovalAudience.of(context, self._authorization)
        if not audience.holds_decide or not self._authorization.is_allowed(
            context, "approvals.read"
        ):
            return NOTHING
        request = page_request(
            limit=self._page_size,
            cursor=None,
            query=PageQuery(
                key="approvals.pending",
                filters={"tenant": context.tenant_id, "workspace": context.workspace_id},
            ),
        )
        async with self._uow(context) as uow:
            page = await uow.approvals.list_pending(
                request, workspace_id=context.workspace_id, audience=audience
            )
        found = tuple(
            WorkItem(
                kind=r.approval_type,
                id=str(r.id),
                action="decide",
                subject=None,
                due=None,
                late=False,
                since=r.created_at or _LONG_AGO,
                link=f"/approvals/{r.id}",
            )
            for r in page.items
            if r.approval_type not in self.listed_elsewhere and offered_to(audience, r)
        )
        return WorkItems(items=found, more=page.next_cursor is not None)
