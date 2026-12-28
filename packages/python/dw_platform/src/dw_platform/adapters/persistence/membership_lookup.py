"""SQL implementation of the membership lookup used to build AccessContext.

The requested tenant becomes the RLS context for the lookup transaction itself:
if the caller is not a member, RLS + the membership predicate return no rows and
access is denied. The client-requested tenant is only ever used as a filter that
must be CONFIRMED by data, never trusted directly.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from dw_kernel.ports import SystemClock, UtcClock
from dw_platform.adapters.persistence import tables
from dw_platform.adapters.persistence.hierarchy_repo import SUBTREE_QUERY
from dw_platform.application.authorization import (
    MEMBER_ROLE,
    PLATFORM_ADMIN_ROLE,
    RECORDS_ALL_READ,
)
from dw_platform.application.identity import SERVICE_SUBJECT_PREFIX, MembershipAccess
from dw_platform.domain.membership_grant import GrantWindow

_SET_LOOKUP_CONTEXT = text("SELECT set_config('app.tenant_id', :tenant_id, true)")
_SET_LINKED_CONTEXT = text(
    "SELECT set_config('app.principal_id', :principal_id, true),"
    "       set_config('app.tenant_id', :tenant_id, true)"
)


# `membership_grants` is narrowed by workspace as well as tenant. Bound for the
# reading transaction only (`is_local`), from the membership being resolved.
_BIND_GRANT_SCOPE = text(
    "SELECT set_config('app.tenant_id', :tenant_id, true),"
    "       set_config('app.workspace_id', :workspace_id, true)"
)


def in_open_workspace() -> sa.ColumnElement[bool]:
    """The membership's workspace is not archived: an archived one lets nobody
    in, so it has nobody to tell and is no choice at sign-in. The one reading
    of ``archived_at``; the access context, "who in this workspace holds X"
    and a person's own list of workspaces all ask it."""
    return tables.memberships.c.workspace_id.in_(
        sa.select(tables.workspaces.c.id).where(tables.workspaces.c.archived_at.is_(None))
    )


@dataclass(frozen=True, slots=True)
class HeldScopes:
    """What a membership holds at one instant."""

    # Everything: its roles', its permission sets' and its grants' in force.
    scopes: frozenset[str]
    # Held only through a grant in force: what it would lose were the grant
    # gone. An ERP write is never decided on one (`holds_stamped_scope`).
    delegated: frozenset[str]


async def granted_set_keys(
    session: AsyncSession,
    tenant_id: UUID,
    workspace_id: UUID,
    at: datetime,
    user_id: UUID | None = None,
) -> dict[UUID, frozenset[str]]:
    """The permission sets each member of one workspace holds through a grant
    in force at ``at``, by user id; with ``user_id``, that
    member's alone. Revoked, ended or not yet begun gives nothing.

    Binds ``app.tenant_id`` and ``app.workspace_id`` for the rest of the
    transaction (`is_local`): the table's RLS narrows by both. Both must come
    from a membership the caller has already confirmed, never a request."""
    await session.execute(
        _BIND_GRANT_SCOPE, {"tenant_id": str(tenant_id), "workspace_id": str(workspace_id)}
    )
    grants = tables.membership_grants
    query = sa.select(
        grants.c.user_id, grants.c.permission_set_key, grants.c.valid_from, grants.c.valid_until
    ).where(
        grants.c.tenant_id == tenant_id,
        grants.c.workspace_id == workspace_id,
        grants.c.revoked_at.is_(None),
        # Narrows the read only; `in_force` below decides.
        grants.c.valid_until > at,
    )
    if user_id is not None:
        query = query.where(grants.c.user_id == user_id)
    held: defaultdict[UUID, set[str]] = defaultdict(set)
    for row in await session.execute(query):
        if GrantWindow(row.valid_from, row.valid_until).in_force(at):
            held[row.user_id].add(row.permission_set_key)
    return {member: frozenset(keys) for member, keys in held.items()}


