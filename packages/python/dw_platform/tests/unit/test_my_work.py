"""One "Việc của tôi" across every DW: the merge and its
order, a failing or slow source named rather than hidden, and the platform's
own source, the pending approvals the caller may decide."""

from __future__ import annotations

import asyncio
import itertools
import uuid
from datetime import UTC, date, datetime, timedelta
from types import TracebackType
from typing import Any

import pytest

from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_kernel.pagination import Page, PageRequest
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ApprovalAudience, ScopeAuthorizationService
from dw_platform.application.my_work import (
    NOTHING,
    MyWork,
    PendingApprovalsWork,
    WorkItem,
    WorkItems,
)
from dw_platform.domain.approval import ApprovalRequest

pytestmark = pytest.mark.unit

TENANT, WS = uuid.UUID(int=1), uuid.UUID(int=2)
ME, OTHER = uuid.UUID(int=0xA1), uuid.UUID(int=0xB2)
T0 = datetime(2026, 11, 28, 1, 0, tzinfo=UTC)
# Fixed approval ids: a random one is written into an item's id and link,
# and a test looking for an amount there must not find it in the id.
_IDS = itertools.count(0xA000)


def _context(*scopes: str) -> AccessContext:
    return AccessContext(
        tenant_id=TENANT,
        workspace_id=WS,
        principal_id=ME,
        roles=frozenset(),
        scopes=frozenset(scopes),
        plan_id="professional",
    )


def _item(
    id: str, *, late: bool = False, due: date | None = None, since: datetime = T0
) -> WorkItem:
    return WorkItem(
        kind="order",
        id=id,
        action="confirm",
        subject=None,
        due=due,
        late=late,
        since=since,
        link=f"/x?item={id}",
    )


class _Source:
    def __init__(self, answer: WorkItems | Exception, *, wait: float = 0.0) -> None:
        self.answer = answer
        self.wait = wait

    async def items(self, context: AccessContext) -> WorkItems:
        if self.wait:
            await asyncio.sleep(self.wait)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


# ------------------------------------------------------------------ merge --


async def test_merges_late_first_then_due_then_oldest() -> None:
    sales = _Source(
        WorkItems(
            items=(
                _item("s-no-due", since=T0 - timedelta(days=9)),
                _item("s-late", late=True, since=T0),
                _item("s-due-later", due=date(2026, 12, 5)),
            )
        )
    )
    purchasing = _Source(
        WorkItems(
            items=(
                _item("p-due-soon", due=date(2026, 11, 30)),
                _item("p-no-due-new", since=T0 + timedelta(hours=1)),
                _item("p-late-older", late=True, since=T0 - timedelta(days=1)),
            ),
            more=True,
        )
    )

    found = await MyWork({"sales": sales, "purchasing": purchasing}).items(_context())

    assert [(e.source, e.item.id) for e in found.items] == [
        ("purchasing", "p-late-older"),
        ("sales", "s-late"),
        ("purchasing", "p-due-soon"),
        ("sales", "s-due-later"),
        ("sales", "s-no-due"),
        ("purchasing", "p-no-due-new"),
    ]
    assert found.unanswered == ()
    assert found.more == ("purchasing",)


async def test_a_failing_source_is_named_and_the_rest_still_show() -> None:
    found = await MyWork(
        {
            "sales": _Source(RuntimeError("database down")),
            "purchasing": _Source(WorkItems(items=(_item("p1"),))),
        }
    ).items(_context())

    assert [e.item.id for e in found.items] == ["p1"]
    assert found.unanswered == ("sales",)


async def test_a_source_past_its_deadline_is_named_as_not_answering() -> None:
    found = await MyWork(
        {
            "sales": _Source(WorkItems(items=(_item("s1"),)), wait=1.0),
            "approvals": _Source(WorkItems(items=(_item("a1"),))),
        },
        deadline=0.05,
    ).items(_context())

    assert [e.item.id for e in found.items] == ["a1"]
    assert found.unanswered == ("sales",)


async def test_a_source_with_nothing_for_the_caller_adds_nothing() -> None:
    found = await MyWork({"sales": _Source(NOTHING)}).items(_context())

    assert found.items == () and found.unanswered == () and found.more == ()


# -------------------------------------------------------------- approvals --


