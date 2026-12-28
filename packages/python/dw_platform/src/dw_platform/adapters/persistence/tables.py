"""SQLAlchemy Core table definitions for the platform schema.

Imperative (non-ORM) mapping keeps the domain free of SQLAlchemy; repositories
translate rows <-> domain objects explicitly. Mirrors the Alembic migration —
change both together.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

from dw_kernel.naming import NAMING_CONVENTION

metadata = sa.MetaData(schema="platform", naming_convention=NAMING_CONVENTION)

tenants = sa.Table(
    "tenants",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("slug", sa.Text, nullable=False, unique=True),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False, server_default="active"),
    sa.Column("record_visibility", sa.Text, nullable=False, server_default="open"),
    # Migration 0006. The ceiling this tenant holds its workers under; see
    # `dw_kernel.autonomy`. A CHECK constraint in the database rejects any other value.
    sa.Column("max_autonomy_level", sa.Text, nullable=False, server_default="A4"),
    sa.Column("timezone", sa.Text, nullable=True),
    sa.Column("locale", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

workspaces = sa.Table(
    "workspaces",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("slug", sa.Text, nullable=False),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("archived_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.UniqueConstraint("tenant_id", "slug", name="uq_workspaces_tenant_slug"),
)

users = sa.Table(
    "users",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("subject", sa.Text, nullable=False, unique=True),
    sa.Column("email", sa.Text, nullable=True, unique=True),
    sa.Column("display_name", sa.Text, nullable=False),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

roles = sa.Table(
    "roles",
    metadata,
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("scopes", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    # Whether an admin's role picker offers it (93533350e5b9); what a
    # membership may hold is not this column's question.
    sa.Column("assignable", sa.Boolean, nullable=False, server_default=sa.true()),
)

# Additive scope bundles (ADR-001 Phase 3): a versioned catalog, like roles, that
# an admin attaches to a membership on top of its role. Global config, no RLS.
permission_sets = sa.Table(
    "permission_sets",
    metadata,
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("scopes", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
)

# Maps a verified (issuer, subject) — e.g. a Keycloak sub or a dev token subject —
# to a platform user. Identity plane (like users): not tenant-scoped, no RLS.
# One platform user may have several external identities (dev + Keycloak).
external_identities = sa.Table(
    "external_identities",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
    sa.Column("issuer", sa.Text, nullable=False),
    sa.Column("subject", sa.Text, nullable=False),
    sa.Column("provider", sa.Text, nullable=False, server_default="oidc"),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.UniqueConstraint("issuer", "subject", name="uq_external_identities_issuer_subject"),
)

plans = sa.Table(
    "plans",
    metadata,
    sa.Column("plan_id", sa.Text, primary_key=True),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("features", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("quotas", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
)

memberships = sa.Table(
    "memberships",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
    sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
    sa.Column("role_keys", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("permission_set_keys", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    sa.Column("clearance", sa.Text, nullable=False, server_default="internal"),
    sa.Column("department", sa.Text, nullable=False, server_default="general"),
    sa.Column(
        "manager_user_id",
        UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    ),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.UniqueConstraint("tenant_id", "workspace_id", "user_id", name="uq_memberships_scope_user"),
)

entitlements = sa.Table(
    "entitlements",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column(
        "tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False, unique=True
    ),
    sa.Column("plan_id", sa.Text, sa.ForeignKey("plans.plan_id"), nullable=False),
    sa.Column("feature_overrides", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
)

approval_requests = sa.Table(
    "approval_requests",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), nullable=False),
    sa.Column("approval_type", sa.Text, nullable=False),
    sa.Column("requested_by", UUID(as_uuid=True), nullable=False),
    sa.Column("reason", sa.Text, nullable=False, server_default=""),
    sa.Column("payload", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("run_id", UUID(as_uuid=True), nullable=True),
    sa.Column("status", sa.Text, nullable=False, server_default="pending"),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("decided_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("version", sa.Integer, nullable=False, server_default="1"),
    # Its shape is checked by `ck_approval_requests_required_scope` (36dabf47619c).
    sa.Column("required_scope", sa.Text, nullable=True),
    # Whose turn it is (9852f730859e): never the requester
    # (`ck_approval_requests_nominee_not_requester`); SET NULL with its user.
    sa.Column(
        "nominee_id",
        UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    ),
)

approval_decisions = sa.Table(
    "approval_decisions",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column(
        "request_id", UUID(as_uuid=True), sa.ForeignKey("approval_requests.id"), nullable=False
    ),
    sa.Column("tenant_id", UUID(as_uuid=True), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), nullable=False),
    sa.Column("decided_by", UUID(as_uuid=True), nullable=False),
    sa.Column("outcome", sa.Text, nullable=False),
    sa.Column("comment", sa.Text, nullable=False, server_default=""),
    sa.Column("decided_at", sa.TIMESTAMP(timezone=True), nullable=False),
    # Where the decision came from (CHECK, migration e399be8c0a2d): `web`; `zalo`
    # only on a row decided before the chat channel was removed.
    sa.Column("channel", sa.Text, nullable=False, server_default="web"),
    # What the decision's run resumes with.
    sa.Column("resume_input", JSONB(none_as_null=True), nullable=True),
)

audit_events = sa.Table(
    "audit_events",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), nullable=False),
    sa.Column("actor_id", UUID(as_uuid=True), nullable=False),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("resource_type", sa.Text, nullable=False),
    sa.Column("resource_id", sa.Text, nullable=False),
    sa.Column("run_id", UUID(as_uuid=True), nullable=True),
    sa.Column("policy_decision", sa.Text, nullable=True),
    sa.Column("trace_id", sa.Text, nullable=True),
    sa.Column("details", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("occurred_at", sa.TIMESTAMP(timezone=True), nullable=False),
)

outbox_events = sa.Table(
    "outbox_events",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), nullable=False),
    sa.Column("event_type", sa.Text, nullable=False),
    sa.Column("schema_version", sa.Text, nullable=False),
    sa.Column("aggregate_id", UUID(as_uuid=True), nullable=False),
    sa.Column("payload", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("correlation_id", UUID(as_uuid=True), nullable=True),
    sa.Column("causation_id", UUID(as_uuid=True), nullable=True),
    sa.Column("actor_id", UUID(as_uuid=True), nullable=True),
    sa.Column("occurred_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("processed_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("last_error", sa.Text, nullable=True),
    # When a failed event may be claimed again (`8607c7876b2e`).
    sa.Column("next_attempt_at", sa.TIMESTAMP(timezone=True), nullable=True),
)

# Replay cache for mutating HTTP requests that carry an `Idempotency-Key`
# header. The primary key is (tenant_id, idempotency_key), so the key string is
# the client's to choose within its own tenant and two tenants never collide —
# and inserting the row is itself the mutual exclusion between two concurrent
# requests presenting the same key.
idempotency_keys = sa.Table(
    "idempotency_keys",
    metadata,
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), primary_key=True),
    sa.Column("idempotency_key", sa.Text, primary_key=True),
    sa.Column("workspace_id", UUID(as_uuid=True), nullable=False),
    sa.Column("request_method", sa.Text, nullable=False),
    sa.Column("request_path", sa.Text, nullable=False),
    sa.Column("body_hash", sa.Text, nullable=False),
    # Both NULL while the first request is in flight; both set when it returned.
    sa.Column("response_status", sa.Integer, nullable=True),
    sa.Column("response_body", JSONB, nullable=True),
    sa.Column(
        "created_at",
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
    sa.Column("completed_at", sa.TIMESTAMP(timezone=True), nullable=True),
)

# Platform Operator allowlist: who may provision tenants (ADR-002). Global —
# no tenant_id, no RLS. Deliberately outside the tenant plane.
platform_operators = sa.Table(
    "platform_operators",
    metadata,
    sa.Column("user_id", UUID(as_uuid=True), primary_key=True),
    sa.Column("note", sa.Text, nullable=True),
    sa.Column("created_by", UUID(as_uuid=True), nullable=True),
    sa.Column(
        "created_at",
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
)

# The one-time setup code that makes the first Platform Operator. Identity plane like
# `platform_operators`: one row at most,
# written by the migrator, locked and deleted by the provisioner's claim.
setup_code = sa.Table(
    "setup_code",
    metadata,
    sa.Column("id", sa.SmallInteger, primary_key=True, server_default=sa.text("1")),
    sa.Column("code_hash", sa.Text, nullable=False),
    sa.Column(
        "created_at",
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
)

# The company this deployment serves: one
# row at most, read by every process at startup, set by the provisioner.
served_workspace = sa.Table(
    "served_workspace",
    metadata,
    sa.Column("id", sa.SmallInteger, primary_key=True, server_default=sa.text("1")),
    sa.Column("tenant_id", UUID(as_uuid=True), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), nullable=False),
    sa.Column("set_by", UUID(as_uuid=True), nullable=True),
    sa.Column(
        "set_at",
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
)

# Audit trail for provisioning actions. Global (a "create tenant" has no tenant
# to belong to yet), so it is separate from tenant-scoped audit_events.
provisioning_audit = sa.Table(
    "provisioning_audit",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("actor_id", UUID(as_uuid=True), nullable=False),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("target_type", sa.Text, nullable=False),
    sa.Column("target_id", sa.Text, nullable=True),
    sa.Column("details", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column(
        "occurred_at",
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
)

# The handoff between the provisioner (files the request) and the worker's
# offboarding lane (exports + purges as dw_app, reports back). Migration
# 5d9d89ffc716.
tenant_offboarding_requests = sa.Table(
    "tenant_offboarding_requests",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("status", sa.Text, nullable=False, server_default="requested"),
    sa.Column("requested_by", UUID(as_uuid=True), nullable=False),
    sa.Column(
        "requested_at",
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
    sa.Column("export_key", sa.Text, nullable=True),
    sa.Column("error", sa.Text, nullable=True),
    sa.Column(
        "updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

policy_overrides = sa.Table(
    "policy_overrides",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("policy_id", sa.Text, nullable=False),
    sa.Column("content", JSONB, nullable=False),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

# A tenant's own versions of a context's rules, proposed and decided (moved from `sales` by the ADR
# 0013 lift, rows kept). Narrowed by
# tenant only: a version applies to the whole tenant.
rule_versions = sa.Table(
    "rule_versions",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
    sa.Column("key", sa.Text, nullable=False),
    sa.Column("version", sa.Text, nullable=False),
    sa.Column("document", JSONB, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("proposed_by", UUID(as_uuid=True), nullable=False),
    sa.Column("proposed_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("decided_by", UUID(as_uuid=True)),
    sa.Column("decided_at", sa.TIMESTAMP(timezone=True)),
    sa.Column("comment", sa.Text),
    # The approval the proposal waits on, of the same tenant and workspace
    # (`fk_rule_versions_approval_requests`); null when applied directly.
    sa.Column("approval_id", UUID(as_uuid=True)),
    sa.Column("applied_directly", sa.Boolean, nullable=False, server_default=sa.false()),
    # Decided by its replay, not an approval (8ddfa7cd7329).
    sa.Column("awaits_replay", sa.Boolean, nullable=False, server_default=sa.false()),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

# Separation of duties (migrations b9862fa13a80, 6b26771e549d). The rules are a
# platform catalogue the application reads; the membership trigger enforces
# them. A waiver is one tenant's recorded decision to lift a waivable rule.
sod_rules = sa.Table(
    "sod_rules",
    metadata,
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("description", sa.Text, nullable=False),
    sa.Column("left_scopes", JSONB, nullable=False),
    sa.Column("right_scopes", JSONB, nullable=False),
    sa.Column("waivable", sa.Boolean, nullable=False, server_default=sa.text("false")),
)

sod_waivers = sa.Table(
    "sod_waivers",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("rule_key", sa.Text, sa.ForeignKey("sod_rules.key"), nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("granted_by", UUID(as_uuid=True), nullable=False),
    sa.Column(
        "granted_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("revoked_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("revoked_by", UUID(as_uuid=True), nullable=True),
    sa.Column("revoke_reason", sa.Text, nullable=True),
    # A second holder of the waiver scope (f381f1694395); until then it lifts nothing.
    sa.Column("confirmed_by", UUID(as_uuid=True), nullable=True),
    sa.Column("confirmed_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("confirm_reason", sa.Text, nullable=True),
)

# A permission set given to a member for a time while someone is away. Read by date where scopes
# resolve
# (`membership_lookup.granted_set_keys`); changed once, by revoking.
membership_grants = sa.Table(
    "membership_grants",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
    sa.Column("user_id", UUID(as_uuid=True), nullable=False),
    sa.Column("permission_set_key", sa.Text, sa.ForeignKey("permission_sets.key"), nullable=False),
    sa.Column("valid_from", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("valid_until", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("on_behalf_of", UUID(as_uuid=True), nullable=True),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("granted_by", UUID(as_uuid=True), nullable=False),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("revoked_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("revoked_by", UUID(as_uuid=True), nullable=True),
)

# One person's in-app inbox. RLS narrows reads and
# updates to rows addressed to the bound principal.
notifications = sa.Table(
    "notifications",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
    sa.Column("recipient_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
    sa.Column("source_key", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("body", sa.Text, nullable=False, server_default=sa.text("''")),
    sa.Column("link", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("read_at", sa.TIMESTAMP(timezone=True), nullable=True),
)

# A device a member turned pushes on from, in one workspace.
# Rows are created only by `platform.save_push_subscription`; the application
# reads and deletes a person's own.
push_subscriptions = sa.Table(
    "push_subscriptions",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
    sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
    sa.Column("endpoint", sa.Text, nullable=False),
    sa.Column("p256dh", sa.Text, nullable=False),
    sa.Column("auth", sa.Text, nullable=False),
    sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
)

# A person's choice of which kinds of notice push, per workspace. No row: on.
notification_preferences = sa.Table(
    "notification_preferences",
    metadata,
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), primary_key=True),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), primary_key=True),
    sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("kind", sa.Text, primary_key=True),
    sa.Column("push", sa.Boolean, nullable=False),
    sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
)

# A person's daily quiet time for pushes, per workspace (same migration).
notification_quiet_hours = sa.Table(
    "notification_quiet_hours",
    metadata,
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), primary_key=True),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), primary_key=True),
    sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("starts", sa.Time, nullable=False),
    sa.Column("ends", sa.Time, nullable=False),
    sa.Column("time_zone", sa.Text, nullable=False),
    sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
)

# The signature a person's mail ends with when a DW sends it from their
# mailbox, per workspace. No row:
# none.
mail_signatures = sa.Table(
    "mail_signatures",
    metadata,
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), primary_key=True),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), primary_key=True),
    sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("signature", sa.Text, nullable=False),
    sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
)

# A notification on its way out to a person's devices, `web_push` (migrations
# 5a25154e0296 and 19a366484422, ADR 0006-provider-neutral-channel-delivery-outbox).
# Rows are created only by `platform.deliver_notification`; the application
# updates the delivery's own state and nothing else.
channel_deliveries = sa.Table(
    "channel_deliveries",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
    sa.Column("recipient_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
    sa.Column("channel", sa.Text, nullable=False),
    sa.Column("source_key", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("link", sa.Text, nullable=True),
    sa.Column("status", sa.Text, nullable=False, server_default="pending"),
    sa.Column("attempts", sa.Integer, nullable=False, server_default=sa.text("0")),
    sa.Column(
        "next_attempt_at",
        sa.TIMESTAMP(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
    sa.Column("external_message_id", sa.Text, nullable=True),
    sa.Column("last_error", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

# Who may be assigned a support grant (migration af8ee878b4ab, ADR 0024).
# Identity plane like `platform_operators`: no tenant, written by the provisioner.
support_staff = sa.Table(
    "support_staff",
    metadata,
    sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("note", sa.Text, nullable=True),
    sa.Column("added_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    sa.Column(
        "added_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

# A customer-granted support access. The status and
# step columns move only forward, by `platform.guard_support_grant()`; `code`
# is assigned by that trigger.
support_grants = sa.Table(
    "support_grants",
    metadata,
    sa.Column("id", UUID(as_uuid=True), primary_key=True),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), nullable=False),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
    sa.Column("resource_type", sa.Text, nullable=False),
    sa.Column("resource_id", UUID(as_uuid=True), nullable=True),
    sa.Column("resource_label", sa.Text, nullable=False),
    sa.Column("scope_set_key", sa.Text, nullable=False),
    sa.Column("scope_set_label", sa.Text, nullable=False),
    sa.Column("scopes", ARRAY(sa.Text), nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("duration_hours", sa.Integer, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("requested_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    sa.Column(
        "requested_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("granted_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    sa.Column("granted_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("rejected_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    sa.Column("rejected_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("reject_reason", sa.Text, nullable=True),
    sa.Column("staff_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    sa.Column("assigned_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    sa.Column("activated_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("revoked_by", UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    sa.Column("revoked_at", sa.TIMESTAMP(timezone=True), nullable=True),
)

# What the `mail_folder_watch` lane knows of each person's mail folder, narrowed by tenant and
# workspace.
mail_folder_watch = sa.Table(
    "mail_folder_watch",
    metadata,
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), primary_key=True),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), primary_key=True),
    sa.Column("folder", sa.Text, primary_key=True),
    sa.Column("first_seen_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("last_file_at", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("quiet_since", sa.TIMESTAMP(timezone=True), nullable=True),
    sa.Column("told_at", sa.TIMESTAMP(timezone=True), nullable=True),
    # Whether the person's outbound folder is connected (597d29cfbcec); NULL where the worker has
    # no outbox share.
    sa.Column("outbox_connected", sa.Boolean, nullable=True),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

# Who the `approval_followups` lane told of a pending approval, and when: append-only, narrowed by
# tenant
# and workspace.
approval_notices = sa.Table(
    "approval_notices",
    metadata,
    sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id"), primary_key=True),
    sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id"), nullable=False),
    sa.Column(
        "approval_id",
        UUID(as_uuid=True),
        sa.ForeignKey("approval_requests.id"),
        primary_key=True,
    ),
    sa.Column("stage", sa.Text, primary_key=True),
    sa.Column("recipient_id", UUID(as_uuid=True), sa.ForeignKey("users.id"), primary_key=True),
    sa.Column("told_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column(
        "created_at", sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

# Tables whose rows belong to exactly one tenant → RLS enabled + forced.
TENANT_SCOPED_TABLES = (
    "workspaces",
    "memberships",
    "entitlements",
    "approval_requests",
    "approval_decisions",
    "audit_events",
    "outbox_events",
    "idempotency_keys",
)
