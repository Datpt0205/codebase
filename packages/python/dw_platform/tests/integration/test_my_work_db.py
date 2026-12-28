"""Integration: the platform's source of "Việc của tôi",
the pending approvals the caller may decide, read through the real store.

Another tenant's approval, even under this workspace's id, and another
workspace's of this tenant never reach the caller's list: RLS narrows by
tenant and the store by workspace, and the source adds nothing beside them.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import pytest
from pg_harness import DatabaseUrls
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from dw_kernel.ids import TenantId, UserId, WorkspaceId
from dw_platform.adapters.persistence.uow import SqlPlatformUnitOfWorkFactory
from dw_platform.application.access_context import AccessContext
from dw_platform.application.authorization import ScopeAuthorizationService
from dw_platform.application.my_work import PendingApprovalsWork
from dw_platform.domain.approval import ApprovalRequest

pytestmark = pytest.mark.integration


@pytest.fixture
async def sessions(db_urls: DatabaseUrls) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(db_urls.app, poolclass=NullPool)
    yield async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    await engine.dispose()


def _caller(tenant: uuid.UUID, workspace: uuid.UUID) -> AccessContext:
    return AccessContext(
        tenant_id=tenant,
        workspace_id=workspace,
        principal_id=uuid.uuid4(),
        roles=frozenset({"member"}),
        scopes=frozenset({"approvals.read", "approvals.decide"}),
        plan_id="professional",
    )


async def _raise(sessions: async_sessionmaker[AsyncSession], requester: AccessContext) -> uuid.UUID:
    request = ApprovalRequest(
        id=uuid.uuid4(),
        tenant_id=TenantId(requester.tenant_id),
        workspace_id=WorkspaceId(requester.workspace_id),
        approval_type="demo.my_work.dispatch",
        requested_by=UserId(requester.principal_id),
        reason="test",
        payload={"makers": [str(requester.principal_id)]},
    )
    async with SqlPlatformUnitOfWorkFactory(sessions)(requester) as uow:
        await uow.approvals.add(request)
        await uow.commit()
    return request.id


async def test_only_the_callers_tenant_and_workspace_are_listed(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    tenant, workspace, other_tenant = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    mine = await _raise(sessions, _caller(tenant, workspace))
    await _raise(sessions, _caller(other_tenant, workspace))
    await _raise(sessions, _caller(tenant, uuid.uuid4()))
    source = PendingApprovalsWork(
        SqlPlatformUnitOfWorkFactory(sessions), ScopeAuthorizationService()
    )

    found = await source.items(_caller(tenant, workspace))
    elsewhere = await source.items(_caller(other_tenant, uuid.uuid4()))

    assert [item.id for item in found.items] == [str(mine)]
    assert elsewhere.items == ()
