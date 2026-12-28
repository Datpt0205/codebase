"""The approvals routes over the real `ApproveAndResumeService` with a fake store.

What the page reads (`required_scope`, `can_decide`, `requested_by_me`) and that the server
refuses a decision the page would have locked, called directly over HTTP with
no page in front of it (ADR 0004-approval-decider-stamped-as-required-scope). Tenant isolation of
the read is the database's job, covered against a real one by `dw_agent_runtime`'s
`test_approval_decider_scope.py`; workspace isolation is the repository's,
covered against a real one by `test_approval_workspace.py` there. Here: the
routes hand the repository the caller's own workspace, and answer 404 for
another workspace's request (approval-audit-and-workspace/02); and they hand
it the caller's `ApprovalAudience`, so a stamped request the caller may
neither decide nor asked for is a 404 by id, absent from the list, and a 404
to a decision (ADR 0004-approval-decider-stamped-as-required-scope, amendment 2026-10-07). The SQL
filter itself is held to `ApprovalAudience.may_see` by `dw_platform`'s
`test_approval_visibility.py`.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager

from dw_agent_runtime.approval_flow import ApproveAndResumeService
from dw_api.bootstrap import ApiContainer
from dw_api.health import CheckState, HealthService
from dw_api.main import create_app
from dw_api.settings import ApiSettings
from dw_kernel.errors import ConflictError
from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_kernel.pagination import CursorPosition, Page, PageQuery, PageRequest, encode_cursor
from dw_kernel.ports import SystemClock, Uuid4Generator
from dw_platform.adapters.identity.dev_token import DevTokenVerifier
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ApprovalAudience, ScopeAuthorizationService
from dw_platform.application.entitlement import DEFAULT_PLANS, PlanEntitlementService
from dw_platform.application.identity import DbAccessContextFactory, MembershipAccess
from dw_platform.domain.approval import (
    ApprovalDecision,
    ApprovalRequest,
    ApprovalStatus,
    decided_event_type,
)
from dw_platform.domain.audit import AuditEvent
from dw_platform.domain.outbox import OutboxEvent

pytestmark = pytest.mark.unit

SECRET = "unit-test-secret-0123456789abcdef"
TENANT = uuid.uuid4()
WORKSPACE = uuid.uuid4()
OTHER_WORKSPACE = uuid.uuid4()
VIEWER = uuid.uuid4()
SOMEONE_ELSE = uuid.uuid4()
BOARD_SCOPE = "demo.approve.board"


@dataclass
class FakeMembershipLookup:
    scopes: frozenset[str]
    roles: frozenset[str] = frozenset({"approver"})

    async def find_access(
        self, subject: str, issuer: str, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        if tenant_id != TENANT or workspace_id != WORKSPACE:
            return None
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=VIEWER,
            roles=self.roles,
            scopes=self.scopes,
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


@dataclass
class FakeApprovalRepo:
    """Honours the port: `save` refuses a stale version like the SQL one, and
    reads see the asked workspace only and what the audience may see, like the
    SQL ones."""

    request: ApprovalRequest
    decisions: list[ApprovalDecision] = field(default_factory=list)
    saved_version: int = 1
    asked_workspaces: list[uuid.UUID] = field(default_factory=list)

    def _mine(self, workspace_id: uuid.UUID, audience: ApprovalAudience) -> bool:
        self.asked_workspaces.append(workspace_id)
        return workspace_id == self.request.workspace_id.value and audience.may_see(self.request)

    async def get(
        self, request_id: uuid.UUID, *, workspace_id: uuid.UUID, audience: ApprovalAudience
    ) -> ApprovalRequest | None:
        found = self._mine(workspace_id, audience) and request_id == self.request.id
        return self.request if found else None

    async def save(self, request: ApprovalRequest) -> None:
        if request.version - 1 != self.saved_version:
            raise ConflictError("approval request was modified concurrently")
        self.saved_version = request.version

    async def add_decision(self, decision: ApprovalDecision) -> None:
        self.decisions.append(decision)

    async def nominate(self, request: ApprovalRequest) -> None:
        # The SQL write lands only while the request is pending.
        if self.request.status is not ApprovalStatus.PENDING:
            raise ConflictError("approval request already decided")
        self.request.nominee_id = request.nominee_id

    async def add(self, request: ApprovalRequest) -> None:
        raise NotImplementedError("not exercised by the approvals routes")

    async def list_pending(
        self, request: PageRequest, *, workspace_id: uuid.UUID, audience: ApprovalAudience
    ) -> Page[Any]:
        pending = (
            self._mine(workspace_id, audience) and self.request.status is ApprovalStatus.PENDING
        )
        return Page(items=(self.request,) if pending else (), next_cursor=None)

    async def list_decided(
        self, request: PageRequest, *, workspace_id: uuid.UUID, audience: ApprovalAudience
    ) -> Page[Any]:
        decided = self._mine(workspace_id, audience) and self.request.decided_at is not None
        return Page(items=(self.request,) if decided else (), next_cursor=None)


@dataclass
class FakeOutbox:
    """A request with no run announces its decision through the outbox."""

    events: list[OutboxEvent] = field(default_factory=list)

    async def add(self, event: OutboxEvent) -> None:
        self.events.append(event)

    async def list_unprocessed(self, limit: int = 100) -> list[OutboxEvent]:
        raise NotImplementedError("not exercised by the approvals routes")

    async def has_unprocessed(self, event_type: str, aggregate_id: uuid.UUID) -> bool:
        raise NotImplementedError("not exercised by the approvals routes")


@dataclass
class FakeAudit:
    """Every decision appends its audit row (approval-audit-and-workspace/01)."""

    events: list[AuditEvent] = field(default_factory=list)

    async def append(self, event: AuditEvent) -> None:
        self.events.append(event)


@dataclass
class FakeUoW:
    approvals: FakeApprovalRepo
    outbox: FakeOutbox
    audit: FakeAudit = field(default_factory=FakeAudit)

    async def __aenter__(self) -> "FakeUoW":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...


class RunnerThatMustNotRun:
    """These requests carry no run; reaching the runner would be a bug."""

    def hosts(self, **_: Any) -> bool:
        raise AssertionError("no run to host")

    async def resume(self, **_: Any) -> None:
        raise AssertionError("no run to resume")


def make_request(
    *, requested_by: uuid.UUID, required_scope: str | None, workspace: uuid.UUID = WORKSPACE
) -> ApprovalRequest:
    return ApprovalRequest(
        id=uuid.uuid4(),
        tenant_id=TenantId(TENANT),
        workspace_id=WorkspaceId(workspace),
        approval_type="demo.action.approve",
        requested_by=UserId(requested_by),
        reason="cần duyệt",
        required_scope=required_scope,
    )


def make_container(
    repo: FakeApprovalRepo,
    scopes: frozenset[str],
    outbox: FakeOutbox | None = None,
    roles: frozenset[str] = frozenset({"approver"}),
) -> ApiContainer:
    resolved_outbox = outbox or FakeOutbox()

    async def ok_probe() -> CheckState:
        return "ok"

    def uow_factory(context: AccessContext) -> Any:
        return FakeUoW(approvals=repo, outbox=resolved_outbox)

    return ApiContainer(
        settings=ApiSettings(profile="test", dev_secret=SECRET),
        engine=None,
        health_service=HealthService(probes={"database": ok_probe}),
        token_verifier=DevTokenVerifier(SECRET),
        access_context_factory=DbAccessContextFactory(FakeMembershipLookup(scopes, roles)),
        identity_bootstrap=None,
        uow_factory=uow_factory,
        authorization=ScopeAuthorizationService(),
        entitlement=PlanEntitlementService(DEFAULT_PLANS),
        approval_flow=ApproveAndResumeService(
            uow_factory=uow_factory,
            runner=RunnerThatMustNotRun(),  # type: ignore[arg-type]
            run_store=None,  # type: ignore[arg-type]
            clock=SystemClock(),
            id_generator=Uuid4Generator(),
        ),
    )


async def _call(
    container: ApiContainer,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    params: dict[str, str] | None = None,
) -> httpx.Response:
    token = DevTokenVerifier(SECRET).issue("dev|approver", email="approver@example.com")
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Tenant-Id": str(TENANT),
        "X-Workspace-Id": str(WORKSPACE),
    }
    app = create_app(container)
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(
                method, f"/api/v1/approvals{path}", headers=headers, json=body, params=params
            )


@pytest.mark.parametrize(
    ("requested_by", "required_scope", "mine"),
    [(SOMEONE_ELSE, BOARD_SCOPE, False), (VIEWER, BOARD_SCOPE, True), (VIEWER, None, True)],
)
async def test_the_view_carries_the_stamp_and_whose_request_it_is(
    requested_by: uuid.UUID, required_scope: str | None, mine: bool
) -> None:
    request = make_request(requested_by=requested_by, required_scope=required_scope)
    # Someone else's stamped request is served to a holder of the stamp only.
    scopes = {"approvals.read"} | (set() if mine else {"approvals.decide", BOARD_SCOPE})
    container = make_container(FakeApprovalRepo(request), frozenset(scopes))

    response = await _call(container, "GET", f"/{request.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["required_scope"] == required_scope
    assert body["requested_by_me"] is mine
    # A boolean, not an id: no other member's identity reaches the browser.
    assert str(requested_by) not in response.text


async def test_a_decided_request_is_listed_apart_and_to_its_audience_only() -> None:
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE)
    holder = frozenset({"approvals.read", "approvals.decide", BOARD_SCOPE})
    container = make_container(FakeApprovalRepo(request), holder)
    waiting = await _call(container, "GET", "/decided")
    assert (waiting.status_code, waiting.json()["items"]) == (200, [])

    request.status, request.decided_at = ApprovalStatus.APPROVED, SystemClock().now()
    decided = await _call(container, "GET", "/decided")
    assert [i["status"] for i in decided.json()["items"]] == ["approved"]
    assert (await _call(container, "GET", "")).json()["items"] == []

    outside = make_container(FakeApprovalRepo(request), frozenset({"approvals.read"}))
    assert (await _call(outside, "GET", "/decided")).json()["items"] == []
    no_scope = make_container(FakeApprovalRepo(request), frozenset())
    assert (await _call(no_scope, "GET", "/decided")).status_code == 403


PLATFORM_ADMIN = frozenset({"platform_admin"})


@pytest.mark.parametrize(
    ("roles", "scopes", "required_scope", "can_decide"),
    [
        (frozenset({"approver"}), {"approvals.decide", BOARD_SCOPE}, BOARD_SCOPE, True),
        (frozenset({"approver"}), set(), None, False),
        (PLATFORM_ADMIN, {"platform.admin", BOARD_SCOPE}, BOARD_SCOPE, True),
        (PLATFORM_ADMIN, {"platform.admin"}, None, True),
    ],
    ids=["holder", "no-decide-right", "admin-with-stamp", "admin-unstamped"],
)
async def test_can_decide_is_the_servers_answer_in_the_list_and_the_detail(
    roles: frozenset[str], scopes: set[str], required_scope: str | None, can_decide: bool
) -> None:
    """ADR 0004-approval-decider-stamped-as-required-scope: the session's `hasScope` passes
    `platform_admin` on every scope, so the page locks on this instead, built from the checks
    `decide` runs."""
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=required_scope)
    container = make_container(
        FakeApprovalRepo(request), frozenset({"approvals.read", *scopes}), roles=roles
    )

    detail = await _call(container, "GET", f"/{request.id}")
    listed = await _call(container, "GET", "")

    assert detail.status_code == 200
    assert detail.json()["can_decide"] is can_decide
    assert [item["can_decide"] for item in listed.json()["items"]] == [can_decide]


@pytest.mark.parametrize(
    ("strict", "requested_by", "named_makers", "refused"),
    [
        (True, VIEWER, [], True),
        (True, SOMEONE_ELSE, [VIEWER], True),
        (True, SOMEONE_ELSE, [], False),
        (False, VIEWER, [], False),
    ],
    ids=["strict-own", "strict-named-maker", "strict-someone-elses", "unstrict-own"],
)
async def test_refused_as_maker_is_the_check_decide_makes(
    strict: bool, requested_by: uuid.UUID, named_makers: list[uuid.UUID], refused: bool
) -> None:
    """Shared ticket 14: a strict type refuses its makers both decisions, so
    the page locks both buttons on this field. It is the server's answer, and
    a decision the field says is refused is refused over HTTP, withdrawing
    included (the hidden button proves nothing)."""
    request = make_request(requested_by=requested_by, required_scope=None)
    request.payload["makers"] = [str(person) for person in named_makers]
    repo = FakeApprovalRepo(request)
    container = make_container(repo, frozenset({"approvals.read", "approvals.decide"}))
    assert container.approval_flow is not None
    if strict:
        container.approval_flow.strict_approval_prefixes = frozenset({"demo."})

    detail = await _call(container, "GET", f"/{request.id}")
    listed = await _call(container, "GET", "")
    assert detail.json()["refused_as_maker"] is refused
    assert [item["refused_as_maker"] for item in listed.json()["items"]] == [refused]

    decisions = [
        await _call(
            container, "POST", f"/{request.id}/decisions", {"approve": approve, "comment": "x"}
        )
        for approve in (False, True)
    ]
    if refused:
        assert [d.status_code for d in decisions] == [409, 409]
        assert {d.json()["details"]["rule"] for d in decisions} == {"maker_checker"}
        assert repo.decisions == [] and request.status is ApprovalStatus.PENDING
    else:
        assert decisions[0].status_code == 200, decisions[0].text


@pytest.mark.parametrize(
    ("roles", "scopes"),
    [
        (frozenset({"approver"}), {"approvals.read", "approvals.decide"}),
        (frozenset({"approver"}), {"approvals.read", BOARD_SCOPE}),
        (frozenset({"approver"}), {"approvals.read"}),
        (PLATFORM_ADMIN, {"platform.admin"}),
    ],
    ids=["decide-right-only", "stamp-without-decide-right", "reader", "admin-without-stamp"],
)
async def test_a_stamped_request_is_absent_to_whoever_may_not_decide_it(
    roles: frozenset[str], scopes: set[str]
) -> None:
    """ADR 0004-approval-decider-stamped-as-required-scope, amendment 2026-10-07: someone else's
    stamped request is served only to who may decide it. Everyone else gets "never existed" on every
    route, the decision included: a 403 would confirm it exists and name the
    scope it needs. Nothing is recorded."""
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE)
    repo = FakeApprovalRepo(request)
    container = make_container(repo, frozenset(scopes), roles=roles)

    listed = await _call(container, "GET", "")
    by_id = await _call(container, "GET", f"/{request.id}")
    decisions = [
        await _call(
            container, "POST", f"/{request.id}/decisions", {"approve": approve, "comment": "x"}
        )
        for approve in (True, False)
    ]

    assert listed.status_code == 200
    assert listed.json()["items"] == []
    assert by_id.status_code == 404
    assert [d.status_code for d in decisions] == [404, 404]
    assert BOARD_SCOPE not in by_id.text + "".join(d.text for d in decisions)
    assert repo.decisions == []
    assert request.status is ApprovalStatus.PENDING


async def test_the_requester_sees_their_stamped_request_but_cannot_approve_it() -> None:
    """Seeing is not deciding: the requester is served their own stamped request,
    locked (`can_decide` false), and an approval over HTTP is a 403 naming the
    stamp, with nothing recorded."""
    request = make_request(requested_by=VIEWER, required_scope=BOARD_SCOPE)
    repo = FakeApprovalRepo(request)
    container = make_container(repo, frozenset({"approvals.read", "approvals.decide"}))

    listed = await _call(container, "GET", "")
    response = await _call(
        container, "POST", f"/{request.id}/decisions", {"approve": True, "comment": ""}
    )

    assert [(i["id"], i["can_decide"]) for i in listed.json()["items"]] == [
        (str(request.id), False)
    ]
    assert response.status_code == 403
    assert response.json()["details"]["action"] == BOARD_SCOPE
    assert repo.decisions == []
    assert request.status is ApprovalStatus.PENDING


async def test_a_holder_of_the_stamp_decides_over_http() -> None:
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE)
    repo = FakeApprovalRepo(request)
    outbox = FakeOutbox()
    container = make_container(
        repo, frozenset({"approvals.read", "approvals.decide", BOARD_SCOPE}), outbox
    )

    response = await _call(
        container, "POST", f"/{request.id}/decisions", {"approve": True, "comment": "đồng ý"}
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["required_scope"] == BOARD_SCOPE
    assert len(repo.decisions) == 1
    # No run to resume, so the decision is announced once, in its own transaction.
    assert [e.event_type for e in outbox.events] == [decided_event_type("demo.action.approve")]


async def test_another_workspaces_approval_is_neither_listed_nor_found_nor_decided() -> None:
    """B in W2 holds `approvals.decide`; the request is W1's. The inbox does not
    list it, by id it is a 404 (not a 403: "not yours" and "never existed" are
    one answer), and a decision is refused before anything is recorded."""
    request = make_request(
        requested_by=SOMEONE_ELSE, required_scope=None, workspace=OTHER_WORKSPACE
    )
    repo = FakeApprovalRepo(request)
    container = make_container(repo, frozenset({"approvals.read", "approvals.decide"}))

    listed = await _call(container, "GET", "")
    by_id = await _call(container, "GET", f"/{request.id}")
    decided = await _call(
        container, "POST", f"/{request.id}/decisions", {"approve": True, "comment": ""}
    )

    assert listed.status_code == 200
    assert listed.json()["items"] == []
    assert by_id.status_code == 404
    assert decided.status_code == 404
    assert repo.decisions == []
    assert request.status is ApprovalStatus.PENDING
    # Every read asked for the caller's own workspace, never one from the request.
    assert set(repo.asked_workspaces) == {WORKSPACE}


async def test_the_inbox_lists_the_callers_own_workspace() -> None:
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=None)
    container = make_container(FakeApprovalRepo(request), frozenset({"approvals.read"}))

    response = await _call(container, "GET", "")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [str(request.id)]


@pytest.mark.parametrize(("workspace", "status"), [(WORKSPACE, 200), (OTHER_WORKSPACE, 422)])
async def test_a_cursor_is_bound_to_the_workspace_it_was_issued_in(
    workspace: uuid.UUID, status: int
) -> None:
    """The workspace is in the cursor's fingerprint as the tenant is."""
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=None)
    container = make_container(FakeApprovalRepo(request), frozenset({"approvals.read"}))
    cursor = encode_cursor(
        CursorPosition(sort_value=datetime.now(UTC), tiebreaker=uuid.uuid4()),
        PageQuery(key="approvals.pending", filters={"tenant": TENANT, "workspace": workspace}),
    )

    response = await _call(container, "GET", "", params={"cursor": cursor})

    assert response.status_code == status


