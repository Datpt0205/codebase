"""SQL implementation of the temporary grants repository.

The database decides whether a grant may exist: the grantee is a member of the
workspace (the foreign key to the membership), the grantor is not the grantee,
the window is bounded, and separation of duties holds with everything the
grantee already holds (`platform.guard_membership_grant`, migration
192ddc1e66ff). This module writes under the caller's tenant and workspace RLS,
puts the audit event in the same transaction, and reads the refusals back by
the constraint each one names.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_kernel.errors import ConflictError, NotFoundError
from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.integrity import constraint_of
from dw_platform.adapters.persistence.repositories import SqlAuditRepository
from dw_platform.adapters.persistence.separation_of_duties import (
    separation_of_duties_conflict,
)
from dw_platform.adapters.persistence.tenant_session import TenantScope, tenant_session
from dw_platform.application.access_context import AccessContext
from dw_platform.application.membership_grants import NewGrant, PersonRef, StoredGrant
from dw_platform.domain.audit import AuditEvent
from dw_platform.domain.membership_grant import GrantWindow

_NOT_A_MEMBER = "fk_membership_grants_membership"
_SELF = "ck_membership_grants_not_self"
# The admin list is one workspace's grants; a bound, not a page.
_LIST_LIMIT = 500


def _person(user_id: uuid.UUID | None, name: str | None) -> PersonRef | None:
    if user_id is None:
        return None
    return PersonRef(user_id=user_id, display_name=name or "")


@dataclass(frozen=True)
class SqlMembershipGrantsRepository:
    session_factory: async_sessionmaker[AsyncSession]

    async def list_grants(self, context: AccessContext) -> list[StoredGrant]:
        grants, sets = tables.membership_grants, tables.permission_sets
        grantee = tables.users.alias("grantee")
        absent = tables.users.alias("absent")
        grantor = tables.users.alias("grantor")
        async with tenant_session(
            self.session_factory, TenantScope.from_access_context(context)
        ) as session:
            rows = (
                await session.execute(
                    sa.select(
                        grants,
                        grantee.c.display_name.label("grantee_name"),
                        absent.c.display_name.label("absent_name"),
                        grantor.c.display_name.label("grantor_name"),
                        sets.c.name.label("set_name"),
                    )
                    .select_from(
                        grants.join(grantee, grantee.c.id == grants.c.user_id)
                        .join(sets, sets.c.key == grants.c.permission_set_key)
                        .outerjoin(absent, absent.c.id == grants.c.on_behalf_of)
                        .outerjoin(grantor, grantor.c.id == grants.c.granted_by)
                    )
                    .where(
                        grants.c.tenant_id == context.tenant_id,
                        grants.c.workspace_id == context.workspace_id,
                    )
                    .order_by(grants.c.created_at.desc(), grants.c.id)
                    .limit(_LIST_LIMIT)
                )
            ).all()
        return [
            StoredGrant(
                id=row.id,
                grantee=PersonRef(user_id=row.user_id, display_name=row.grantee_name),
                permission_set_key=row.permission_set_key,
                permission_set_name=row.set_name,
                window=GrantWindow(valid_from=row.valid_from, valid_until=row.valid_until),
                on_behalf_of=_person(row.on_behalf_of, row.absent_name),
                reason=row.reason,
                granted_by=_person(row.granted_by, row.grantor_name),
                created_at=row.created_at,
                revoked_at=row.revoked_at,
            )
            for row in rows
        ]

    async def permission_set_scopes(self, key: str) -> frozenset[str] | None:
        async with self.session_factory() as session, session.begin():
            scopes = await session.scalar(
                sa.select(tables.permission_sets.c.scopes).where(
                    tables.permission_sets.c.key == key
                )
            )
        return None if scopes is None else frozenset(scopes)

    async def is_member(self, context: AccessContext, user_id: uuid.UUID) -> bool:
        async with tenant_session(
            self.session_factory, TenantScope.from_access_context(context)
        ) as session:
            found = await session.scalar(
                sa.select(tables.memberships.c.id).where(
                    tables.memberships.c.tenant_id == context.tenant_id,
                    tables.memberships.c.workspace_id == context.workspace_id,
                    tables.memberships.c.user_id == user_id,
                )
            )
        return found is not None

    async def grant(self, context: AccessContext, grant: NewGrant, audit: AuditEvent) -> None:
        async with tenant_session(
            self.session_factory, TenantScope.from_access_context(context)
        ) as session:
            try:
                await session.execute(
                    sa.insert(tables.membership_grants).values(
                        id=grant.id,
                        tenant_id=context.tenant_id,
                        workspace_id=context.workspace_id,
                        user_id=grant.user_id,
                        permission_set_key=grant.permission_set_key,
                        valid_from=grant.window.valid_from,
                        valid_until=grant.window.valid_until,
                        on_behalf_of=grant.on_behalf_of,
                        reason=grant.reason,
                        granted_by=context.principal_id,
                    )
                )
            except IntegrityError as exc:
                conflict = separation_of_duties_conflict(exc)
                if conflict is not None:
                    raise conflict from exc
                constraint = constraint_of(exc)
                if constraint == _NOT_A_MEMBER:
                    raise NotFoundError(
                        "Không tìm thấy thành viên này trong không gian làm việc.",
                        details={"user_id": str(grant.user_id)},
                    ) from exc
                if constraint == _SELF:
                    raise ConflictError(
                        "Quyền tạm phải giao cho người khác, không phải người cấp hay người vắng"
                        " mặt.",
                        details={"user_id": str(grant.user_id)},
                    ) from exc
                raise
            await SqlAuditRepository(session).append(audit)

    async def revoke(self, context: AccessContext, grant_id: uuid.UUID, audit: AuditEvent) -> bool:
        grants = tables.membership_grants
        async with tenant_session(
            self.session_factory, TenantScope.from_access_context(context)
        ) as session:
            row = (
                await session.execute(
                    sa.update(grants)
                    .where(
                        grants.c.id == grant_id,
                        grants.c.tenant_id == context.tenant_id,
                        grants.c.workspace_id == context.workspace_id,
                        grants.c.revoked_at.is_(None),
                    )
                    .values(revoked_at=sa.func.now(), revoked_by=context.principal_id)
                    .returning(grants.c.id)
                )
            ).first()
            if row is None:
                return False
            await SqlAuditRepository(session).append(audit)
        return True