async def _catalogue_scopes(
    session: AsyncSession, role_keys: frozenset[str], permission_set_keys: frozenset[str]
) -> frozenset[str]:
    scopes: set[str] = set()
    if role_keys:
        for (role_scopes,) in await session.execute(
            sa.select(tables.roles.c.scopes).where(tables.roles.c.key.in_(role_keys))
        ):
            scopes.update(role_scopes)
    if permission_set_keys:
        for (set_scopes,) in await session.execute(
            sa.select(tables.permission_sets.c.scopes).where(
                tables.permission_sets.c.key.in_(permission_set_keys)
            )
        ):
            scopes.update(set_scopes)
    return frozenset(scopes)


async def effective_scopes(
    session: AsyncSession,
    role_keys: frozenset[str],
    permission_set_keys: frozenset[str],
    granted_keys: frozenset[str],
) -> HeldScopes:
    """A membership's scopes: its roles', its permission sets' and the sets of
    its grants in force (`granted_set_keys`), unioned.

    Permission Sets (ADR-001 Phase 3) are additive scopes attached to a
    membership on top of its role, so a set grants a capability without a new
    role; a grant attaches one for a time. The one reading
    of that rule on this side of the database; the access context, "who in
    this workspace holds X" and the screen's own list all ask it.
    ``granted_keys`` is required, never defaulted: a caller that forgot the
    grants would answer a different question.

    A membership holding any role holds ``member``'s scopes too:
    "Nhân viên" is implied, never picked. Its scopes are read from the
    catalogue row like any role's. No role, nothing implied: a membership
    holding only a permission set, or nothing, gets no more than it holds."""
    if role_keys:
        role_keys = role_keys | {MEMBER_ROLE}
    standing = await _catalogue_scopes(session, role_keys, permission_set_keys)
    granted = await _catalogue_scopes(session, frozenset(), granted_keys - permission_set_keys)
    return HeldScopes(scopes=standing | granted, delegated=granted - standing)