@dataclass
class FakeToldNotices:
    """`ToldNoticesPort`: who was told, by approval; records what it was asked."""

    by_approval: dict[uuid.UUID, list[Any]]
    asked: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]] = field(default_factory=list)

    async def told(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, approval_id: uuid.UUID
    ) -> list[Any]:
        self.asked.append((tenant_id, workspace_id, approval_id))
        return list(self.by_approval.get(approval_id, []))


def _told(request: ApprovalRequest) -> FakeToldNotices:
    from dw_platform.application.approval_followups import ToldNotice
    from dw_platform.domain.approval_followups import Stage

    at = datetime(2026, 11, 24, 2, 0, tzinfo=UTC)
    return FakeToldNotices(
        {
            request.id: [
                ToldNotice(Stage.REMIND, SOMEONE_ELSE, "Khoa", at),
                ToldNotice(Stage.ESCALATE, uuid.uuid4(), "Bình", at),
            ]
        }
    )


async def test_the_page_reads_who_was_told_by_name_never_by_id() -> None:
    """Shared ticket 11: the approval's page lists who the lane reminded and
    who it was taken up to, asked in the caller's own tenant and workspace."""
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=None)
    container = make_container(FakeApprovalRepo(request), frozenset({"approvals.read"}))
    notices = _told(request)
    container.approval_notices = notices

    response = await _call(container, "GET", f"/{request.id}/notices")

    assert response.status_code == 200
    assert response.json() == [
        {"stage": "remind", "recipient_name": "Khoa", "told_at": "2026-11-24T02:00:00Z"},
        {"stage": "escalate", "recipient_name": "Bình", "told_at": "2026-11-24T02:00:00Z"},
    ]
    assert str(SOMEONE_ELSE) not in response.text
    assert notices.asked == [(TENANT, WORKSPACE, request.id)]


