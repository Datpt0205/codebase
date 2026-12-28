"""Unit: a permission set given for a time.

The dates (`GrantWindow`, `new_window`), the reason, and the one rule a grant
meets at the decision: an ERP write's stamp is never met by a scope a grant
lends (`holds_stamped_scope`), any other stamp is.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from dw_kernel.errors import DomainError
from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_platform.adapters.persistence.caching_lookup import CachingMembershipLookup
from dw_platform.application.access_context import AccessContext
from dw_platform.application.approval_deciders import Admission
from dw_platform.application.authorization import ApprovalAudience, holds_stamped_scope
from dw_platform.application.identity import MembershipAccess
from dw_platform.domain.approval import ApprovalRequest
from dw_platform.domain.membership_grant import (
    MAX_GRANT_SPAN,
    REASON_MAX,
    GrantWindow,
    grant_reason,
    new_window,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 30, 3, 0, tzinfo=UTC)
WINDOW = GrantWindow(valid_from=NOW, valid_until=NOW + timedelta(days=3))
TICK = timedelta(microseconds=1)


@pytest.mark.parametrize(
    ("at", "held"),
    [
        (NOW - TICK, False),
        (NOW, True),
        (NOW + timedelta(days=1), True),
        (NOW + timedelta(days=3) - TICK, True),
        (NOW + timedelta(days=3), False),
    ],
    ids=["before", "at-start", "inside", "last-instant", "at-end"],
)
def test_a_window_holds_from_its_start_until_just_before_its_end(at: datetime, held: bool) -> None:
    assert WINDOW.in_force(at) is held


def test_a_window_reads_its_state_by_the_same_dates() -> None:
    assert WINDOW.state(NOW - TICK, revoked=False) == "upcoming"
    assert WINDOW.state(NOW, revoked=False) == "active"
    assert WINDOW.state(NOW + timedelta(days=3), revoked=False) == "ended"
    assert WINDOW.state(NOW + timedelta(days=1), revoked=True) == "revoked"


def test_a_new_window_starting_in_the_past_starts_now() -> None:
    window = new_window(NOW - timedelta(days=2), NOW + timedelta(days=1), now=NOW)
    assert window == GrantWindow(NOW, NOW + timedelta(days=1))


def test_a_new_window_may_run_exactly_the_longest_span() -> None:
    later = NOW + timedelta(days=1)
    window = new_window(later, later + MAX_GRANT_SPAN, now=NOW)
    assert window.valid_until - window.valid_from == MAX_GRANT_SPAN


@pytest.mark.parametrize(
    ("start", "until"),
    [
        (NOW, NOW),
        (NOW + timedelta(days=2), NOW + timedelta(days=1)),
        (NOW - timedelta(days=3), NOW - timedelta(days=1)),
        (NOW, NOW + MAX_GRANT_SPAN + TICK),
        (NOW.replace(tzinfo=None), NOW.replace(tzinfo=None) + timedelta(days=1)),
    ],
    ids=["empty", "backwards", "already-over", "too-long", "no-zone"],
)
def test_a_window_an_admin_may_not_give_is_refused(start: datetime, until: datetime) -> None:
    with pytest.raises(DomainError):
        new_window(start, until, now=NOW)


def test_a_reason_is_trimmed_and_bounded() -> None:
    assert grant_reason("  An nghỉ phép  ") == "An nghỉ phép"
    with pytest.raises(DomainError):
        grant_reason("   ")
    with pytest.raises(DomainError):
        grant_reason("x" * (REASON_MAX + 1))


# ---- the stamp, and what a grant lends ----------------------------------------

TENANT, WORKSPACE = uuid.uuid4(), uuid.uuid4()
SCOPE = "sales.bravo.write"


def _request(approval_type: str, required_scope: str | None = SCOPE) -> ApprovalRequest:
    return ApprovalRequest(
        id=uuid.uuid4(),
        tenant_id=TenantId(TENANT),
        workspace_id=WorkspaceId(WORKSPACE),
        run_id=None,
        approval_type=approval_type,
        requested_by=UserId(uuid.uuid4()),
        reason="Duyệt thử",
        payload={"makers": []},
        required_scope=required_scope,
    )


def _caller(*, delegated: frozenset[str]) -> AccessContext:
    return AccessContext(
        tenant_id=TENANT,
        workspace_id=WORKSPACE,
        principal_id=uuid.uuid4(),
        roles=frozenset(),
        scopes=frozenset({"approvals.decide", SCOPE}),
        plan_id="professional",
        delegated_scopes=delegated,
    )


def test_a_bravo_writes_stamp_is_not_met_by_a_lent_scope() -> None:
    lent = _caller(delegated=frozenset({SCOPE}))
    own = _caller(delegated=frozenset())
    write = _request("erp_write.sales_order")

    assert holds_stamped_scope(lent, write) is False
    assert holds_stamped_scope(own, write) is True
    # Another type stamped with the same scope is met by the lent one.
    assert holds_stamped_scope(lent, _request("sales.quote")) is True
    # A lent scope other than the stamp does not taint the caller's own.
    other = _caller(delegated=frozenset({"sales.price.read"}))
    assert holds_stamped_scope(other, write) is True


def test_a_lent_stamp_on_a_bravo_write_is_seen_and_locked() -> None:
    """The inbox's SQL filter asks the scope alone, so `may_see` must too: a
    delegate sees the ERP write and is not offered it."""
    audience = ApprovalAudience(context=_caller(delegated=frozenset({SCOPE})), holds_decide=True)
    write = _request("erp_write.purchase_order")
    assert audience.may_see(write) is True
    assert audience.may_decide(write) is False


# ---- what a grant lends, through the access cache -------------------------------


class _Cache:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def set(self, key: str, value: str, *, ttl_seconds: int) -> None:
        self.store[key] = value

    async def delete_pattern(self, pattern: str) -> None:
        raise NotImplementedError("not exercised by these tests")


class _Lookup:
    def __init__(self, access: MembershipAccess) -> None:
        self.access = access
        self.calls = 0

    async def find_access(
        self, subject: str, issuer: str, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        self.calls += 1
        return self.access


async def test_what_a_grant_lends_survives_the_cache_and_a_legacy_entry_is_re_read() -> None:
    """A cached access that lost `delegated_scopes` would let a lent scope
    decide an ERP write. Served from the cache it is the same set; an entry
    written before the field existed is read again, never read as "none"."""
    access = MembershipAccess(
        tenant_id=TENANT,
        workspace_id=WORKSPACE,
        principal_id=uuid.uuid4(),
        roles=frozenset(),
        scopes=frozenset({"approvals.decide", SCOPE}),
        groups=frozenset(),
        clearance="internal",
        plan_id="professional",
        feature_flags=frozenset(),
        delegated_scopes=frozenset({SCOPE}),
    )
    cache, inner = _Cache(), _Lookup(access)
    lookup = CachingMembershipLookup(inner, cache)

    await lookup.find_access("sub", "iss", TENANT, WORKSPACE)
    served = await lookup.find_access("sub", "iss", TENANT, WORKSPACE)
    assert inner.calls == 1
    assert served is not None and served.delegated_scopes == frozenset({SCOPE})

    [key] = cache.store
    legacy = json.loads(cache.store[key])
    del legacy["delegated_scopes"]
    cache.store[key] = json.dumps(legacy)
    reread = await lookup.find_access("sub", "iss", TENANT, WORKSPACE)
    assert inner.calls == 2
    assert reread is not None and reread.delegated_scopes == frozenset({SCOPE})


# ---- who is reminded of an ERP write -----------------------------------------


class _BravoGuards:
    """An ERP write's guard: judges the person, cannot say for whom."""

    def judges_person(self, approval_type: str) -> bool:
        return True

    def hands_over(self, approval_type: str) -> bool:
        return False

    async def admits(self, request: ApprovalRequest, person: AccessContext) -> bool:
        raise NotImplementedError("a type that does not hand over is never asked")


class _Members:
    def __init__(self, lent: frozenset[str]) -> None:
        self.lent = lent

    async def find_member_access(
        self, user_id: uuid.UUID, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=user_id,
            roles=frozenset(),
            scopes=frozenset({"approvals.decide", SCOPE}),
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
            delegated_scopes=self.lent,
        )


async def test_a_bravo_write_is_not_put_to_whom_a_grant_lends_its_stamp() -> None:
    """The reminder lane's `Admission` reads the decision's own rule: a
    delegate holding the stamp through a grant is not told to decide what
    `decide` would refuse them (failure-modes #2)."""
    write = _request("erp_write.sales_order")
    lent = Admission(_BravoGuards(), _Members(frozenset({SCOPE})))
    own = Admission(_BravoGuards(), _Members(frozenset()))
    assert await lent.admits(write, uuid.uuid4()) is False
    assert await own.admits(write, uuid.uuid4()) is True
