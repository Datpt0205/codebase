"""Shared ticket 03: the admin's page of each mailbox composes, per member
whose mail a DW reads, the inbound and outbound folders the watch lane
stored and each context's last send.

In memory: two tenants with one workspace each, plus a second workspace of
tenant A. Every fake answers by the (tenant, workspace) it is asked, so a
read of the wrong pair shows up as the wrong rows, not as a pass.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest

from dw_kernel.errors import PermissionDeniedError
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.directory import WorkspaceMember
from dw_platform.application.mail_folder_watch import FolderState
from dw_platform.application.mailbox_status import (
    MailboxSends,
    MailboxSendsPort,
    MailboxStatus,
)
from dw_platform.application.membership_admin import MEMBERS_READ, MEMBERS_WRITE

TENANT_A, WS_A, WS_A2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
TENANT_B, WS_B = uuid.uuid4(), uuid.uuid4()
LAN, MAI, AN, VY = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
BINH = uuid.uuid4()
SALES_READS = frozenset({"sales.inbox.process"})
PURCHASING_READS = frozenset({"purchasing.request.intake"})
Pair = tuple[uuid.UUID, uuid.UUID]


def at(hour: int) -> datetime:
    return datetime(2026, 11, 27, hour, tzinfo=UTC)


def member(user: uuid.UUID, name: str, email: str | None) -> WorkspaceMember:
    return WorkspaceMember(
        user_id=user,
        display_name=name,
        email=email,
        role_keys=(),
        permission_set_keys=(),
        department="",
    )


@dataclass
class Members:
    by_pair: dict[Pair, list[WorkspaceMember]]

    async def list_members(self, context: AccessContext) -> list[WorkspaceMember]:
        return list(self.by_pair.get((context.tenant_id, context.workspace_id), []))


@dataclass
class Holders:
    """Each member's scopes, by the pair the membership is in."""

    scopes: dict[Pair, dict[uuid.UUID, frozenset[str]]]

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        held = self.scopes.get((tenant_id, workspace_id), {})
        return [user for user, mine in held.items() if mine & scopes]


@dataclass
class Watch:
    by_pair: dict[Pair, dict[str, FolderState]]

    async def states(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, FolderState]:
        return dict(self.by_pair.get((tenant_id, workspace_id), {}))