@pytest.mark.parametrize(
    ("scopes", "workspace", "status"),
    [
        # Someone else's stamped approval the caller may not decide: never existed.
        (frozenset({"approvals.read"}), WORKSPACE, 404),
        # Another workspace's approval: never existed either.
        (frozenset({"approvals.read", "approvals.decide", BOARD_SCOPE}), OTHER_WORKSPACE, 404),
        # No right to read approvals at all.
        (frozenset({"approvals.decide", BOARD_SCOPE}), WORKSPACE, 403),
    ],
    ids=["stamped-not-mine", "other-workspace", "no-read-right"],
)
async def test_who_was_told_of_an_approval_the_caller_may_not_see_is_not_read(
    scopes: frozenset[str], workspace: uuid.UUID, status: int
) -> None:
    request = make_request(
        requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE, workspace=workspace
    )
    container = make_container(FakeApprovalRepo(request), scopes)
    notices = _told(request)
    container.approval_notices = notices

    response = await _call(container, "GET", f"/{request.id}/notices")

    assert response.status_code == status
    assert "Khoa" not in response.text
    assert notices.asked == []


# --------------------------------------------------- hand over

COLLEAGUE = uuid.uuid4()
NO_STAMP = uuid.uuid4()


@dataclass
class FakeHolders:
    """Membership scopes in the caller's workspace: the requester holds both
    and may still never be handed her own request."""

    async def holding(
        self, tenant_id: uuid.UUID, workspace_id: uuid.UUID, scopes: frozenset[str]
    ) -> list[uuid.UUID]:
        assert (tenant_id, workspace_id) == (TENANT, WORKSPACE)
        by_scope = {
            "approvals.decide": [VIEWER, COLLEAGUE, SOMEONE_ELSE, NO_STAMP],
            BOARD_SCOPE: [VIEWER, COLLEAGUE, SOMEONE_ELSE],
        }
        return [p for scope in sorted(scopes) for p in by_scope.get(scope, [])]


