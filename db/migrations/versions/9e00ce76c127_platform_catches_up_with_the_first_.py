"""platform catches up with the first product

Revision ID: 9e00ce76c127
Revises: 317c07929725
Create Date: 2026-12-28 10:00:00.000000+00:00

The first product built on this platform kept improving the platform's own
schemas (`platform`, `knowledge`, `memory`) in its own migrations, mixed with
its business tables. This is the platform half of those revisions as one step,
read from the catalog of a database at each head and not retyped, so a
deployment of this repository lands on the same shape without the product's
tables, roles or rules.

What it adds:

- **Decisions that resume a run by themselves**: `approval_decisions.resume_input`,
  `worker_runs.resume_*`, `decided_runs_due()`, `settle_abandoned_runs()`.
- **Approvals somebody follows up**: `approval_notices`,
  `approval_requests.nominee_id`, `approval_followup_scopes()`.
- **Web push**: `push_subscriptions`, `channel_deliveries` (channel `web_push`
  only), what each person wants (`notification_preferences`, `notification_quiet_hours`).
- **A permission set held for a while**, at most 90 days: `membership_grants`,
  counted by the separation-of-duties guard.
- **A tenant's rule versions** (`rule_versions`) and the measured quality of each
  model step (`model_step_measurements`). Their `key` and `step` are checked for
  shape here; a context that wants its own list adds a CHECK in its migration.
- **First setup and one served workspace**: `setup_code`, `served_workspace`.
- **Mail**: `mail_signatures`, `mail_folder_watch`.
- `ensure_time_partitions()` reads the parent's own policy and privileges, and
  takes `schema.table`. A context with a partitioned table replaces the function
  with its table added to the array.

What it removes: `feedback` and `feedback_attachments`, whose screens the
product deleted. The downgrade recreates the tables, not their rows.
"""

# ruff: noqa: E501 (the DDL as PostgreSQL prints it)
from __future__ import annotations

from alembic import op

revision = "9e00ce76c127"
down_revision = "317c07929725"
branch_labels = None
depends_on = None

# key -> the scopes the role holds after this revision, and held before it.
_ROLE_SCOPES: dict[str, tuple[str, str]] = {
    "member": (
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "memory.read", "runs.read"]',
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "knowledge.write", "memory.read", "runs.read"]',
    ),
    "approver": (
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "memory.read", "runs.read", "approvals.pending", "approvals.decide", "memory.review"]',
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "knowledge.write", "memory.read", "runs.read", "approvals.pending",'
        ' "approvals.decide"]',
    ),
    "manager": (
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "memory.read", "runs.read", "approvals.pending", "approvals.decide", "memory.review"]',
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "knowledge.write", "memory.read", "runs.read", "approvals.pending",'
        ' "approvals.decide"]',
    ),
    "director": (
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "memory.read", "runs.read", "approvals.pending", "approvals.decide", "memory.review"]',
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "knowledge.write", "memory.read", "runs.read", "approvals.pending",'
        ' "approvals.decide", "audit.events"]',
    ),
    "executive": (
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "memory.read", "runs.read"]',
        '["approvals.read", "directory.read", "integrations.read", "knowledge.read",'
        ' "memory.read", "runs.read", "audit.events"]',
    ),
    "platform_admin": (
        '["platform.admin", "knowledge.publish_global"]',
        '["platform.admin"]',
    ),
    "org_admin": (
        '["directory.read", "platform.members.read", "platform.members.write",'
        ' "platform.workspaces.write", "platform.roles.read", "platform.tenant.settings.write",'
        ' "platform.sod_waivers.write", "support.request",'
        ' "knowledge.write", "audit.events"]',
        '["directory.read", "feedback.inbox", "platform.members.read",'
        ' "platform.members.write", "platform.workspaces.write", "platform.roles.read",'
        ' "platform.tenant.settings.write", "platform.sod_waivers.write", "support.request"]',
    ),
}

_SEED_UP: tuple[str, ...] = (
    "INSERT INTO platform.plans (plan_id, name, features, quotas) VALUES ('unlimited',"
    " 'Không giới hạn', '[\"knowledge_search\", \"audit_export\"]', '{}')"
    " ON CONFLICT DO NOTHING",
    "UPDATE platform.permission_sets SET scopes ="
    ' \'["approvals.decide", "approvals.pending", "memory.review"]\''
    " WHERE key = 'approver_boost'",
)

_SEED_DOWN: tuple[str, ...] = (
    "UPDATE platform.permission_sets SET scopes ="
    " '[\"approvals.decide\", \"approvals.pending\"]' WHERE key = 'approver_boost'",
    "DELETE FROM platform.plans WHERE plan_id = 'unlimited'",
)