async def _access_in(
    session: AsyncSession,
    user_clause: sa.ColumnElement[bool],
    tenant_id: UUID,
    workspace_id: UUID,
    at: datetime,
    ceiling: frozenset[str] | None = None,
) -> MembershipAccess | None:
    """The access a membership matching ``user_clause`` holds in one workspace.

    Shared by the sign-in path and the linked-chat path, so tenant status,
    entitlement and the record roll-up are read one way for both. The caller
    has already bound the transaction's settings. With a ``ceiling`` the scopes
    are cut to it and no role is carried: a role can stand in for scopes
    (``platform_admin`` passes every scope check), so a context limited to a
    ceiling must not hold one.
    """
    # Membership and the tenant's status in one round-trip. A locked
    # tenant is frozen: even a valid member is denied an AccessContext, so
    # the Platform Operator's lock (ADR-002) actually bites instead of
    # only setting a column. Joining `tenants` here reads its status
    # alongside the membership rather than paying a second query for a
    # column keyed on the same tenant.
    membership_row = (
        await session.execute(
            sa.select(
                tables.memberships.c.user_id,
                tables.memberships.c.role_keys,
                tables.memberships.c.permission_set_keys,
                tables.memberships.c.clearance,
                tables.tenants.c.status.label("tenant_status"),
                tables.tenants.c.record_visibility,
                tables.tenants.c.max_autonomy_level,
            )
            .select_from(
                tables.memberships.join(
                    tables.tenants, tables.tenants.c.id == tables.memberships.c.tenant_id
                )
            )
            .where(
                user_clause,
                tables.memberships.c.tenant_id == tenant_id,
                tables.memberships.c.workspace_id == workspace_id,
                in_open_workspace(),
            )
        )
    ).first()
    # Fail closed: no membership, an archived workspace (or one that cannot be
    # read), or a tenant that is not active, denies —
    # an unreadable/absent status is not "active" and denies too.
    if membership_row is None or membership_row.tenant_status != "active":
        return None

    role_keys = frozenset(membership_row.role_keys)
    granted = await granted_set_keys(
        session, tenant_id, workspace_id, at, user_id=membership_row.user_id
    )
    held = await effective_scopes(
        session,
        role_keys,
        frozenset(membership_row.permission_set_keys),
        granted.get(membership_row.user_id, frozenset()),
    )
    scopes = set(held.scopes)
    if ceiling is not None:
        # Narrowed BEFORE anything below reads them, so the roll-up's
        # "sees everything" cannot be granted by a scope or role the
        # ceiling took away.
        scopes &= ceiling
        role_keys = frozenset()

    entitlement_row = (
        await session.execute(
            sa.select(
                tables.entitlements.c.plan_id,
                tables.entitlements.c.feature_overrides,
                tables.plans.c.features,
            )
            .select_from(
                tables.entitlements.join(
                    tables.plans,
                    tables.entitlements.c.plan_id == tables.plans.c.plan_id,
                )
            )
            .where(tables.entitlements.c.tenant_id == tenant_id)
        )
    ).first()
    if entitlement_row is None:
        return None  # tenant without a plan: fail closed

    feature_flags = frozenset(entitlement_row.features) | frozenset(
        entitlement_row.feature_overrides
    )

    # Record-visibility roll-up (ADR-003): in a restricted tenant a caller
    # without the sees-everything scope is limited to the records owned by
    # their subtree (self + reports). None means no limit — an open tenant
    # or leadership. Computed once here and carried on the context so read
    # paths filter on it rather than re-walking the tree per query.
    #
    # "Sees everything" mirrors the authorization port, not just the literal
    # scope: a platform admin bypasses every scope check (authorization.py),
    # so it must bypass the roll-up too — otherwise an admin in a restricted
    # tenant is narrowed to its own (usually empty) subtree and sees nothing.
    sees_everything = RECORDS_ALL_READ in scopes or PLATFORM_ADMIN_ROLE in role_keys
    visible_owners: frozenset[UUID] | None = None
    if membership_row.record_visibility == "restricted" and not sees_everything:
        subtree = await session.execute(
            SUBTREE_QUERY,
            {
                "tenant": str(tenant_id),
                "ws": str(workspace_id),
                "root": str(membership_row.user_id),
            },
        )
        visible_owners = frozenset(row.user_id for row in subtree)

    return MembershipAccess(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        principal_id=membership_row.user_id,
        roles=role_keys,
        scopes=frozenset(scopes),
        groups=frozenset(),
        clearance=membership_row.clearance,
        plan_id=entitlement_row.plan_id,
        feature_flags=feature_flags,
        record_visibility=membership_row.record_visibility,
        visible_owners=visible_owners,
        max_autonomy_level=membership_row.max_autonomy_level,
        # Cut to the ceiling with the rest: a delegated scope the ceiling took
        # away is not held at all.
        delegated_scopes=held.delegated & frozenset(scopes),
    )