class FakeMembers:
    """Each holder's access as sign-in builds it, for a type's guard."""

    async def find_member_access(
        self, user_id: uuid.UUID, tenant_id: uuid.UUID, workspace_id: uuid.UUID
    ) -> MembershipAccess | None:
        return MembershipAccess(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            principal_id=user_id,
            roles=frozenset(),
            scopes=frozenset({"approvals.decide", BOARD_SCOPE}),
            groups=frozenset(),
            clearance="internal",
            plan_id="professional",
            feature_flags=frozenset(),
        )


class FakeNames:
    async def names(self, people: Any) -> dict[uuid.UUID, str]:
        known = {VIEWER: "Khoa", COLLEAGUE: "Dũng", SOMEONE_ELSE: "Rina", NO_STAMP: "Long"}
        return {p: known[p] for p in people if p in known}


@dataclass
class FakeInbox:
    told: list[tuple[uuid.UUID, ...]] = field(default_factory=list)

    async def deliver(self, context: AccessContext, *, recipients: Any, **_: Any) -> None:
        self.told.append(tuple(recipients))


def _handing(
    request: ApprovalRequest, scopes: frozenset[str] = frozenset()
) -> tuple[ApiContainer, FakeApprovalRepo, FakeInbox]:
    from dw_platform.application.approval_handover import ApprovalHandover

    repo = FakeApprovalRepo(request)
    container = make_container(
        repo, scopes or frozenset({"approvals.read", "approvals.decide", BOARD_SCOPE})
    )
    inbox = FakeInbox()
    assert container.approval_flow is not None and container.uow_factory is not None
    container.approval_handover = ApprovalHandover(
        uow_factory=container.uow_factory,
        types=container.approval_flow,
        holders=FakeHolders(),
        members=FakeMembers(),
        people=FakeNames(),
        notices=inbox,
        clock=SystemClock(),
        ids=Uuid4Generator(),
    )
    return container, repo, inbox