_UPGRADE: tuple[str, ...] = (
    r"""
DROP TABLE platform.feedback_attachments
""",
    r"""
DROP TABLE platform.feedback
""",
    r"""
DROP POLICY tenant_isolation_notifications_select ON platform.notifications
""",
    r"""
DROP FUNCTION platform.deliver_notification(p_workspace_id uuid, p_recipients uuid[], p_source_key text, p_title text, p_body text, p_link text)
""",
    r"""
ALTER TABLE knowledge.ingest_jobs ADD COLUMN publish_global_checked boolean DEFAULT false NOT NULL
""",
    r"""
ALTER TABLE platform.approval_decisions ADD COLUMN resume_input jsonb
""",
    r"""
ALTER TABLE platform.approval_requests ADD COLUMN nominee_id uuid
""",
    r"""
ALTER TABLE platform.outbox_events ADD COLUMN next_attempt_at timestamp with time zone
""",
    r"""
ALTER TABLE platform.roles ADD COLUMN assignable boolean DEFAULT true NOT NULL
""",
    r"""
ALTER TABLE platform.worker_runs ADD COLUMN model_profile text
""",
    r"""
ALTER TABLE platform.worker_runs ADD COLUMN resume_attempts integer DEFAULT 0 NOT NULL
""",
    r"""
ALTER TABLE platform.worker_runs ADD COLUMN resume_after timestamp with time zone
""",
    r"""
ALTER TABLE knowledge.documents ADD CONSTRAINT ck_documents_classification CHECK ((classification = ANY (ARRAY['internal'::text, 'confidential'::text, 'restricted'::text])))
""",
    r"""
ALTER TABLE knowledge.evidence ADD CONSTRAINT ck_evidence_classification CHECK ((classification = ANY (ARRAY['internal'::text, 'confidential'::text, 'restricted'::text])))
""",
    r"""
ALTER TABLE knowledge.ingest_jobs ADD CONSTRAINT ck_ingest_jobs_classification CHECK ((classification = ANY (ARRAY['internal'::text, 'confidential'::text, 'restricted'::text])))
""",
    r"""
ALTER TABLE platform.approval_decisions ADD CONSTRAINT ck_approval_decisions_resume_input CHECK (((resume_input IS NULL) OR (jsonb_typeof(resume_input) = 'object'::text)))
""",
    r"""
ALTER TABLE platform.approval_requests ADD CONSTRAINT ck_approval_requests_memory_review_stamped CHECK (((approval_type <> 'memory.review'::text) OR (COALESCE(required_scope, ''::text) = 'memory.review'::text)))
""",
    r"""
ALTER TABLE platform.approval_requests ADD CONSTRAINT ck_approval_requests_nominee_not_requester CHECK (((nominee_id IS NULL) OR (nominee_id <> requested_by)))
""",
    r"""
ALTER TABLE platform.worker_runs ADD CONSTRAINT ck_worker_runs_model_profile CHECK ((btrim(model_profile) <> ''::text))
""",
    r"""
ALTER TABLE platform.worker_runs ADD CONSTRAINT ck_worker_runs_resume_attempts CHECK ((resume_attempts >= 0))
""",
    r"""
CREATE OR REPLACE FUNCTION platform._ensure_one_partition(parent text, month date) RETURNS text
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
DECLARE
    -- `schema.table`; a bare name is the platform table it has always meant.
    nsp text := CASE WHEN strpos(parent, '.') > 0 THEN split_part(parent, '.', 1)
                     ELSE 'platform' END;
    rel text := CASE WHEN strpos(parent, '.') > 0 THEN split_part(parent, '.', 2)
                     ELSE parent END;
    parent_oid oid;
    part text := rel || '_' || to_char(month, 'YYYY_MM');
    fallback text := rel || '_default';
    stamp text;
    next_month date := (month + interval '1 month')::date;
    using_expr text;
    check_expr text;
    stranded boolean;
BEGIN
    parent_oid := to_regclass(format('%I.%I', nsp, rel));
    IF parent_oid IS NULL THEN
        RAISE EXCEPTION '%.% does not exist', nsp, rel;
    END IF;
    IF to_regclass(format('%I.%I', nsp, part)) IS NOT NULL THEN
        RETURN NULL;
    END IF;
    SELECT a.attname INTO stamp
    FROM pg_partitioned_table p
    JOIN pg_attribute a ON a.attrelid = p.partrelid AND a.attnum = p.partattrs[0]
    WHERE p.partrelid = parent_oid;
    IF stamp IS NULL THEN
        RAISE EXCEPTION '%.% is not range-partitioned', nsp, rel;
    END IF;
    -- The partition is policed exactly as its parent is: the parent's own
    -- policy, read from the catalog. A predicate written here was a second
    -- copy, and wrong for the first parent that narrows by workspace too.
    SELECT pg_get_expr(pol.polqual, pol.polrelid), pg_get_expr(pol.polwithcheck, pol.polrelid)
    INTO using_expr, check_expr
    FROM pg_policy pol
    WHERE pol.polrelid = parent_oid AND pol.polname = 'tenant_isolation_' || rel;
    IF using_expr IS NULL THEN
        RAISE EXCEPTION '%.% has no policy tenant_isolation_% to give its partition',
            nsp, rel, rel;
    END IF;

    EXECUTE format(
        'SELECT EXISTS (SELECT 1 FROM %I.%I WHERE %I >= %L AND %I < %L)',
        nsp, fallback, stamp, month, stamp, next_month
    ) INTO stranded;
    IF stranded THEN
        EXECUTE format('ALTER TABLE %I.%I DETACH PARTITION %I.%I', nsp, rel, nsp, fallback);
    END IF;

    EXECUTE format(
        'CREATE TABLE %I.%I PARTITION OF %I.%I FOR VALUES FROM (%L) TO (%L)',
        nsp, part, nsp, rel, month, next_month
    );
    -- Postgres does not inherit row security to a partition created later, and
    -- a partition addressed by name uses its own settings. FORCE as well:
    -- without it the owner reads straight past the policy, and the owner is
    -- exactly who runs this.
    EXECUTE format('ALTER TABLE %I.%I ENABLE ROW LEVEL SECURITY', nsp, part);
    EXECUTE format('ALTER TABLE %I.%I FORCE ROW LEVEL SECURITY', nsp, part);
    EXECUTE format(
        'CREATE POLICY %I ON %I.%I USING (%s) WITH CHECK (%s)',
        'tenant_isolation_' || part, nsp, part, using_expr, coalesce(check_expr, using_expr)
    );
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dw_app') THEN
        -- `ALTER DEFAULT PRIVILEGES` has already handed this partition UPDATE
        -- and DELETE. An append-only parent (the audit log, a context's event
        -- log) withholds both, and so must every month of it.
        IF NOT has_table_privilege('dw_app', parent_oid, 'UPDATE') THEN
            EXECUTE format('REVOKE UPDATE ON %I.%I FROM dw_app', nsp, part);
        END IF;
        IF NOT has_table_privilege('dw_app', parent_oid, 'DELETE') THEN
            EXECUTE format('REVOKE DELETE ON %I.%I FROM dw_app', nsp, part);
        END IF;
    END IF;

    IF stranded THEN
        EXECUTE format(
            'INSERT INTO %I.%I SELECT * FROM %I.%I WHERE %I >= %L AND %I < %L',
            nsp, rel, nsp, fallback, stamp, month, stamp, next_month
        );
        EXECUTE format(
            'DELETE FROM %I.%I WHERE %I >= %L AND %I < %L',
            nsp, fallback, stamp, month, stamp, next_month
        );
        EXECUTE format(
            'ALTER TABLE %I.%I ATTACH PARTITION %I.%I DEFAULT', nsp, rel, nsp, fallback
        );
    END IF;
    RETURN part;
END;
$$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.approval_followup_scopes() RETURNS TABLE(tenant_id uuid, workspace_id uuid)
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
        SELECT DISTINCT r.tenant_id, r.workspace_id
        FROM platform.approval_requests r
        JOIN platform.tenants t ON t.id = r.tenant_id AND t.status = 'active'
        WHERE r.status = 'pending'
        ORDER BY 1, 2
    $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.channel_delivery_scopes_due(p_channel text) RETURNS TABLE(tenant_id uuid, workspace_id uuid)
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
            SELECT DISTINCT d.tenant_id, d.workspace_id
            FROM platform.channel_deliveries d
            WHERE d.status = 'pending'
              AND d.channel = p_channel
              AND d.next_attempt_at <= now()
            ORDER BY d.tenant_id, d.workspace_id
        $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.decided_runs_due(p_grace_seconds double precision, p_limit integer) RETURNS TABLE(run_id uuid, tenant_id uuid, workspace_id uuid, worker_id text, worker_version text, graph_version text)
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
        SELECT r.id, r.tenant_id, r.workspace_id,
               r.worker_id, r.worker_version, r.graph_version
        FROM platform.worker_runs r
        JOIN platform.approval_requests a
          ON a.id = r.approval_request_id
         AND a.tenant_id = r.tenant_id
         AND a.workspace_id = r.workspace_id
         AND a.run_id = r.id
        WHERE r.status = 'waiting_approval'
          AND a.status IN ('approved', 'rejected')
          AND a.decided_at <= now() - make_interval(secs => p_grace_seconds)
          AND (r.resume_after IS NULL OR r.resume_after <= now())
          AND EXISTS (
              SELECT 1 FROM platform.approval_decisions d
              WHERE d.request_id = a.id AND d.tenant_id = a.tenant_id
                AND d.resume_input IS NOT NULL
          )
        ORDER BY a.decided_at, r.id
        LIMIT p_limit
    $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.deliver_notification(p_workspace_id uuid, p_recipients uuid[], p_source_key text, p_title text, p_body text, p_link text, p_push boolean DEFAULT true) RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
        DECLARE
            v_tenant uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
            v_delivered integer;
        BEGIN
            IF v_tenant IS NULL OR NOT EXISTS (
                SELECT 1 FROM platform.workspaces
                WHERE id = p_workspace_id AND tenant_id = v_tenant
            ) THEN
                RAISE EXCEPTION 'notifications are delivered inside the bound tenant'
                    USING ERRCODE = 'insufficient_privilege';
            END IF;
            WITH delivered AS (
                INSERT INTO platform.notifications (
                    id, tenant_id, workspace_id, recipient_user_id, source_key, title, body, link
                )
                SELECT gen_random_uuid(), v_tenant, p_workspace_id, r.user_id, p_source_key,
                       p_title, p_body, p_link
                FROM (SELECT DISTINCT unnest(p_recipients) AS user_id) r
                WHERE EXISTS (
                    SELECT 1 FROM platform.memberships m
                    WHERE m.tenant_id = v_tenant
                      AND m.workspace_id = p_workspace_id
                      AND m.user_id = r.user_id
                )
                ON CONFLICT ON CONSTRAINT uq_notifications_recipient_user_id_source_key
                    DO NOTHING
                RETURNING recipient_user_id
            ), pushed AS (
                INSERT INTO platform.channel_deliveries (
                    id, tenant_id, workspace_id, recipient_user_id, channel, source_key,
                    title, link
                )
                SELECT gen_random_uuid(), v_tenant, p_workspace_id, d.recipient_user_id,
                       'web_push', p_source_key, p_title, p_link
                FROM delivered d
                WHERE p_push AND EXISTS (
                    SELECT 1 FROM platform.push_subscriptions s
                    WHERE s.tenant_id = v_tenant
                      AND s.workspace_id = p_workspace_id
                      AND s.user_id = d.recipient_user_id
                )
                ON CONFLICT ON CONSTRAINT
                    uq_channel_deliveries_tenant_id_channel_source_key_recipient
                    DO NOTHING
            )
            SELECT count(*) INTO v_delivered FROM delivered;
            RETURN v_delivered;
        END
        $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.enforce_separation_of_duties() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
    DECLARE
        broken record;
    BEGIN
        SELECT * INTO broken
        FROM platform.sod_violation(NEW.tenant_id, NEW.role_keys, platform.held_permission_set_keys(NEW.tenant_id, NEW.workspace_id, NEW.user_id, NEW.permission_set_keys));
        IF FOUND THEN
            RAISE EXCEPTION 'separation of duties: %', broken.rule_key
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = broken.rule_key,
                      DETAIL = broken.rule_description;
        END IF;
        RETURN NEW;
    END
    $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.ensure_time_partitions(months_ahead integer) RETURNS SETOF text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
DECLARE
    parent text;
    step integer;
    made text;
    first_month constant date := date_trunc('month', now())::date;
BEGIN
    IF months_ahead IS NULL OR months_ahead < 1 OR months_ahead > 24 THEN
        RAISE EXCEPTION 'months_ahead must be between 1 and 24, got %', months_ahead;
    END IF;
    -- The parents are a constant: no caller-supplied string names a table.
    FOREACH parent IN ARRAY ARRAY['platform.audit_events'] LOOP
        FOR step IN 0..months_ahead LOOP
            made := platform._ensure_one_partition(
                parent, (first_month + (step || ' month')::interval)::date
            );
            IF made IS NOT NULL THEN
                RETURN NEXT made;
            END IF;
        END LOOP;
    END LOOP;
END;
$$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.expire_pending_channel_deliveries(p_older_than interval, p_actor uuid, p_actor_label text) RETURNS integer
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
            WITH expired AS (
                UPDATE platform.channel_deliveries
                SET status = 'failed', last_error = 'channel_unconfigured'
                WHERE status = 'pending'
                  AND created_at < now() - p_older_than
                RETURNING id, tenant_id, workspace_id, channel, attempts, recipient_user_id
            ),
            audited AS (
                INSERT INTO platform.audit_events
                    (id, tenant_id, workspace_id, actor_id, action, resource_type,
                     resource_id, details, occurred_at)
                SELECT gen_random_uuid(), e.tenant_id, e.workspace_id, p_actor,
                       'channel_delivery.failed', 'channel_delivery', e.id::text,
                       jsonb_build_object(
                           'channel', e.channel,
                           'attempts', e.attempts,
                           'recipient_user_id', e.recipient_user_id::text,
                           'reason', 'channel_unconfigured',
                           'actor', p_actor_label
                       ),
                       now()
                FROM expired e
                RETURNING 1
            )
            SELECT count(*)::integer FROM audited
        $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.guard_membership_grant() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
    DECLARE
        member record;
        broken record;
    BEGIN
        IF TG_OP = 'UPDATE' THEN
            IF OLD.revoked_at IS NOT NULL
               OR NEW.revoked_at IS NULL
               OR (NEW.id, NEW.tenant_id, NEW.workspace_id, NEW.user_id,
                   NEW.permission_set_key, NEW.valid_from, NEW.valid_until,
                   NEW.on_behalf_of, NEW.reason, NEW.granted_by, NEW.created_at)
                  IS DISTINCT FROM
                  (OLD.id, OLD.tenant_id, OLD.workspace_id, OLD.user_id,
                   OLD.permission_set_key, OLD.valid_from, OLD.valid_until,
                   OLD.on_behalf_of, OLD.reason, OLD.granted_by, OLD.created_at)
            THEN
                RAISE EXCEPTION 'a grant can only be revoked, once'
                    USING ERRCODE = 'check_violation',
                          CONSTRAINT = 'ck_membership_grants_revoke_only';
            END IF;
            RETURN NEW;
        END IF;
        -- Locked first: a concurrent grant or role change of this membership
        -- waits for this one, and its own check then sees it.
        SELECT m.role_keys, m.permission_set_keys INTO member
        FROM platform.memberships m
        WHERE m.tenant_id = NEW.tenant_id
          AND m.workspace_id = NEW.workspace_id
          AND m.user_id = NEW.user_id
        FOR NO KEY UPDATE;
        IF NOT FOUND THEN
            RETURN NEW;  -- fk_membership_grants_membership refuses it
        END IF;
        SELECT * INTO broken
        FROM platform.sod_violation(
            NEW.tenant_id,
            member.role_keys,
            platform.held_permission_set_keys(
                NEW.tenant_id, NEW.workspace_id, NEW.user_id, member.permission_set_keys
            ) || jsonb_build_array(NEW.permission_set_key)
        );
        IF FOUND THEN
            RAISE EXCEPTION 'separation of duties: %', broken.rule_key
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = broken.rule_key,
                      DETAIL = broken.rule_description;
        END IF;
        RETURN NEW;
    END
    $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.held_permission_set_keys(p_tenant_id uuid, p_workspace_id uuid, p_user_id uuid, p_permission_set_keys jsonb) RETURNS jsonb
    LANGUAGE sql STABLE SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
        SELECT p_permission_set_keys || COALESCE(
            (
                SELECT jsonb_agg(DISTINCT g.permission_set_key)
                FROM platform.membership_grants g
                WHERE g.tenant_id = p_tenant_id
                  AND g.workspace_id = p_workspace_id
                  AND g.user_id = p_user_id
                  AND g.revoked_at IS NULL
                  AND g.valid_until > now()
            ),
            '[]'::jsonb
        )
    $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.prune_channel_deliveries() RETURNS integer
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
            WITH gone AS (
                DELETE FROM platform.channel_deliveries
                WHERE created_at < now() - interval '90 days'
                  AND status <> 'pending'
                RETURNING 1
            )
            SELECT count(*)::integer FROM gone
        $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.prune_push_subscriptions() RETURNS integer
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
    WITH gone AS (
        DELETE FROM platform.push_subscriptions
        WHERE updated_at < now() - interval '90 days'
        RETURNING 1
    )
    SELECT count(*)::integer FROM gone
$$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.refuse_revoking_a_waiver_in_use() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
    DECLARE
        relying integer;
    BEGIN
        -- The waiver row is locked before a row trigger runs, so a
        -- membership write holding it FOR SHARE has committed by now, and
        -- this query (plpgsql, so a fresh snapshot) sees that write.
        SELECT count(*) INTO relying
        FROM platform.memberships m
        WHERE m.tenant_id = NEW.tenant_id
          AND platform.sod_rule_broken(NEW.rule_key, m.role_keys, platform.held_permission_set_keys(m.tenant_id, m.workspace_id, m.user_id, m.permission_set_keys));
        IF relying > 0 THEN
            RAISE EXCEPTION 'waiver of % is relied on by % membership(s)',
                NEW.rule_key, relying
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'ck_sod_waivers_not_in_use',
                      DETAIL = relying::text;
        END IF;
        RETURN NULL;
    END
    $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.refuse_rule_change_breaking_memberships() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
    DECLARE
        broken integer;
        listed text;
    BEGIN
        -- AFTER: the catalogue already reads the new rule, so `sod_rule_broken`
        -- answers for the rule as it will be.
        WITH holders AS (
            SELECT m.id
            FROM platform.memberships m
            WHERE platform.sod_rule_broken(NEW.key, m.role_keys, platform.held_permission_set_keys(m.tenant_id, m.workspace_id, m.user_id, m.permission_set_keys))
              AND NOT (
                  NEW.waivable AND EXISTS (
                      SELECT 1 FROM platform.sod_waivers w
                      WHERE w.tenant_id = m.tenant_id
                        AND w.rule_key = NEW.key
                        AND w.revoked_at IS NULL
                        AND w.confirmed_at IS NOT NULL
                  )
              )
        )
        SELECT count(*), string_agg(id::text, ', ' ORDER BY id) FILTER (WHERE rn <= 20)
        INTO broken, listed
        FROM (SELECT h.id, row_number() OVER (ORDER BY h.id) AS rn FROM holders h) ranked;
        IF broken > 0 THEN
            RAISE EXCEPTION 'rule % as written would be broken by % membership(s)',
                NEW.key, broken
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'ck_sod_rules_memberships',
                      DETAIL = listed;
        END IF;
        RETURN NULL;
    END
    $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.refuse_scope_change_breaking_memberships() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
    DECLARE
        holder_column text := CASE TG_TABLE_NAME
            WHEN 'roles' THEN 'role_keys' ELSE 'permission_set_keys' END;
        broken_rule text;
        broken integer;
        listed text;
    BEGIN
        -- The row already carries its new scopes (AFTER), so `sod_violation`
        -- answers for the catalogue as it will be.
        WITH holders AS (
            SELECT m.id, v.rule_key
            FROM platform.memberships m
            CROSS JOIN LATERAL platform.sod_violation(
                m.tenant_id, m.role_keys, platform.held_permission_set_keys(m.tenant_id, m.workspace_id, m.user_id, m.permission_set_keys)
            ) AS v
            WHERE CASE holder_column
                WHEN 'role_keys' THEN m.role_keys ? NEW.key
                ELSE platform.held_permission_set_keys(m.tenant_id, m.workspace_id, m.user_id, m.permission_set_keys) ? NEW.key
            END
        )
        SELECT min(rule_key), count(*),
               string_agg(id::text, ', ' ORDER BY id) FILTER (WHERE rn <= 20)
        INTO broken_rule, broken, listed
        FROM (SELECT h.*, row_number() OVER (ORDER BY h.id) AS rn FROM holders h) ranked;
        IF broken > 0 THEN
            RAISE EXCEPTION
                'changing the scopes of % would break % for % membership(s)',
                NEW.key, broken_rule, broken
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'ck_roles_sod_memberships',
                      DETAIL = listed;
        END IF;
        RETURN NULL;
    END
    $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.save_push_subscription(p_endpoint text, p_p256dh text, p_auth text) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
DECLARE
    v_tenant uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    v_workspace uuid := NULLIF(current_setting('app.workspace_id', true), '')::uuid;
    v_user uuid := NULLIF(current_setting('app.user_id', true), '')::uuid;
BEGIN
    IF v_tenant IS NULL OR v_workspace IS NULL OR v_user IS NULL OR NOT EXISTS (
        SELECT 1 FROM platform.memberships m
        WHERE m.tenant_id = v_tenant AND m.workspace_id = v_workspace AND m.user_id = v_user
    ) THEN
        RAISE EXCEPTION 'a push subscription is a member''s own, in the bound workspace'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    -- The device moved on: whoever held this endpoint before holds it no more.
    DELETE FROM platform.push_subscriptions
    WHERE endpoint = p_endpoint
      AND (tenant_id, workspace_id, user_id) IS DISTINCT FROM (v_tenant, v_workspace, v_user);
    INSERT INTO platform.push_subscriptions (
        id, tenant_id, workspace_id, user_id, endpoint, p256dh, auth
    )
    VALUES (gen_random_uuid(), v_tenant, v_workspace, v_user, p_endpoint, p_p256dh, p_auth)
    ON CONFLICT ON CONSTRAINT uq_push_subscriptions_endpoint
        DO UPDATE SET p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth;
END
$$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.settle_abandoned_runs(p_older_than timestamp with time zone, p_max_resumes integer, p_reason jsonb) RETURNS TABLE(run_id uuid, tenant_id uuid, workspace_id uuid, worker_id text, subject_ref text, status text)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
        UPDATE platform.worker_runs r
        SET status = CASE WHEN r.resume_attempts BETWEEN 1 AND p_max_resumes - 1
                          THEN 'waiting_approval' ELSE 'failed' END,
            error = CASE WHEN r.resume_attempts BETWEEN 1 AND p_max_resumes - 1
                         THEN r.error ELSE p_reason END,
            resume_after = CASE WHEN r.resume_attempts BETWEEN 1 AND p_max_resumes - 1
                                THEN now() ELSE r.resume_after END,
            updated_at = now()
        WHERE r.status = 'running'
          AND r.updated_at < p_older_than
        RETURNING r.id, r.tenant_id, r.workspace_id, r.worker_id, r.subject_ref, r.status
    $$
""",
    r"""
COMMENT ON COLUMN knowledge.ingest_jobs.publish_global_checked IS 'True only when the uploader held knowledge.publish_global at enqueue; the worker publishes a global document only for such a job.'
""",
    r"""
CREATE TABLE platform.approval_notices (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    approval_id uuid NOT NULL,
    stage text NOT NULL,
    recipient_id uuid NOT NULL,
    told_at timestamp with time zone NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_approval_notices_stage CHECK ((stage = ANY (ARRAY['remind'::text, 'escalate'::text])))
)
""",
    r"""
REVOKE ALL ON TABLE platform.approval_notices FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.approval_notices FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.channel_deliveries (
    id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    recipient_user_id uuid NOT NULL,
    channel text NOT NULL,
    source_key text NOT NULL,
    title text NOT NULL,
    link text,
    status text DEFAULT 'pending'::text NOT NULL,
    attempts integer DEFAULT 0 NOT NULL,
    next_attempt_at timestamp with time zone DEFAULT now() NOT NULL,
    external_message_id text,
    last_error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_channel_deliveries_attempts CHECK ((attempts >= 0)),
    CONSTRAINT ck_channel_deliveries_channel CHECK ((channel = 'web_push'::text)),
    CONSTRAINT ck_channel_deliveries_last_error CHECK ((char_length(last_error) <= 500)),
    CONSTRAINT ck_channel_deliveries_link CHECK (((link IS NULL) OR (link ~ '^/([A-Za-z0-9_-][A-Za-z0-9/_.?=&-]*)?$'::text))),
    CONSTRAINT ck_channel_deliveries_sent CHECK (((status <> 'sent'::text) OR (external_message_id IS NOT NULL))),
    CONSTRAINT ck_channel_deliveries_source_key CHECK ((btrim(source_key) <> ''::text)),
    CONSTRAINT ck_channel_deliveries_status CHECK ((status = ANY (ARRAY['pending'::text, 'sent'::text, 'failed'::text, 'cancelled'::text]))),
    CONSTRAINT ck_channel_deliveries_title CHECK (((btrim(title) <> ''::text) AND (char_length(title) <= 200)))
)
""",
    r"""
REVOKE ALL ON TABLE platform.channel_deliveries FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.channel_deliveries FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.mail_folder_watch (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    folder text NOT NULL,
    first_seen_at timestamp with time zone NOT NULL,
    last_file_at timestamp with time zone,
    quiet_since timestamp with time zone,
    told_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    outbox_connected boolean,
    CONSTRAINT ck_mail_folder_watch_folder CHECK ((((char_length(folder) >= 1) AND (char_length(folder) <= 255)) AND (folder = lower(folder)))),
    CONSTRAINT ck_mail_folder_watch_told CHECK (((told_at IS NULL) OR (quiet_since IS NOT NULL)))
)
""",
    r"""
REVOKE ALL ON TABLE platform.mail_folder_watch FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.mail_folder_watch FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.mail_signatures (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    signature text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_mail_signatures_signature CHECK ((((char_length(signature) >= 1) AND (char_length(signature) <= 1000)) AND (btrim(signature, E' \t\n'::text) <> ''::text)))
)
""",
    r"""
REVOKE ALL ON TABLE platform.mail_signatures FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.mail_signatures FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.membership_grants (
    id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    permission_set_key text NOT NULL,
    valid_from timestamp with time zone NOT NULL,
    valid_until timestamp with time zone NOT NULL,
    on_behalf_of uuid,
    reason text NOT NULL,
    granted_by uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    revoked_at timestamp with time zone,
    revoked_by uuid,
    CONSTRAINT ck_membership_grants_not_self CHECK (((granted_by <> user_id) AND ((on_behalf_of IS NULL) OR (on_behalf_of <> user_id)))),
    CONSTRAINT ck_membership_grants_reason CHECK ((((char_length(reason) >= 1) AND (char_length(reason) <= 500)) AND (btrim(reason) <> ''::text))),
    CONSTRAINT ck_membership_grants_revocation CHECK (((revoked_at IS NULL) = (revoked_by IS NULL))),
    CONSTRAINT ck_membership_grants_window CHECK (((valid_until > valid_from) AND ((valid_until - valid_from) <= '90 days'::interval)))
)
""",
    r"""
REVOKE ALL ON TABLE platform.membership_grants FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.membership_grants FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.model_step_measurements (
    id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    step text NOT NULL,
    model text NOT NULL,
    prompt text NOT NULL,
    metric text NOT NULL,
    value numeric(5,4) NOT NULL,
    bar numeric(5,4) NOT NULL,
    passed boolean NOT NULL,
    dataset text NOT NULL,
    measured_at timestamp with time zone NOT NULL,
    recorded_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_model_step_measurements_bar CHECK (((bar >= (0)::numeric) AND (bar <= (1)::numeric))),
    CONSTRAINT ck_model_step_measurements_dataset CHECK ((dataset ~ '^[a-z0-9_]+@\d+\.\d+\.\d+$'::text)),
    CONSTRAINT ck_model_step_measurements_metric CHECK ((metric ~ '^[a-z_]+(\.[a-z_]+)*$'::text)),
    CONSTRAINT ck_model_step_measurements_model CHECK (((char_length(model) >= 1) AND (char_length(model) <= 200))),
    CONSTRAINT ck_model_step_measurements_passed CHECK (((NOT passed) OR (value >= bar))),
    CONSTRAINT ck_model_step_measurements_prompt CHECK ((prompt ~ '^[a-z0-9_.]+@\d+\.\d+\.\d+$'::text)),
    CONSTRAINT ck_model_step_measurements_recorded_by CHECK ((recorded_by ~ '^system:[a-z][a-z0-9_]*$'::text)),
    CONSTRAINT ck_model_step_measurements_step CHECK (((char_length(step) <= 100) AND (step ~ '^[a-z][a-z0-9_]*$'::text))),
    CONSTRAINT ck_model_step_measurements_value CHECK (((value >= (0)::numeric) AND (value <= (1)::numeric)))
)
""",
    r"""
REVOKE ALL ON TABLE platform.model_step_measurements FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.model_step_measurements FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.notification_preferences (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    kind text NOT NULL,
    push boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_notification_preferences_kind CHECK ((((char_length(kind) >= 1) AND (char_length(kind) <= 100)) AND (kind ~ '^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$'::text)))
)
""",
    r"""
REVOKE ALL ON TABLE platform.notification_preferences FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.notification_preferences FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.notification_quiet_hours (
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    starts time without time zone NOT NULL,
    ends time without time zone NOT NULL,
    time_zone text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_notification_quiet_hours_span CHECK ((starts <> ends)),
    CONSTRAINT ck_notification_quiet_hours_time_zone CHECK ((((char_length(time_zone) >= 1) AND (char_length(time_zone) <= 64)) AND (time_zone ~ '^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$'::text)))
)
""",
    r"""
REVOKE ALL ON TABLE platform.notification_quiet_hours FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.notification_quiet_hours FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.push_subscriptions (
    id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    user_id uuid NOT NULL,
    endpoint text NOT NULL,
    p256dh text NOT NULL,
    auth text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_push_subscriptions_auth CHECK ((((char_length(auth) >= 16) AND (char_length(auth) <= 32)) AND (auth ~ '^[A-Za-z0-9_-]+={0,2}$'::text))),
    CONSTRAINT ck_push_subscriptions_endpoint CHECK ((((char_length(endpoint) >= 12) AND (char_length(endpoint) <= 2048)) AND (endpoint ~~ 'https://%'::text))),
    CONSTRAINT ck_push_subscriptions_p256dh CHECK ((((char_length(p256dh) >= 80) AND (char_length(p256dh) <= 100)) AND (p256dh ~ '^[A-Za-z0-9_-]+={0,2}$'::text)))
)
""",
    r"""
REVOKE ALL ON TABLE platform.push_subscriptions FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.push_subscriptions FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.rule_versions (
    id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    key text NOT NULL,
    version text NOT NULL,
    document jsonb NOT NULL,
    status text NOT NULL,
    proposed_by uuid NOT NULL,
    proposed_at timestamp with time zone NOT NULL,
    decided_by uuid,
    decided_at timestamp with time zone,
    comment text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    approval_id uuid,
    applied_directly boolean DEFAULT false NOT NULL,
    awaits_replay boolean DEFAULT false NOT NULL,
    CONSTRAINT ck_rule_versions_applied_directly CHECK (((NOT applied_directly) OR ((status = ANY (ARRAY['approved'::text, 'superseded'::text])) AND (approval_id IS NULL) AND (decided_by = proposed_by)))),
    CONSTRAINT ck_rule_versions_checker_not_maker CHECK (((decided_by IS NULL) OR (decided_by <> proposed_by) OR applied_directly)),
    CONSTRAINT ck_rule_versions_comment CHECK ((char_length(comment) <= 500)),
    CONSTRAINT ck_rule_versions_decided CHECK ((((status = 'proposed'::text) = (decided_by IS NULL)) AND ((decided_by IS NULL) = (decided_at IS NULL)))),
    CONSTRAINT ck_rule_versions_document CHECK (((jsonb_typeof(document) = 'object'::text) AND COALESCE(((((document ->> 'policy_id'::text) = key) AND ((document ->> 'policy_version'::text) = version)) OR (((document ->> 'copy_id'::text) = key) AND ((document ->> 'version'::text) = version))), false))),
    CONSTRAINT ck_rule_versions_key CHECK (((char_length(key) <= 100) AND (key ~ '^[a-z][a-z0-9_]*$'::text))),
    CONSTRAINT ck_rule_versions_replay_has_no_approval CHECK (((NOT awaits_replay) OR (approval_id IS NULL))),
    CONSTRAINT ck_rule_versions_status CHECK ((status = ANY (ARRAY['proposed'::text, 'approved'::text, 'rejected'::text, 'superseded'::text]))),
    CONSTRAINT ck_rule_versions_version CHECK ((version ~ '^\d+\.\d+\.\d+$'::text))
)
""",
    r"""
REVOKE ALL ON TABLE platform.rule_versions FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.rule_versions FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.served_workspace (
    id smallint DEFAULT 1 NOT NULL,
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    set_by uuid,
    set_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_served_workspace_single_row CHECK ((id = 1))
)
""",
    r"""
REVOKE ALL ON TABLE platform.served_workspace FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.served_workspace FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.setup_code (
    id smallint DEFAULT 1 NOT NULL,
    code_hash text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_setup_code_code_hash CHECK (((char_length(code_hash) = 64) AND (code_hash ~ '^[0-9a-f]+$'::text))),
    CONSTRAINT ck_setup_code_single_row CHECK ((id = 1))
)
""",
    r"""
REVOKE ALL ON TABLE platform.setup_code FROM dw_app
""",
    r"""
ALTER TABLE platform.rule_versions
    ADD CONSTRAINT ck_rule_versions_proposed_has_approval CHECK (((status <> 'proposed'::text) OR (approval_id IS NOT NULL) OR awaits_replay)) NOT VALID
""",
    r"""
ALTER TABLE ONLY platform.approval_notices
    ADD CONSTRAINT pk_approval_notices PRIMARY KEY (tenant_id, approval_id, stage, recipient_id)
""",
    r"""
ALTER TABLE ONLY platform.channel_deliveries
    ADD CONSTRAINT pk_channel_deliveries PRIMARY KEY (id)
""",
    r"""
ALTER TABLE ONLY platform.mail_folder_watch
    ADD CONSTRAINT pk_mail_folder_watch PRIMARY KEY (tenant_id, workspace_id, folder)
""",
    r"""
ALTER TABLE ONLY platform.mail_signatures
    ADD CONSTRAINT pk_mail_signatures PRIMARY KEY (tenant_id, workspace_id, user_id)
""",
    r"""
ALTER TABLE ONLY platform.membership_grants
    ADD CONSTRAINT pk_membership_grants PRIMARY KEY (id)
""",
    r"""
ALTER TABLE ONLY platform.model_step_measurements
    ADD CONSTRAINT pk_model_step_measurements PRIMARY KEY (id)
""",
    r"""
ALTER TABLE ONLY platform.notification_preferences
    ADD CONSTRAINT pk_notification_preferences PRIMARY KEY (tenant_id, workspace_id, user_id, kind)
""",
    r"""
ALTER TABLE ONLY platform.notification_quiet_hours
    ADD CONSTRAINT pk_notification_quiet_hours PRIMARY KEY (tenant_id, workspace_id, user_id)
""",
    r"""
ALTER TABLE ONLY platform.push_subscriptions
    ADD CONSTRAINT pk_push_subscriptions PRIMARY KEY (id)
""",
    r"""
ALTER TABLE ONLY platform.rule_versions
    ADD CONSTRAINT pk_rule_versions PRIMARY KEY (id)
""",
    r"""
ALTER TABLE ONLY platform.served_workspace
    ADD CONSTRAINT pk_served_workspace PRIMARY KEY (id)
""",
    r"""
ALTER TABLE ONLY platform.setup_code
    ADD CONSTRAINT pk_setup_code PRIMARY KEY (id)
""",
    r"""
ALTER TABLE ONLY platform.channel_deliveries
    ADD CONSTRAINT uq_channel_deliveries_tenant_id_channel_source_key_recipient UNIQUE (tenant_id, channel, source_key, recipient_user_id)
""",
    r"""
ALTER TABLE ONLY platform.push_subscriptions
    ADD CONSTRAINT uq_push_subscriptions_endpoint UNIQUE (endpoint)
""",
    r"""
ALTER TABLE ONLY platform.rule_versions
    ADD CONSTRAINT uq_rule_versions_approval_id UNIQUE (tenant_id, workspace_id, approval_id)
""",
    r"""
ALTER TABLE ONLY platform.rule_versions
    ADD CONSTRAINT uq_rule_versions_tenant_id_key_version UNIQUE (tenant_id, key, version)
""",
    r"""
ALTER TABLE ONLY platform.workspaces
    ADD CONSTRAINT uq_workspaces_id_tenant_id UNIQUE (id, tenant_id)
""",
    r"""
CREATE INDEX ix_audit_events_support_grant ON platform.audit_events USING btree (tenant_id, workspace_id, ((details ->> 'support_grant_id'::text)), occurred_at DESC, id DESC) WHERE ((details ->> 'support_grant_id'::text) IS NOT NULL)
""",
    r"""
CREATE INDEX ix_approval_notices_approval_id ON platform.approval_notices USING btree (approval_id)
""",
    r"""
CREATE INDEX ix_approval_notices_recipient_id ON platform.approval_notices USING btree (recipient_id)
""",
    r"""
CREATE INDEX ix_approval_notices_workspace_id ON platform.approval_notices USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_approval_requests_decided ON platform.approval_requests USING btree (tenant_id, workspace_id, decided_at DESC, id DESC) WHERE (decided_at IS NOT NULL)
""",
    r"""
CREATE INDEX ix_approval_requests_nominee_id ON platform.approval_requests USING btree (nominee_id)
""",
    r"""
CREATE INDEX ix_channel_deliveries_created_at ON platform.channel_deliveries USING btree (created_at)
""",
    r"""
CREATE INDEX ix_channel_deliveries_due ON platform.channel_deliveries USING btree (tenant_id, workspace_id, channel, next_attempt_at) WHERE (status = 'pending'::text)
""",
    r"""
CREATE INDEX ix_channel_deliveries_recipient_user_id ON platform.channel_deliveries USING btree (recipient_user_id)
""",
    r"""
CREATE INDEX ix_channel_deliveries_workspace_id ON platform.channel_deliveries USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_mail_folder_watch_workspace_id ON platform.mail_folder_watch USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_mail_signatures_user_id ON platform.mail_signatures USING btree (user_id)
""",
    r"""
CREATE INDEX ix_mail_signatures_workspace_id ON platform.mail_signatures USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_membership_grants_membership ON platform.membership_grants USING btree (tenant_id, workspace_id, user_id)
""",
    r"""
CREATE INDEX ix_membership_grants_permission_set_key ON platform.membership_grants USING btree (permission_set_key)
""",
    r"""
CREATE INDEX ix_membership_grants_tenant_id_workspace_id_created_at ON platform.membership_grants USING btree (tenant_id, workspace_id, created_at DESC)
""",
    r"""
CREATE INDEX ix_membership_grants_workspace_id ON platform.membership_grants USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_model_step_measurements_latest ON platform.model_step_measurements USING btree (tenant_id, step, model, prompt, measured_at DESC, id DESC)
""",
    r"""
CREATE INDEX ix_model_step_measurements_workspace_id ON platform.model_step_measurements USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_notification_preferences_user_id ON platform.notification_preferences USING btree (user_id)
""",
    r"""
CREATE INDEX ix_notification_preferences_workspace_id ON platform.notification_preferences USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_notification_quiet_hours_user_id ON platform.notification_quiet_hours USING btree (user_id)
""",
    r"""
CREATE INDEX ix_notification_quiet_hours_workspace_id ON platform.notification_quiet_hours USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_push_subscriptions_tenant_id_workspace_id_user_id ON platform.push_subscriptions USING btree (tenant_id, workspace_id, user_id)
""",
    r"""
CREATE INDEX ix_push_subscriptions_updated_at ON platform.push_subscriptions USING btree (updated_at)
""",
    r"""
CREATE INDEX ix_push_subscriptions_user_id ON platform.push_subscriptions USING btree (user_id)
""",
    r"""
CREATE INDEX ix_push_subscriptions_workspace_id ON platform.push_subscriptions USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_rule_versions_tenant_id_proposed_at ON platform.rule_versions USING btree (tenant_id, proposed_at DESC, id DESC)
""",
    r"""
CREATE INDEX ix_rule_versions_workspace_id ON platform.rule_versions USING btree (workspace_id)
""",
    r"""
CREATE INDEX ix_served_workspace_tenant_id ON platform.served_workspace USING btree (tenant_id)
""",
    r"""
CREATE INDEX ix_served_workspace_workspace_id_tenant_id ON platform.served_workspace USING btree (workspace_id, tenant_id)
""",
    r"""
CREATE INDEX ix_worker_runs_running ON platform.worker_runs USING btree (updated_at) WHERE (status = 'running'::text)
""",
    r"""
CREATE INDEX ix_worker_runs_waiting_approval ON platform.worker_runs USING btree (approval_request_id) WHERE (status = 'waiting_approval'::text)
""",
    r"""
CREATE UNIQUE INDEX uq_rule_versions_one_approved ON platform.rule_versions USING btree (tenant_id, key) WHERE (status = 'approved'::text)
""",
    r"""
CREATE UNIQUE INDEX uq_rule_versions_one_proposed ON platform.rule_versions USING btree (tenant_id, key) WHERE (status = 'proposed'::text)
""",
    r"""
CREATE TRIGGER touch_updated_at BEFORE UPDATE ON platform.channel_deliveries FOR EACH ROW EXECUTE FUNCTION platform.touch_updated_at()
""",
    r"""
CREATE TRIGGER touch_updated_at BEFORE UPDATE ON platform.mail_folder_watch FOR EACH ROW EXECUTE FUNCTION platform.touch_updated_at()
""",
    r"""
CREATE TRIGGER touch_updated_at BEFORE UPDATE ON platform.mail_signatures FOR EACH ROW EXECUTE FUNCTION platform.touch_updated_at()
""",
    r"""
CREATE TRIGGER touch_updated_at BEFORE UPDATE ON platform.notification_preferences FOR EACH ROW EXECUTE FUNCTION platform.touch_updated_at()
""",
    r"""
CREATE TRIGGER touch_updated_at BEFORE UPDATE ON platform.notification_quiet_hours FOR EACH ROW EXECUTE FUNCTION platform.touch_updated_at()
""",
    r"""
CREATE TRIGGER touch_updated_at BEFORE UPDATE ON platform.push_subscriptions FOR EACH ROW EXECUTE FUNCTION platform.touch_updated_at()
""",
    r"""
CREATE TRIGGER touch_updated_at BEFORE UPDATE ON platform.rule_versions FOR EACH ROW EXECUTE FUNCTION platform.touch_updated_at()
""",
    r"""
CREATE TRIGGER trg_membership_grants_guard BEFORE INSERT OR UPDATE ON platform.membership_grants FOR EACH ROW EXECUTE FUNCTION platform.guard_membership_grant()
""",
    r"""
CREATE TRIGGER trg_sod_rules_memberships_insert AFTER INSERT ON platform.sod_rules FOR EACH ROW EXECUTE FUNCTION platform.refuse_rule_change_breaking_memberships()
""",
    r"""
CREATE TRIGGER trg_sod_rules_memberships_update AFTER UPDATE OF key, left_scopes, right_scopes, waivable ON platform.sod_rules FOR EACH ROW WHEN (((((old.key IS DISTINCT FROM new.key) OR (old.left_scopes IS DISTINCT FROM new.left_scopes)) OR (old.right_scopes IS DISTINCT FROM new.right_scopes)) OR (old.waivable IS DISTINCT FROM new.waivable))) EXECUTE FUNCTION platform.refuse_rule_change_breaking_memberships()
""",
    r"""
ALTER TABLE ONLY platform.approval_notices
    ADD CONSTRAINT fk_approval_notices_approval_id_approval_requests FOREIGN KEY (approval_id) REFERENCES platform.approval_requests(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.approval_notices
    ADD CONSTRAINT fk_approval_notices_recipient_id_users FOREIGN KEY (recipient_id) REFERENCES platform.users(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.approval_notices
    ADD CONSTRAINT fk_approval_notices_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.approval_notices
    ADD CONSTRAINT fk_approval_notices_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.approval_requests
    ADD CONSTRAINT fk_approval_requests_nominee_id_users FOREIGN KEY (nominee_id) REFERENCES platform.users(id) ON DELETE SET NULL
""",
    r"""
ALTER TABLE ONLY platform.channel_deliveries
    ADD CONSTRAINT fk_channel_deliveries_recipient_user_id_users FOREIGN KEY (recipient_user_id) REFERENCES platform.users(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.channel_deliveries
    ADD CONSTRAINT fk_channel_deliveries_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.channel_deliveries
    ADD CONSTRAINT fk_channel_deliveries_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.mail_folder_watch
    ADD CONSTRAINT fk_mail_folder_watch_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.mail_folder_watch
    ADD CONSTRAINT fk_mail_folder_watch_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.mail_signatures
    ADD CONSTRAINT fk_mail_signatures_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.mail_signatures
    ADD CONSTRAINT fk_mail_signatures_user_id_users FOREIGN KEY (user_id) REFERENCES platform.users(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.mail_signatures
    ADD CONSTRAINT fk_mail_signatures_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.membership_grants
    ADD CONSTRAINT fk_membership_grants_membership FOREIGN KEY (tenant_id, workspace_id, user_id) REFERENCES platform.memberships(tenant_id, workspace_id, user_id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.membership_grants
    ADD CONSTRAINT fk_membership_grants_permission_set_key_permission_sets FOREIGN KEY (permission_set_key) REFERENCES platform.permission_sets(key) ON DELETE RESTRICT
""",
    r"""
ALTER TABLE ONLY platform.membership_grants
    ADD CONSTRAINT fk_membership_grants_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.membership_grants
    ADD CONSTRAINT fk_membership_grants_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.model_step_measurements
    ADD CONSTRAINT fk_model_step_measurements_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.model_step_measurements
    ADD CONSTRAINT fk_model_step_measurements_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.notification_preferences
    ADD CONSTRAINT fk_notification_preferences_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.notification_preferences
    ADD CONSTRAINT fk_notification_preferences_user_id_users FOREIGN KEY (user_id) REFERENCES platform.users(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.notification_preferences
    ADD CONSTRAINT fk_notification_preferences_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.notification_quiet_hours
    ADD CONSTRAINT fk_notification_quiet_hours_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.notification_quiet_hours
    ADD CONSTRAINT fk_notification_quiet_hours_user_id_users FOREIGN KEY (user_id) REFERENCES platform.users(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.notification_quiet_hours
    ADD CONSTRAINT fk_notification_quiet_hours_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.push_subscriptions
    ADD CONSTRAINT fk_push_subscriptions_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.push_subscriptions
    ADD CONSTRAINT fk_push_subscriptions_user_id_users FOREIGN KEY (user_id) REFERENCES platform.users(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.push_subscriptions
    ADD CONSTRAINT fk_push_subscriptions_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.rule_versions
    ADD CONSTRAINT fk_rule_versions_approval_requests FOREIGN KEY (tenant_id, workspace_id, approval_id) REFERENCES platform.approval_requests(tenant_id, workspace_id, id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.rule_versions
    ADD CONSTRAINT fk_rule_versions_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.rule_versions
    ADD CONSTRAINT fk_rule_versions_workspace_id_workspaces FOREIGN KEY (workspace_id) REFERENCES platform.workspaces(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE ONLY platform.served_workspace
    ADD CONSTRAINT fk_served_workspace_tenant_id_tenants FOREIGN KEY (tenant_id) REFERENCES platform.tenants(id) ON DELETE RESTRICT
""",
    r"""
ALTER TABLE ONLY platform.served_workspace
    ADD CONSTRAINT fk_served_workspace_workspace_id_workspaces FOREIGN KEY (workspace_id, tenant_id) REFERENCES platform.workspaces(id, tenant_id) ON DELETE RESTRICT
""",
    r"""
ALTER TABLE platform.approval_notices ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.channel_deliveries ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.mail_folder_watch ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.mail_signatures ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.membership_grants ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.model_step_measurements ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.notification_preferences ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.notification_quiet_hours ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.push_subscriptions ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.rule_versions ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.served_workspace ENABLE ROW LEVEL SECURITY
""",
    r"""
CREATE POLICY served_workspace_read ON platform.served_workspace FOR SELECT USING (true)
""",
    r"""
CREATE POLICY tenant_isolation_approval_notices ON platform.approval_notices USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text)))) WITH CHECK (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text))))
""",
    r"""
CREATE POLICY tenant_isolation_channel_deliveries ON platform.channel_deliveries USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text)))) WITH CHECK (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text))))
""",
    r"""
CREATE POLICY tenant_isolation_mail_folder_watch ON platform.mail_folder_watch USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text)))) WITH CHECK (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text))))
""",
    r"""
CREATE POLICY tenant_isolation_mail_signatures ON platform.mail_signatures USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) AND (user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text)))) WITH CHECK (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) AND (user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)))
""",
    r"""
CREATE POLICY tenant_isolation_membership_grants ON platform.membership_grants USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text)))) WITH CHECK (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text))))
""",
    r"""
CREATE POLICY tenant_isolation_model_step_measurements ON platform.model_step_measurements USING ((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid)) WITH CHECK ((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid))
""",
    r"""
CREATE POLICY tenant_isolation_notification_preferences ON platform.notification_preferences USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) AND (user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text)))) WITH CHECK (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) AND (user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)))
""",
    r"""
CREATE POLICY tenant_isolation_notification_quiet_hours ON platform.notification_quiet_hours USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) AND (user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text)))) WITH CHECK (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) AND (user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)))
""",
    r"""
CREATE POLICY tenant_isolation_notifications_select ON platform.notifications FOR SELECT USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND ((recipient_user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text))))
""",
    r"""
CREATE POLICY tenant_isolation_push_subscriptions ON platform.push_subscriptions USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (((workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) AND (user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)) OR (current_setting('app.workspace_scope'::text, true) = 'tenant'::text)))) WITH CHECK (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (workspace_id = (NULLIF(current_setting('app.workspace_id'::text, true), ''::text))::uuid) AND (user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)))
""",
    r"""
CREATE POLICY tenant_isolation_rule_versions ON platform.rule_versions USING ((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid)) WITH CHECK ((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid))
""",
    r"""
REVOKE ALL ON FUNCTION platform.approval_followup_scopes() FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.approval_followup_scopes() TO dw_app
""",
    r"""
REVOKE ALL ON FUNCTION platform.channel_delivery_scopes_due(p_channel text) FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.channel_delivery_scopes_due(p_channel text) TO dw_app
""",
    r"""
REVOKE ALL ON FUNCTION platform.decided_runs_due(p_grace_seconds double precision, p_limit integer) FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.decided_runs_due(p_grace_seconds double precision, p_limit integer) TO dw_app
""",
    r"""
REVOKE ALL ON FUNCTION platform.deliver_notification(p_workspace_id uuid, p_recipients uuid[], p_source_key text, p_title text, p_body text, p_link text, p_push boolean) FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.deliver_notification(p_workspace_id uuid, p_recipients uuid[], p_source_key text, p_title text, p_body text, p_link text, p_push boolean) TO dw_app
""",
    r"""
REVOKE ALL ON FUNCTION platform.expire_pending_channel_deliveries(p_older_than interval, p_actor uuid, p_actor_label text) FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.expire_pending_channel_deliveries(p_older_than interval, p_actor uuid, p_actor_label text) TO dw_app
""",
    r"""
REVOKE ALL ON FUNCTION platform.prune_channel_deliveries() FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.prune_channel_deliveries() TO dw_app
""",
    r"""
REVOKE ALL ON FUNCTION platform.prune_push_subscriptions() FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.prune_push_subscriptions() TO dw_app
""",
    r"""
REVOKE ALL ON FUNCTION platform.save_push_subscription(p_endpoint text, p_p256dh text, p_auth text) FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.save_push_subscription(p_endpoint text, p_p256dh text, p_auth text) TO dw_app
""",
    r"""
REVOKE ALL ON FUNCTION platform.settle_abandoned_runs(p_older_than timestamp with time zone, p_max_resumes integer, p_reason jsonb) FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.settle_abandoned_runs(p_older_than timestamp with time zone, p_max_resumes integer, p_reason jsonb) TO dw_app
""",
    r"""
GRANT SELECT,INSERT ON TABLE platform.approval_notices TO dw_app
""",
    r"""
GRANT UPDATE(nominee_id) ON TABLE platform.approval_requests TO dw_app
""",
    r"""
GRANT SELECT ON TABLE platform.channel_deliveries TO dw_app
""",
    r"""
GRANT UPDATE(status) ON TABLE platform.channel_deliveries TO dw_app
""",
    r"""
GRANT UPDATE(attempts) ON TABLE platform.channel_deliveries TO dw_app
""",
    r"""
GRANT UPDATE(next_attempt_at) ON TABLE platform.channel_deliveries TO dw_app
""",
    r"""
GRANT UPDATE(external_message_id) ON TABLE platform.channel_deliveries TO dw_app
""",
    r"""
GRANT UPDATE(last_error) ON TABLE platform.channel_deliveries TO dw_app
""",
    r"""
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE platform.mail_folder_watch TO dw_app
""",
    r"""
GRANT SELECT,INSERT,DELETE ON TABLE platform.mail_signatures TO dw_app
""",
    r"""
GRANT UPDATE(signature) ON TABLE platform.mail_signatures TO dw_app
""",
    r"""
GRANT SELECT,INSERT ON TABLE platform.membership_grants TO dw_app
""",
    r"""
GRANT UPDATE(revoked_at) ON TABLE platform.membership_grants TO dw_app
""",
    r"""
GRANT UPDATE(revoked_by) ON TABLE platform.membership_grants TO dw_app
""",
    r"""
GRANT SELECT,INSERT ON TABLE platform.model_step_measurements TO dw_app
""",
    r"""
GRANT SELECT,INSERT ON TABLE platform.notification_preferences TO dw_app
""",
    r"""
GRANT UPDATE(push) ON TABLE platform.notification_preferences TO dw_app
""",
    r"""
GRANT SELECT,INSERT,DELETE ON TABLE platform.notification_quiet_hours TO dw_app
""",
    r"""
GRANT UPDATE(starts) ON TABLE platform.notification_quiet_hours TO dw_app
""",
    r"""
GRANT UPDATE(ends) ON TABLE platform.notification_quiet_hours TO dw_app
""",
    r"""
GRANT UPDATE(time_zone) ON TABLE platform.notification_quiet_hours TO dw_app
""",
    r"""
GRANT SELECT,DELETE ON TABLE platform.push_subscriptions TO dw_app
""",
    r"""
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE platform.rule_versions TO dw_app
""",
    r"""
GRANT SELECT ON TABLE platform.served_workspace TO dw_app
""",
    r"""
GRANT SELECT,INSERT,UPDATE ON TABLE platform.served_workspace TO dw_provisioner
""",
    r"""
GRANT SELECT,DELETE ON TABLE platform.setup_code TO dw_provisioner
""",
)