def _approval(
    approval_type: str,
    *,
    requested_by: uuid.UUID = OTHER,
    makers: list[uuid.UUID] | None = None,
    required_scope: str | None = None,
) -> ApprovalRequest:
    return ApprovalRequest(
        id=uuid.UUID(int=next(_IDS)),
        tenant_id=TenantId(TENANT),
        workspace_id=WorkspaceId(WS),
        approval_type=approval_type,
        requested_by=UserId(requested_by),
        reason="Duyệt báo giá 120.000.000 đ",
        payload={"makers": [str(m) for m in (makers or [requested_by])], "total": 120000000},
        required_scope=required_scope,
        created_at=T0,
    )


class _Approvals:
    def __init__(self, items: list[ApprovalRequest], *, more: bool = False) -> None:
        self.items = items
        self.more = more
        self.asked: list[tuple[uuid.UUID, ApprovalAudience, int]] = []

    async def list_pending(
        self, request: PageRequest, *, workspace_id: uuid.UUID, audience: ApprovalAudience
    ) -> Page[ApprovalRequest]:
        self.asked.append((workspace_id, audience, request.limit))
        # Everything, unnarrowed: the source decides who may decide on its
        # own, whatever the store returned.
        return Page(items=tuple(self.items), next_cursor="next" if self.more else None)


class _Uow:
    def __init__(self, approvals: _Approvals) -> None:
        self.approvals = approvals

    async def __aenter__(self) -> _Uow:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        return None


def _source(approvals: _Approvals) -> PendingApprovalsWork:
    def uow(context: AccessContext) -> Any:
        return _Uow(approvals)

    return PendingApprovalsWork(uow, ScopeAuthorizationService())


async def test_lists_what_the_caller_may_decide_linked_to_its_page() -> None:
    mine = _approval("purchasing.rules")
    approvals = _Approvals([mine], more=True)

    found = await _source(approvals).items(_context("approvals.read", "approvals.decide"))

    assert [(i.kind, i.id, i.action, i.link) for i in found.items] == [
        ("purchasing.rules", str(mine.id), "decide", f"/approvals/{mine.id}")
    ]
    assert found.more is True
    ((workspace, _, _),) = approvals.asked
    assert workspace == WS


async def test_never_the_callers_own_request_nor_one_they_made() -> None:
    raised = _approval("sales.rules", requested_by=ME)
    made = _approval("sales.quote", makers=[OTHER, ME])
    theirs = _approval("sales.layout")

    found = await _source(_Approvals([raised, made, theirs])).items(
        _context("approvals.read", "approvals.decide")
    )

    assert [i.id for i in found.items] == [str(theirs.id)]


async def test_a_stamped_request_needs_its_stamp() -> None:
    stamped = _approval("purchasing.request", required_scope="purchasing.approve.director")

    without = await _source(_Approvals([stamped])).items(
        _context("approvals.read", "approvals.decide")
    )
    holding = await _source(_Approvals([stamped])).items(
        _context("approvals.read", "approvals.decide", "purchasing.approve.director")
    )

    assert without.items == ()
    assert [i.id for i in holding.items] == [str(stamped.id)]


async def test_nothing_without_the_scope_to_decide_and_the_store_is_not_read() -> None:
    approvals = _Approvals([_approval("sales.rules")])

    found = await _source(approvals).items(_context("approvals.read"))

    assert found == NOTHING
    assert approvals.asked == []


async def test_a_type_its_context_lists_itself_is_left_to_it() -> None:
    quote = _approval("sales.quote")
    # A fictional type under the same prefix (a Manager's `sales.quote.manager`
    # stood here until that decision 7 removed it, 2026-12-21).
    nested = _approval("sales.quote.example")
    source = _source(_Approvals([quote, nested]))
    source.listed_elsewhere |= {"sales.quote"}

    found = await source.items(_context("approvals.read", "approvals.decide"))

    # Exact types, not prefixes: a type under the worker's is not on the worker's list.
    assert [i.id for i in found.items] == [str(nested.id)]


async def test_no_amount_reaches_an_item() -> None:
    found = await _source(_Approvals([_approval("sales.rules")])).items(
        _context("approvals.read", "approvals.decide")
    )

    # The amount as the reason and the payload write it, whole: a few of its
    # digits are not an amount, and an id may hold them.
    shown = repr(found.items)
    assert found.items and "120.000.000" not in shown and "120000000" not in shown