def _to(person: uuid.UUID) -> dict[str, Any]:
    return {"nominee_id": str(person)}


async def test_a_decider_hands_it_over_and_the_page_names_the_nominee_never_their_id() -> None:
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE)
    container, repo, inbox = _handing(request)

    before = await _call(container, "GET", f"/{request.id}")
    candidates = await _call(container, "GET", f"/{request.id}/candidates")
    handed = await _call(container, "POST", f"/{request.id}/nominate", _to(COLLEAGUE))
    listed = await _call(container, "GET", "")

    assert before.json()["hand_over_refusal"] is None
    assert before.json()["nominee_name"] is None
    assert candidates.json() == [
        {"user_id": str(COLLEAGUE), "name": "Dũng"},
        {"user_id": str(VIEWER), "name": "Khoa"},
    ]
    assert handed.status_code == 200
    assert handed.json()["nominee_name"] == "Dũng"
    assert handed.json()["nominated_to_me"] is False
    assert str(COLLEAGUE) not in handed.text
    assert [item["nominee_name"] for item in listed.json()["items"]] == ["Dũng"]
    assert repo.request.nominee_id == COLLEAGUE
    assert inbox.told == [(COLLEAGUE,)]


@pytest.mark.parametrize(
    ("nominee", "status", "rule"),
    [
        (NO_STAMP, 422, "nominee_cannot_decide"),
        (uuid.uuid4(), 422, "nominee_cannot_decide"),
        (SOMEONE_ELSE, 409, "separation_of_duties"),
    ],
    ids=["no-stamp", "not-a-member", "requester"],
)
async def test_a_nominee_who_may_not_decide_it_is_refused(
    nominee: uuid.UUID, status: int, rule: str
) -> None:
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE)
    container, repo, inbox = _handing(request)

    response = await _call(container, "POST", f"/{request.id}/nominate", _to(nominee))

    assert response.status_code == status
    assert response.json()["details"]["rule"] == rule
    assert repo.request.nominee_id is None and inbox.told == []