_DOWNGRADE: tuple[str, ...] = (
    r"""
DROP TRIGGER trg_sod_rules_memberships_insert ON platform.sod_rules
""",
    r"""
DROP TRIGGER trg_sod_rules_memberships_update ON platform.sod_rules
""",
    r"""
DROP TABLE platform.mail_folder_watch
""",
    r"""
DROP TABLE platform.model_step_measurements
""",
    r"""
DROP TABLE platform.notification_quiet_hours
""",
    r"""
DROP TABLE platform.approval_notices
""",
    r"""
DROP TABLE platform.channel_deliveries
""",
    r"""
DROP TABLE platform.mail_signatures
""",
    r"""
DROP TABLE platform.membership_grants
""",
    r"""
DROP TABLE platform.notification_preferences
""",
    r"""
DROP TABLE platform.push_subscriptions
""",
    r"""
DROP TABLE platform.rule_versions
""",
    r"""
DROP TABLE platform.served_workspace
""",
    r"""
DROP TABLE platform.setup_code
""",
    r"""
ALTER TABLE knowledge.documents DROP CONSTRAINT ck_documents_classification
""",
    r"""
ALTER TABLE knowledge.evidence DROP CONSTRAINT ck_evidence_classification
""",
    r"""
ALTER TABLE knowledge.ingest_jobs DROP CONSTRAINT ck_ingest_jobs_classification
""",
    r"""
ALTER TABLE platform.approval_decisions DROP CONSTRAINT ck_approval_decisions_resume_input
""",
    r"""
ALTER TABLE platform.approval_requests DROP CONSTRAINT ck_approval_requests_memory_review_stamped
""",
    r"""
ALTER TABLE platform.approval_requests DROP CONSTRAINT ck_approval_requests_nominee_not_requester
""",
    r"""
ALTER TABLE platform.worker_runs DROP CONSTRAINT ck_worker_runs_model_profile
""",
    r"""
ALTER TABLE platform.worker_runs DROP CONSTRAINT ck_worker_runs_resume_attempts
""",
    r"""
ALTER TABLE platform.workspaces DROP CONSTRAINT uq_workspaces_id_tenant_id
""",
    r"""
DROP INDEX platform.ix_audit_events_support_grant
""",
    r"""
DROP INDEX platform.ix_approval_requests_decided
""",
    r"""
DROP INDEX platform.ix_approval_requests_nominee_id
""",
    r"""
DROP INDEX platform.ix_worker_runs_running
""",
    r"""
DROP INDEX platform.ix_worker_runs_waiting_approval
""",
    r"""
ALTER TABLE platform.approval_requests DROP CONSTRAINT fk_approval_requests_nominee_id_users
""",
    r"""
DROP POLICY tenant_isolation_notifications_select ON platform.notifications
""",
    r"""
DROP FUNCTION platform.approval_followup_scopes()
""",
    r"""
DROP FUNCTION platform.channel_delivery_scopes_due(p_channel text)
""",
    r"""
DROP FUNCTION platform.decided_runs_due(p_grace_seconds double precision, p_limit integer)
""",
    r"""
DROP FUNCTION platform.deliver_notification(p_workspace_id uuid, p_recipients uuid[], p_source_key text, p_title text, p_body text, p_link text, p_push boolean)
""",
    r"""
DROP FUNCTION platform.expire_pending_channel_deliveries(p_older_than interval, p_actor uuid, p_actor_label text)
""",
    r"""
DROP FUNCTION platform.guard_membership_grant()
""",
    r"""
DROP FUNCTION platform.held_permission_set_keys(p_tenant_id uuid, p_workspace_id uuid, p_user_id uuid, p_permission_set_keys jsonb)
""",
    r"""
DROP FUNCTION platform.prune_channel_deliveries()
""",
    r"""
DROP FUNCTION platform.prune_push_subscriptions()
""",
    r"""
DROP FUNCTION platform.refuse_rule_change_breaking_memberships()
""",
    r"""
DROP FUNCTION platform.save_push_subscription(p_endpoint text, p_p256dh text, p_auth text)
""",
    r"""
DROP FUNCTION platform.settle_abandoned_runs(p_older_than timestamp with time zone, p_max_resumes integer, p_reason jsonb)
""",
    r"""
ALTER TABLE knowledge.ingest_jobs DROP COLUMN publish_global_checked
""",
    r"""
ALTER TABLE platform.approval_decisions DROP COLUMN resume_input
""",
    r"""
ALTER TABLE platform.approval_requests DROP COLUMN nominee_id
""",
    r"""
ALTER TABLE platform.outbox_events DROP COLUMN next_attempt_at
""",
    r"""
ALTER TABLE platform.roles DROP COLUMN assignable
""",
    r"""
ALTER TABLE platform.worker_runs DROP COLUMN model_profile
""",
    r"""
ALTER TABLE platform.worker_runs DROP COLUMN resume_attempts
""",
    r"""
ALTER TABLE platform.worker_runs DROP COLUMN resume_after
""",
    r"""
CREATE OR REPLACE FUNCTION platform._ensure_one_partition(parent text, month date) RETURNS text
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
DECLARE
    part text := parent || '_' || to_char(month, 'YYYY_MM');
    fallback text := parent || '_default';
    stamp text;
    next_month date := (month + interval '1 month')::date;
    predicate constant text :=
        'tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid';
    stranded boolean;
BEGIN
    IF to_regclass('platform.' || quote_ident(part)) IS NOT NULL THEN
        RETURN NULL;
    END IF;
    -- The partition key, from the table that declares it. A mapping written
    -- here would be a second source of truth for something the schema already
    -- answers, and it would be wrong the first time a table is partitioned on a
    -- differently named column.
    SELECT a.attname INTO stamp
    FROM pg_partitioned_table p
    JOIN pg_attribute a ON a.attrelid = p.partrelid AND a.attnum = p.partattrs[0]
    WHERE p.partrelid = ('platform.' || quote_ident(parent))::regclass;
    IF stamp IS NULL THEN
        RAISE EXCEPTION 'platform.% is not range-partitioned', parent;
    END IF;

    -- Asked before the expensive path is taken: detaching the default takes an
    -- ACCESS EXCLUSIVE lock, and this runs hourly on a table that is almost
    -- always already in order.
    EXECUTE format(
        'SELECT EXISTS (SELECT 1 FROM platform.%I WHERE %I >= %L AND %I < %L)',
        fallback, stamp, month, stamp, next_month
    ) INTO stranded;
    IF stranded THEN
        EXECUTE format(
            'ALTER TABLE platform.%I DETACH PARTITION platform.%I', parent, fallback
        );
    END IF;

    EXECUTE format(
        'CREATE TABLE platform.%I PARTITION OF platform.%I FOR VALUES FROM (%L) TO (%L)',
        part, parent, month, next_month
    );
    -- Postgres does not inherit row security to a partition created later, and
    -- a partition addressed by name uses its own settings. FORCE as well:
    -- without it the owner reads straight past the policy, and the owner is
    -- exactly who runs this.
    EXECUTE format('ALTER TABLE platform.%I ENABLE ROW LEVEL SECURITY', part);
    EXECUTE format('ALTER TABLE platform.%I FORCE ROW LEVEL SECURITY', part);
    EXECUTE format(
        'CREATE POLICY %I ON platform.%I USING (%s) WITH CHECK (%s)',
        'tenant_isolation_' || part, part, predicate, predicate
    );
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dw_app') THEN
        -- `ALTER DEFAULT PRIVILEGES` has already handed this partition SELECT,
        -- INSERT, UPDATE and DELETE. For the audit log the last two are exactly
        -- what the application must not have.
        IF parent = 'audit_events' THEN
            EXECUTE format('REVOKE UPDATE, DELETE ON platform.%I FROM dw_app', part);
        END IF;
    END IF;

    IF stranded THEN
        -- Back in through the PARENT, so the rows route themselves into the
        -- partition just made. Only this month's: the default may legitimately
        -- be holding other months that nothing has asked for yet.
        EXECUTE format(
            'INSERT INTO platform.%I SELECT * FROM platform.%I WHERE %I >= %L AND %I < %L',
            parent, fallback, stamp, month, stamp, next_month
        );
        EXECUTE format(
            'DELETE FROM platform.%I WHERE %I >= %L AND %I < %L',
            fallback, stamp, month, stamp, next_month
        );
        EXECUTE format(
            'ALTER TABLE platform.%I ATTACH PARTITION platform.%I DEFAULT', parent, fallback
        );
    END IF;
    RETURN part;
END;
$$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.deliver_notification(p_workspace_id uuid, p_recipients uuid[], p_source_key text, p_title text, p_body text, p_link text) RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
        DECLARE
            v_tenant uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
            v_delivered integer;
        BEGIN
            IF v_tenant IS NULL OR NOT EXISTS (
                SELECT 1 FROM platform.workspaces
                WHERE id = p_workspace_id AND tenant_id = v_tenant
            ) THEN
                RAISE EXCEPTION 'notifications are delivered inside the bound tenant'
                    USING ERRCODE = 'insufficient_privilege';
            END IF;

            INSERT INTO platform.notifications (
                id, tenant_id, workspace_id, recipient_user_id, source_key, title, body, link
            )
            SELECT gen_random_uuid(), v_tenant, p_workspace_id, r.user_id, p_source_key,
                   p_title, p_body, p_link
            FROM (SELECT DISTINCT unnest(p_recipients) AS user_id) r
            WHERE EXISTS (
                SELECT 1 FROM platform.memberships m
                WHERE m.tenant_id = v_tenant
                  AND m.workspace_id = p_workspace_id
                  AND m.user_id = r.user_id
            )
            ON CONFLICT ON CONSTRAINT uq_notifications_recipient_user_id_source_key DO NOTHING;
            GET DIAGNOSTICS v_delivered = ROW_COUNT;
            RETURN v_delivered;
        END
        $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.enforce_separation_of_duties() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
        DECLARE
            broken record;
        BEGIN
            SELECT * INTO broken
            FROM platform.sod_violation(NEW.tenant_id, NEW.role_keys, NEW.permission_set_keys);
            IF FOUND THEN
                RAISE EXCEPTION 'separation of duties: %', broken.rule_key
                    USING ERRCODE = 'check_violation',
                          CONSTRAINT = broken.rule_key,
                          DETAIL = broken.rule_description;
            END IF;
            RETURN NEW;
        END
        $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.ensure_time_partitions(months_ahead integer) RETURNS SETOF text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'pg_temp'
    AS $$
DECLARE
    parent text;
    step integer;
    made text;
    first_month constant date := date_trunc('month', now())::date;
BEGIN
    -- Bounded rather than trusted: the argument crosses a privilege boundary,
    -- and 24 months of empty partitions is the most any schedule needs.
    IF months_ahead IS NULL OR months_ahead < 1 OR months_ahead > 24 THEN
        RAISE EXCEPTION 'months_ahead must be between 1 and 24, got %', months_ahead;
    END IF;
    FOREACH parent IN ARRAY ARRAY['audit_events'] LOOP
        FOR step IN 0..months_ahead LOOP
            made := platform._ensure_one_partition(
                parent, (first_month + (step || ' month')::interval)::date
            );
            IF made IS NOT NULL THEN
                RETURN NEXT made;
            END IF;
        END LOOP;
    END LOOP;
END;
$$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.refuse_revoking_a_waiver_in_use() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
        DECLARE
            relying integer;
        BEGIN
            -- The waiver row is locked before a row trigger runs, so a
            -- membership write holding it FOR SHARE has committed by now, and
            -- this query (plpgsql, so a fresh snapshot) sees that write.
            SELECT count(*) INTO relying
            FROM platform.memberships m
            WHERE m.tenant_id = NEW.tenant_id
              AND platform.sod_rule_broken(NEW.rule_key, m.role_keys, m.permission_set_keys);
            IF relying > 0 THEN
                RAISE EXCEPTION 'waiver of % is relied on by % membership(s)',
                    NEW.rule_key, relying
                    USING ERRCODE = 'check_violation',
                          CONSTRAINT = 'ck_sod_waivers_not_in_use',
                          DETAIL = relying::text;
            END IF;
            RETURN NULL;
        END
        $$
""",
    r"""
CREATE OR REPLACE FUNCTION platform.refuse_scope_change_breaking_memberships() RETURNS trigger
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'platform'
    AS $$
    DECLARE
        holder_column text := CASE TG_TABLE_NAME
            WHEN 'roles' THEN 'role_keys' ELSE 'permission_set_keys' END;
        broken_rule text;
        broken integer;
        listed text;
    BEGIN
        -- The row already carries its new scopes (AFTER), so `sod_violation`
        -- answers for the catalogue as it will be.
        WITH holders AS (
            SELECT m.id, v.rule_key
            FROM platform.memberships m
            CROSS JOIN LATERAL platform.sod_violation(
                m.tenant_id, m.role_keys, m.permission_set_keys
            ) AS v
            WHERE CASE holder_column
                WHEN 'role_keys' THEN m.role_keys ? NEW.key
                ELSE m.permission_set_keys ? NEW.key
            END
        )
        SELECT min(rule_key), count(*),
               string_agg(id::text, ', ' ORDER BY id) FILTER (WHERE rn <= 20)
        INTO broken_rule, broken, listed
        FROM (SELECT h.*, row_number() OVER (ORDER BY h.id) AS rn FROM holders h) ranked;
        IF broken > 0 THEN
            RAISE EXCEPTION
                'changing the scopes of % would break % for % membership(s)',
                NEW.key, broken_rule, broken
                USING ERRCODE = 'check_violation',
                      CONSTRAINT = 'ck_roles_sod_memberships',
                      DETAIL = listed;
        END IF;
        RETURN NULL;
    END
    $$
""",
    r"""
CREATE TABLE platform.feedback (
    id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    author_id uuid NOT NULL,
    category text NOT NULL,
    message text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    module text,
    page_path text,
    suggestion text
)
""",
    r"""
REVOKE ALL ON TABLE platform.feedback FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.feedback FORCE ROW LEVEL SECURITY
""",
    r"""
CREATE TABLE platform.feedback_attachments (
    id uuid NOT NULL,
    tenant_id uuid NOT NULL,
    workspace_id uuid NOT NULL,
    feedback_id uuid NOT NULL,
    object_key text NOT NULL,
    content_type text NOT NULL,
    size_bytes integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
)
""",
    r"""
REVOKE ALL ON TABLE platform.feedback_attachments FROM dw_app
""",
    r"""
ALTER TABLE ONLY platform.feedback_attachments FORCE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE ONLY platform.feedback_attachments
    ADD CONSTRAINT feedback_attachments_pkey PRIMARY KEY (id)
""",
    r"""
ALTER TABLE ONLY platform.feedback
    ADD CONSTRAINT feedback_pkey PRIMARY KEY (id)
""",
    r"""
CREATE INDEX ix_feedback_attachments_feedback ON platform.feedback_attachments USING btree (feedback_id)
""",
    r"""
CREATE INDEX ix_feedback_tenant_created ON platform.feedback USING btree (tenant_id, created_at)
""",
    r"""
ALTER TABLE ONLY platform.feedback_attachments
    ADD CONSTRAINT feedback_attachments_feedback_id_fkey FOREIGN KEY (feedback_id) REFERENCES platform.feedback(id) ON DELETE CASCADE
""",
    r"""
ALTER TABLE platform.feedback ENABLE ROW LEVEL SECURITY
""",
    r"""
ALTER TABLE platform.feedback_attachments ENABLE ROW LEVEL SECURITY
""",
    r"""
CREATE POLICY tenant_isolation_feedback ON platform.feedback USING ((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid)) WITH CHECK ((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid))
""",
    r"""
CREATE POLICY tenant_isolation_feedback_attachments ON platform.feedback_attachments USING ((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid)) WITH CHECK ((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid))
""",
    r"""
CREATE POLICY tenant_isolation_notifications_select ON platform.notifications FOR SELECT USING (((tenant_id = (NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid) AND (recipient_user_id = (NULLIF(current_setting('app.user_id'::text, true), ''::text))::uuid)))
""",
    r"""
REVOKE ALL ON FUNCTION platform.deliver_notification(p_workspace_id uuid, p_recipients uuid[], p_source_key text, p_title text, p_body text, p_link text) FROM PUBLIC
""",
    r"""
GRANT ALL ON FUNCTION platform.deliver_notification(p_workspace_id uuid, p_recipients uuid[], p_source_key text, p_title text, p_body text, p_link text) TO dw_app
""",
    r"""
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE platform.feedback TO dw_app
""",
    r"""
GRANT SELECT,INSERT,DELETE,UPDATE ON TABLE platform.feedback_attachments TO dw_app
""",
)


def _run(statements: tuple[str, ...]) -> None:
    # A SQL function is created before the tables its body names.
    op.execute("SET LOCAL check_function_bodies = false")
    for statement in statements:
        op.execute(statement.replace(":", r"\:"))
    op.execute("SET LOCAL check_function_bodies = true")


def _set_scopes(column: int) -> None:
    for role, scopes in _ROLE_SCOPES.items():
        value = scopes[column].replace(":", r"\:")
        op.execute(f"UPDATE platform.roles SET scopes = '{value}' WHERE key = '{role}'")


def upgrade() -> None:
    _run(_UPGRADE)
    _set_scopes(0)
    for statement in _SEED_UP:
        op.execute(statement)


def downgrade() -> None:
    for statement in _SEED_DOWN:
        op.execute(statement)
    _set_scopes(1)
    _run(_DOWNGRADE)