@dataclass(frozen=True)
class SqlMembershipLookup:
    """Implements ``MembershipLookupPort``.

    ``clock`` is when grants are read: the wall clock in
    every process, a fixed one where a test travels in time."""

    session_factory: async_sessionmaker[AsyncSession]
    clock: UtcClock = field(default_factory=SystemClock)

    async def find_access(
        self,
        subject: str,
        issuer: str,
        tenant_id: UUID,
        workspace_id: UUID,
    ) -> MembershipAccess | None:
        async with self.session_factory() as session, session.begin():
            await session.execute(_SET_LOOKUP_CONTEXT, {"tenant_id": str(tenant_id)})

            # The verified identity resolves to a platform user either directly
            # (dev tokens store the subject on users.subject) or via an external
            # identity mapping (Keycloak sub -> platform user).
            candidate_users = (
                sa.select(tables.users.c.id)
                .where(tables.users.c.subject == subject)
                .union(
                    sa.select(tables.external_identities.c.user_id).where(
                        tables.external_identities.c.issuer == issuer,
                        tables.external_identities.c.subject == subject,
                    )
                )
            )

            # A service account signs in nowhere: not by its own subject, and
            # not through an identity someone mapped to it.
            service_accounts = sa.select(tables.users.c.id).where(
                tables.users.c.subject.startswith(SERVICE_SUBJECT_PREFIX, autoescape=True)
            )
            return await _access_in(
                session,
                sa.and_(
                    tables.memberships.c.user_id.in_(candidate_users),
                    tables.memberships.c.user_id.not_in(service_accounts),
                ),
                tenant_id,
                workspace_id,
                self.clock.now(),
            )

    async def find_member_access(
        self, user_id: UUID, tenant_id: UUID, workspace_id: UUID
    ) -> MembershipAccess | None:
        """The access a member holds in one workspace, by user id, as
        `find_access` builds it at sign-in: roles, scopes, clearance and the
        record roll-up. Implements `approval_deciders.MemberAccessPort`: a
        guard judging whether a colleague could decide an approval is asked with the access that
        colleague would decide with.

        ``user_id`` must come from a verified source (a membership listing of
        the same tenant), never from a request body alone: the caller passes
        only members ``holding`` named. None for no membership, a locked
        tenant or one without a plan, and a service account, which signs in
        nowhere and so decides nothing.
        """
        async with self.session_factory() as session, session.begin():
            await session.execute(_SET_LOOKUP_CONTEXT, {"tenant_id": str(tenant_id)})
            service_accounts = sa.select(tables.users.c.id).where(
                tables.users.c.subject.startswith(SERVICE_SUBJECT_PREFIX, autoescape=True)
            )
            return await _access_in(
                session,
                sa.and_(
                    tables.memberships.c.user_id == user_id,
                    tables.memberships.c.user_id.not_in(service_accounts),
                ),
                tenant_id,
                workspace_id,
                self.clock.now(),
            )

    async def find_service_access(
        self,
        subject: str,
        tenant_id: UUID,
        workspace_id: UUID,
        ceiling: frozenset[str],
    ) -> MembershipAccess | None:
        """The access a service account holds in one workspace, cut to ``ceiling``.

        A service account (a context's digital worker acting on its own, such
        as a mailbox lane) is a platform user with a membership like anyone's,
        so who it is and what it may do are read the way sign-in reads them:
        the membership, the tenant's status and plan, `effective_scopes`. It
        signs in nowhere, so it is found by its own ``subject`` only, never
        through an external identity. As for a linked chat, the scopes never
        exceed the caller's ``ceiling`` and no role is carried, so a role added
        to the account by hand (``platform_admin`` passes every check) cannot
        widen what the caller does with it.

        None when the account has no membership in that workspace, or the
        tenant is locked or has no plan.
        """
        async with self.session_factory() as session, session.begin():
            await session.execute(_SET_LOOKUP_CONTEXT, {"tenant_id": str(tenant_id)})
            return await _access_in(
                session,
                tables.memberships.c.user_id.in_(
                    sa.select(tables.users.c.id).where(tables.users.c.subject == subject)
                ),
                tenant_id,
                workspace_id,
                self.clock.now(),
                ceiling,
            )

    async def find_linked_access(
        self,
        user_id: UUID,
        tenant_id: UUID,
        workspace_id: UUID,
        ceiling: frozenset[str],
    ) -> MembershipAccess | None:
        """The access a member holds, resolved by ``user_id``, cut to ``ceiling``.

        Keyed by ``user_id`` — a person the caller resolved server-side, never
        a verified token's ``issuer``/``subject``, which is ``find_access``'s.
        The transaction binds ``app.principal_id`` to that user, the setting the
        baseline's ``memberships_self_select`` answers "my memberships" with, and
        ``app.tenant_id`` to the tenant the person's own membership or choice
        named, so the tenant row and its entitlement are readable. Both with
        ``is_local`` true, so a pooled connection carries neither onward.

        None — refused — when the membership is gone, the tenant is locked or
        has no plan, exactly as for sign-in. Scopes are the membership's
        effective scopes intersected with ``ceiling``, and no role is carried.
        """
        async with self.session_factory() as session, session.begin():
            await session.execute(
                _SET_LINKED_CONTEXT, {"principal_id": str(user_id), "tenant_id": str(tenant_id)}
            )
            return await _access_in(
                session,
                tables.memberships.c.user_id == user_id,
                tenant_id,
                workspace_id,
                self.clock.now(),
                ceiling,
            )