async def test_who_may_not_decide_it_may_not_hand_it_over() -> None:
    """The control is disabled for them on the page; the server refuses the
    POST made without the page."""
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=None)
    container, repo, _ = _handing(request, frozenset({"approvals.read"}))

    view = await _call(container, "GET", f"/{request.id}")
    response = await _call(container, "POST", f"/{request.id}/nominate", _to(COLLEAGUE))
    candidates = await _call(container, "GET", f"/{request.id}/candidates")

    assert view.json()["hand_over_refusal"] == "not_a_decider"
    assert response.status_code == 403
    assert candidates.status_code == 403
    assert repo.request.nominee_id is None


async def test_the_requester_holding_the_right_may_not_pick_who_checks_her_request() -> None:
    """Khoa raised it and holds `approvals.decide` and the stamp: handing it
    over would be the maker choosing the checker reminded first."""
    request = make_request(requested_by=VIEWER, required_scope=BOARD_SCOPE)
    container, repo, inbox = _handing(request)

    view = await _call(container, "GET", f"/{request.id}")
    response = await _call(container, "POST", f"/{request.id}/nominate", _to(COLLEAGUE))
    candidates = await _call(container, "GET", f"/{request.id}/candidates")

    assert view.json()["hand_over_refusal"] == "maker"
    assert response.status_code == 409
    assert response.json()["details"]["rule"] == "maker"
    assert candidates.status_code == 409
    assert repo.request.nominee_id is None and inbox.told == []