@dataclass
class Sends:
    by_pair: dict[Pair, dict[str, MailboxSends]]
    asked: list[Pair] = field(default_factory=list)

    async def sends(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> Mapping[str, MailboxSends]:
        self.asked.append((tenant_id, workspace_id))
        return dict(self.by_pair.get((tenant_id, workspace_id), {}))


def context(tenant: uuid.UUID, workspace: uuid.UUID, *scopes: str) -> AccessContext:
    return AccessContext(
        tenant_id=tenant,
        workspace_id=workspace,
        principal_id=uuid.uuid4(),
        roles=frozenset(),
        scopes=frozenset(scopes),
        plan_id="test",
    )


@dataclass
class World:
    sales_sends: Sends
    purchasing_sends: Sends
    status: MailboxStatus


@pytest.fixture
def world() -> World:
    members = Members(
        {
            (TENANT_A, WS_A): [
                member(AN, "An", "an@a.example"),
                member(LAN, "Lan", "Lan@A.example"),
                member(MAI, "Mai", "mai@a.example"),
                member(VY, "Vy", None),
            ],
            (TENANT_A, WS_A2): [member(LAN, "Lan", "lan@a.example")],
            (TENANT_B, WS_B): [member(BINH, "Bình", "lan@a.example")],
        }
    )
    holders = Holders(
        {
            (TENANT_A, WS_A): {
                # Lan works in the workers, Mai in a second worker, An reads nobody's mail,
                # Vy reads mail but has no address, so no folder.
                LAN: SALES_READS | PURCHASING_READS,
                MAI: PURCHASING_READS,
                AN: frozenset({MEMBERS_WRITE}),
                VY: SALES_READS,
            },
            (TENANT_A, WS_A2): {LAN: SALES_READS},
            (TENANT_B, WS_B): {BINH: SALES_READS},
        }
    )
    watch = Watch(
        {
            (TENANT_A, WS_A): {
                "lan@a.example": FolderState(
                    "lan@a.example",
                    first_seen_at=at(1),
                    last_file_at=at(2),
                    quiet_since=at(9),
                    told_at=at(9),
                    outbox_connected=True,
                ),
            },
            (TENANT_A, WS_A2): {
                "lan@a.example": FolderState("lan@a.example", at(1), outbox_connected=False)
            },
            (TENANT_B, WS_B): {
                "lan@a.example": FolderState("lan@a.example", at(5), outbox_connected=False)
            },
        }
    )
    sales_sends = Sends(
        {
            (TENANT_A, WS_A): {"lan@a.example": MailboxSends(last_sent_at=at(3))},
            (TENANT_B, WS_B): {
                "lan@a.example": MailboxSends(last_failed_at=at(6), last_failed="flow_failed")
            },
        }
    )
    purchasing_sends = Sends(
        {
            (TENANT_A, WS_A): {
                "lan@a.example": MailboxSends(
                    last_sent_at=at(4), last_failed_at=at(5), last_failed="not_connected"
                )
            }
        }
    )
    readers = {"sales": SALES_READS, "purchasing": PURCHASING_READS}
    sends: dict[str, MailboxSendsPort] = {"sales": sales_sends, "purchasing": purchasing_sends}
    status = MailboxStatus(
        authz=ScopeAuthorizationService(),
        members=members,
        holders=holders,
        watch=watch,
        readers=readers,
        sends=sends,
    )
    return World(sales_sends, purchasing_sends, status)


async def test_the_view_composes_inbound_outbound_and_each_contexts_last_send(
    world: World,
) -> None:
    lan, mai = await world.status.mailboxes(context(TENANT_A, WS_A, MEMBERS_WRITE))

    assert (lan.user_id, lan.display_name, lan.mailbox) == (LAN, "Lan", "lan@a.example")
    assert lan.read_by == ("sales", "purchasing")
    assert lan.watch is not None
    assert (lan.watch.last_file_at, lan.watch.quiet_since) == (at(2), at(9))
    assert lan.watch.outbox_connected is True
    assert lan.sends == (
        ("sales", MailboxSends(last_sent_at=at(3))),
        (
            "purchasing",
            MailboxSends(last_sent_at=at(4), last_failed_at=at(5), last_failed="not_connected"),
        ),
    )

    # Mai's folder is read by a second worker only, not looked at yet, and never sent from.
    assert (mai.user_id, mai.read_by, mai.watch, mai.sends) == (MAI, ("purchasing",), None, ())


async def test_only_members_whose_mail_a_dw_reads_and_who_have_an_address_are_listed(
    world: World,
) -> None:
    listed = await world.status.mailboxes(context(TENANT_A, WS_A, MEMBERS_WRITE))
    assert [box.user_id for box in listed] == [LAN, MAI]


async def test_a_context_whose_lane_reads_no_folder_here_names_nobody(world: World) -> None:
    only_dw1 = MailboxStatus(
        authz=world.status.authz,
        members=world.status.members,
        holders=world.status.holders,
        watch=world.status.watch,
        readers={"sales": SALES_READS},
        sends=world.status.sends,
    )
    (lan,) = await only_dw1.mailboxes(context(TENANT_A, WS_A, MEMBERS_WRITE))
    assert lan.read_by == ("sales",)

    nobody = MailboxStatus(
        authz=world.status.authz,
        members=world.status.members,
        holders=world.status.holders,
        watch=world.status.watch,
        readers={},
        sends=world.status.sends,
    )
    assert await nobody.mailboxes(context(TENANT_A, WS_A, MEMBERS_WRITE)) == []


@pytest.mark.parametrize("scopes", [(), (MEMBERS_READ,), ("sales.inbox.process",)])
async def test_refused_without_the_member_admin_scope_before_anything_is_read(
    world: World, scopes: tuple[str, ...]
) -> None:
    with pytest.raises(PermissionDeniedError):
        await world.status.mailboxes(context(TENANT_A, WS_A, *scopes))
    assert world.sales_sends.asked == world.purchasing_sends.asked == []


async def test_another_workspaces_state_and_sends_never_reach_this_one(world: World) -> None:
    (lan,) = await world.status.mailboxes(context(TENANT_A, WS_A2, MEMBERS_WRITE))
    assert lan.read_by == ("sales",)
    assert lan.watch is not None and lan.watch.outbox_connected is False
    assert lan.sends == ()
    assert world.sales_sends.asked == [(TENANT_A, WS_A2)]


async def test_another_tenants_same_address_is_never_read_into_this_one(world: World) -> None:
    """Tenant B's admin sees B's Bình under the same address, with B's
    state and B's failure, and nothing of tenant A's Lan."""
    (binh,) = await world.status.mailboxes(context(TENANT_B, WS_B, MEMBERS_WRITE))
    assert (binh.user_id, binh.read_by) == (BINH, ("sales",))
    assert binh.watch is not None and binh.watch.first_seen_at == at(5)
    assert binh.sends == (("sales", MailboxSends(last_failed_at=at(6), last_failed="flow_failed")),)
    assert world.sales_sends.asked == [(TENANT_B, WS_B)]
    assert world.purchasing_sends.asked == [(TENANT_B, WS_B)]
