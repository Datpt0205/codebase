"""The platform's half of assignment: who may be given
work of a scope here, the notice to the new assignee, the audit details, and
the refusal of a support context. A context's own suite (`test_case_reassignment.py`)
drives it through a case.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

import pytest

from dw_kernel.errors import PermissionDeniedError
from dw_platform.application.access_context import AccessContext, SupportScope
from dw_platform.application.assignment import (
    Assignment,
    assignment_details,
    refuse_support,
)
from dw_platform.application.directory import WorkspaceMember

pytestmark = pytest.mark.unit

TENANT, WORKSPACE = uuid.UUID(int=1), uuid.UUID(int=2)
HEAD, AN, DIEU, READER = (uuid.UUID(int=n) for n in (0x61, 0xA1, 0xD1, 0x4A))
FORMER = uuid.UUID(int=0xF0)  # holds the scope in the store, no longer a member
LANE = uuid.UUID(int=0x5E)  # a service account holding the scope


def _context(*, support: bool = False) -> AccessContext:
    return AccessContext(
        tenant_id=TENANT,
        workspace_id=WORKSPACE,
        principal_id=HEAD,
        roles=frozenset(),
        scopes=frozenset({"sales.case.assign"}),
        plan_id="professional",
        support=SupportScope(
            grant_id=uuid.uuid4(),
            code="SUP-0001",
            resource_type="workspace",
            resource_id=None,
            scope_set_key="sales_support",
        )
        if support
        else None,
    )


def _member(user_id: uuid.UUID, name: str, *, service: bool = False) -> WorkspaceMember:
    return WorkspaceMember(
        user_id=user_id,
        display_name=name,
        email=None,
        role_keys=(),
        permission_set_keys=(),
        department="",
        service=service,
    )


@dataclass
class _World:
    """Holders by scope, the workspace's members, and what was delivered."""

    asked: list[tuple[uuid.UUID, uuid.UUID, frozenset[str]]] = field(default_factory=list)
    sent: list[dict[str, object]] = field(default_factory=list)

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        self.asked.append((tenant_id, workspace_id, scopes))
        return [DIEU, AN, HEAD, FORMER, LANE] if scopes == {"sales.order.prepare"} else []

    async def list_members(self, context: AccessContext) -> list[WorkspaceMember]:
        return [
            _member(AN, "Nguyễn Văn An"),
            _member(DIEU, "Hoàng Thị Diệu"),
            _member(HEAD, "Đỗ Minh Giang"),
            _member(READER, "Vũ Thu Hà"),
            _member(LANE, "DW (tài khoản dịch vụ)", service=True),
        ]

    async def deliver(
        self,
        context: AccessContext,
        *,
        recipients: Sequence[uuid.UUID],
        source_key: str,
        title: str,
        body: str,
        link: str | None,
    ) -> None:
        self.sent.append({"recipients": list(recipients), "source_key": source_key, "link": link})


def _assignment(world: _World) -> Assignment:
    return Assignment(world, world, world)


async def test_the_candidates_are_the_members_holding_the_scope_by_name() -> None:
    world = _World()

    offered = await _assignment(world).candidates(_context(), "sales.order.prepare")

    # A holder who is no longer a member is not offered; a member without
    # the scope is not either, nor a service account holding it; the names
    # sort as the list shows them.
    assert [m.display_name for m in offered] == [
        "Hoàng Thị Diệu",
        "Nguyễn Văn An",
        "Đỗ Minh Giang",
    ]
    assert world.asked == [(TENANT, WORKSPACE, frozenset({"sales.order.prepare"}))]


async def test_eligible_is_who_the_list_offers_in_the_callers_workspace() -> None:
    world = _World()

    assert await _assignment(world).eligible(_context(), "sales.quote.prepare") == frozenset()
    # The check and the list are one answer: a holder who is no longer a
    # member, and a service account holding the scope, are neither offered
    # nor accepted by id.
    eligible = await _assignment(world).eligible(_context(), "sales.order.prepare")
    offered = await _assignment(world).candidates(_context(), "sales.order.prepare")
    assert eligible == {DIEU, AN, HEAD} == {m.user_id for m in offered}
    assert LANE not in eligible
    # Asked of the caller's own tenant and workspace, one scope at a time.
    assert world.asked[:2] == [
        (TENANT, WORKSPACE, frozenset({"sales.quote.prepare"})),
        (TENANT, WORKSPACE, frozenset({"sales.order.prepare"})),
    ]


async def test_the_new_assignee_is_told_once_per_subject_and_version() -> None:
    world = _World()
    case = uuid.UUID(int=0xC1)

    await _assignment(world).tell(
        _context(),
        DIEU,
        subject="sales.case",
        subject_id=case,
        version=4,
        title="t",
        body="b",
        link="/sales/orders/x",
    )

    assert world.sent == [
        {
            "recipients": [DIEU],
            "source_key": f"sales.case.assigned:{case}:4",
            "link": "/sales/orders/x",
        }
    ]


async def test_a_name_is_a_members_or_none() -> None:
    world = _World()

    assert await _assignment(world).name_of(_context(), HEAD) == "Đỗ Minh Giang"
    assert await _assignment(world).name_of(_context(), FORMER) is None


def test_the_audit_details_name_both_sides() -> None:
    assert assignment_details(AN, None) == {"assigned_from": str(AN), "assigned_to": None}
    assert assignment_details(None, DIEU) == {"assigned_from": None, "assigned_to": str(DIEU)}


def test_a_support_context_is_refused_and_a_member_is_not() -> None:
    with pytest.raises(PermissionDeniedError) as refused:
        refuse_support(
            _context(support=True), action="sales.case.assign", resource_type="r", resource_id="1"
        )
    assert refused.value.details["action"] == "sales.case.assign"

    refuse_support(_context(), action="sales.case.assign", resource_type="r", resource_id="1")