class _PersonGuard:
    """A guard that may judge the person deciding, as an ERP write's does."""

    async def check(self, *_: Any) -> None:
        return None


async def test_a_guarded_type_and_a_decided_approval_are_refused_with_their_reason() -> None:
    guarded = make_request(requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE)
    container, repo, _ = _handing(guarded)
    assert container.approval_flow is not None
    container.approval_flow.decision_guards["demo."] = _PersonGuard()

    view = await _call(container, "GET", f"/{guarded.id}")
    refused = await _call(container, "POST", f"/{guarded.id}/nominate", _to(COLLEAGUE))

    assert view.json()["hand_over_refusal"] == "type_not_handed_over"
    assert refused.status_code == 409
    assert refused.json()["details"]["rule"] == "type_not_handed_over"

    decided = make_request(requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE)
    decided.status = ApprovalStatus.APPROVED
    container, repo, _ = _handing(decided)
    response = await _call(container, "POST", f"/{decided.id}/nominate", _to(COLLEAGUE))
    assert response.status_code == 409
    assert repo.request.nominee_id is None


async def test_another_workspace_s_approval_is_not_handed_over() -> None:
    request = make_request(
        requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE, workspace=OTHER_WORKSPACE
    )
    container, repo, _ = _handing(request)

    response = await _call(container, "POST", f"/{request.id}/nominate", _to(COLLEAGUE))

    assert response.status_code == 404
    assert repo.request.nominee_id is None


async def test_any_holder_still_decides_an_approval_handed_to_someone_else() -> None:
    """The nominee is whose turn it is, never a lock: handed to Dũng, the
    approval is approved by Khoa over HTTP."""
    request = make_request(requested_by=SOMEONE_ELSE, required_scope=BOARD_SCOPE)
    container, repo, _ = _handing(request)
    await _call(container, "POST", f"/{request.id}/nominate", _to(COLLEAGUE))

    decided = await _call(container, "POST", f"/{request.id}/decisions", {"approve": True})

    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    assert [d.decided_by for d in repo.decisions] == [UserId(VIEWER)]
