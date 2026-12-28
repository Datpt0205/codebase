"""Integration: what the application role may and may not do.

A schema with no grants passes every health check and fails on the first real
query — the probe runs ``SELECT 1``, which needs no table privilege. That is
exactly how a baseline built with ``pg_dump --no-privileges`` shipped once:
green everywhere, and an application that could not read a row.

So the privilege model is asserted, not assumed. Three claims:

* ``dw_app`` can read and write the tables it serves;
* ``dw_app`` CANNOT rewrite the audit log — append-only is a grant, not a
  convention somebody could code around;
* ``dw_app`` cannot touch the provisioning record, which belongs to a different
  role making a different decision.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import sqlalchemy as sa
from pg_harness import DatabaseUrls
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool
from test_rls_coverage import tenant_schemas

pytestmark = pytest.mark.integration


@pytest.fixture
async def app_engine(db_urls: DatabaseUrls) -> AsyncIterator[AsyncEngine]:
    """A connection as the runtime role, not as the migrator.

    The migrator holds BYPASSRLS and owns every object, so a test that connects
    as the migrator proves nothing about what the application is allowed to do.
    """
    engine = create_async_engine(db_urls.app, poolclass=NullPool)
    try:
        yield engine
    finally:
        await engine.dispose()


async def test_the_application_can_read_the_tables_it_serves(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        for table in (
            "platform.tenants",
            "platform.workspaces",
            "platform.users",
            "platform.memberships",
            "platform.rule_versions",
            "platform.model_step_measurements",
            "knowledge.documents",
            "memory.items",
        ):
            # The count is irrelevant; being allowed to ask is the assertion.
            await conn.execute(sa.text(f"SELECT count(*) FROM {table}"))


async def test_the_application_can_enter_every_tenant_schema(db_urls: DatabaseUrls) -> None:
    """Without USAGE on its schema no table grant is reachable: the first real
    query fails with "permission denied for schema" while `SELECT 1` stays green.

    The schemas come from the catalog — `tenant_schemas`, the same discovery the
    RLS coverage test uses — not from a list here. `0001_platform_grants.sql`
    grants USAGE on the schemas that existed when it was written; a schema added
    later needs its own grant, and a hand-kept list would be blind to exactly
    that schema.
    """
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            schemas = await tenant_schemas(conn)
            result = await conn.execute(
                sa.text(
                    "SELECT s FROM unnest(CAST(:schemas AS text[])) AS s"
                    " WHERE NOT has_schema_privilege('dw_app', s, 'USAGE')"
                    " ORDER BY s"
                ),
                {"schemas": schemas},
            )
            unreachable = result.scalars().all()
    finally:
        await migrator.dispose()
    assert unreachable == [], f"dw_app has no USAGE on tenant schemas: {unreachable}"


async def test_the_application_cannot_rewrite_the_audit_log(app_engine: AsyncEngine) -> None:
    """Append-only, enforced by the database.

    An UPDATE that the code would never issue is still an UPDATE the database
    must refuse: credentials reach further than the code that was reviewed.
    """
    async with app_engine.connect() as conn:
        with pytest.raises(Exception, match="permission denied"):
            await conn.execute(sa.text("UPDATE platform.audit_events SET action = 'x'"))
        await conn.rollback()
        with pytest.raises(Exception, match="permission denied"):
            await conn.execute(sa.text("DELETE FROM platform.audit_events"))


async def test_a_decision_cannot_be_rewritten(db_urls: DatabaseUrls) -> None:
    """Written once, rewritten by nothing: who decided
    is also on the append-only audit log, and this copy must not disagree.
    DELETE stays, for offboarding's purge."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            held = {
                verb: await conn.scalar(
                    sa.text(
                        "SELECT has_table_privilege('dw_app', 'platform.approval_decisions', :v)"
                    ),
                    {"v": verb},
                )
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE")
            }
    finally:
        await migrator.dispose()
    assert held == {"SELECT": True, "INSERT": True, "UPDATE": False, "DELETE": True}


async def test_the_application_cannot_update_a_decision(app_engine: AsyncEngine) -> None:
    async with app_engine.connect() as conn:
        with pytest.raises(Exception, match="permission denied"):
            await conn.execute(sa.text("UPDATE platform.approval_decisions SET comment = 'x'"))


_CATALOGUE = ("platform.roles", "platform.permission_sets")


async def test_the_application_cannot_rewrite_the_role_catalogue(app_engine: AsyncEngine) -> None:
    """Which scopes a membership carries changes in migrations alone.

    No application code writes these tables, so a write under application
    credentials could only be someone widening a role past a
    separation-of-duty rule.
    """
    async with app_engine.connect() as conn:
        for table in _CATALOGUE:
            await conn.execute(sa.text(f"SELECT count(*) FROM {table}"))
            await conn.rollback()
            for statement in (
                f"UPDATE {table} SET scopes = scopes || '[\"platform.admin\"]'::jsonb",
                f"DELETE FROM {table}",
                f"INSERT INTO {table} (key, name, scopes) VALUES ('probe', 'Probe', '[]')",
            ):
                with pytest.raises(Exception, match="permission denied"):
                    await conn.execute(sa.text(statement))
                await conn.rollback()


async def test_no_application_role_can_write_the_role_catalogue(db_urls: DatabaseUrls) -> None:
    """Asked of the catalog, so every verb and every runtime role is covered,
    `dw_provisioner` included: it is granted SELECT on roles and no more."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            writable = (
                await conn.execute(
                    sa.text(
                        """
                        SELECT r.rolname, t.tbl, v.verb
                        FROM pg_roles r
                        CROSS JOIN unnest(CAST(:tables AS text[])) AS t(tbl)
                        CROSS JOIN unnest(ARRAY['INSERT', 'UPDATE', 'DELETE', 'TRUNCATE'])
                            AS v(verb)
                        WHERE r.rolname IN ('dw_app', 'dw_provisioner', 'dw_agent_ro')
                          AND has_table_privilege(r.rolname, t.tbl, v.verb)
                        """
                    ),
                    {"tables": list(_CATALOGUE)},
                )
            ).all()
    finally:
        await migrator.dispose()
    assert writable == []


async def test_the_application_cannot_read_the_provisioning_record(
    app_engine: AsyncEngine,
) -> None:
    async with app_engine.connect() as conn:
        with pytest.raises(Exception, match="permission denied"):
            await conn.execute(sa.text("SELECT count(*) FROM platform.provisioning_audit"))


async def test_a_table_added_later_is_readable_without_a_new_grant(
    app_engine: AsyncEngine, db_urls: DatabaseUrls
) -> None:
    """Default privileges carry, so "somebody forgot the GRANT" cannot ship.

    Written as a real table created by the migrator, because that is the case
    that goes wrong: every later migration adds tables, and each one relying on
    a hand-written grant is one release away from the failure above.
    """
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.begin() as conn:
            await conn.execute(sa.text("CREATE TABLE platform.grant_probe (id uuid PRIMARY KEY)"))
        async with app_engine.connect() as conn:
            await conn.execute(sa.text("SELECT count(*) FROM platform.grant_probe"))
        async with migrator.begin() as conn:
            await conn.execute(sa.text("DROP TABLE platform.grant_probe"))
    finally:
        await migrator.dispose()


async def test_web_push_rows_come_in_through_one_door(db_urls: DatabaseUrls) -> None:
    """Migration 4bcfa82060fc. `dw_app` reads and deletes
    push subscriptions (a person turning theirs off; one the push service
    says is gone) and writes none: `platform.save_push_subscription` is the
    one door in."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def table(name: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege('dw_app', :t, :verb)"),
                        {"t": name, "verb": verb},
                    )
                )

            async def runs(signature: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_function_privilege('dw_app', :f, 'EXECUTE')"),
                        {"f": signature},
                    )
                )

            subs = "platform.push_subscriptions"
            assert await table(subs, "SELECT") and await table(subs, "DELETE")
            for verb in ("INSERT", "UPDATE", "TRUNCATE"):
                assert not await table(subs, verb), verb
            assert await runs("platform.save_push_subscription(text, text, text)")
            assert await runs("platform.prune_push_subscriptions()")
            public = await conn.scalar(
                sa.text(
                    "SELECT has_function_privilege('public',"
                    " 'platform.save_push_subscription(text, text, text)', 'EXECUTE')"
                )
            )
            assert not public
    finally:
        await migrator.dispose()


async def test_the_chat_channels_tables_are_gone(db_urls: DatabaseUrls) -> None:
    """Migration 6335ba7de9ba (the customer uses no Zalo): the
    link, the inbound side and deciding in a chat left with their code, so no
    role holds anything on them because they do not exist. Asked of the
    catalog."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            for name in (
                "channel_link_nonces",
                "channel_inbound_messages",
                "channel_preferences",
                "channel_inbound_updates",
                "approval_view_receipts",
                "approval_decision_codes",
            ):
                assert (
                    await conn.scalar(sa.text("SELECT to_regclass(:t)"), {"t": f"platform.{name}"})
                    is None
                ), name
            assert (
                await conn.scalar(
                    sa.text("SELECT to_regprocedure('platform.prune_approval_decision_codes()')")
                )
                is None
            )
    finally:
        await migrator.dispose()


async def test_the_application_may_only_record_a_decision_on_an_approval(
    db_urls: DatabaseUrls,
) -> None:
    """`platform.approval_requests`: a decision writes
    `status`, `decided_at` and `version`, and nothing else may move. Above all
    `required_scope`, the stamp of who may decide
    (ADR 0004-approval-decider-stamped-as-required-scope). Asked of the catalog, so a later blanket
    GRANT that restored table-wide UPDATE goes red."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def table(verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text(
                            "SELECT has_table_privilege('dw_app',"
                            " 'platform.approval_requests', :verb)"
                        ),
                        {"verb": verb},
                    )
                )

            async def column(name: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text(
                            "SELECT has_column_privilege('dw_app',"
                            " 'platform.approval_requests', :col, :verb)"
                        ),
                        {"col": name, "verb": verb},
                    )
                )

            assert await table("SELECT")
            assert await table("INSERT")
            # The offboarding lane deletes every table dw_app may DELETE.
            assert await table("DELETE")
            assert not await table("UPDATE")  # no table-wide UPDATE
            # `nominee_id`: whose turn it is (9852f730859e).
            for name in ("status", "decided_at", "version", "nominee_id"):
                assert await column(name, "UPDATE"), name
            for name in (
                "required_scope",
                "approval_type",
                "requested_by",
                "payload",
                "tenant_id",
                "workspace_id",
                "run_id",
            ):
                assert not await column(name, "UPDATE"), name
    finally:
        await migrator.dispose()


async def test_support_access_privileges(db_urls: DatabaseUrls) -> None:
    """Migration af8ee878b4ab (ADR 0024). `support_staff`: `dw_app` reads, the
    provisioner reads, adds and removes. `support_grants`: `dw_app` reads,
    inserts the customer's columns and updates only the columns of the
    customer's steps (approve, reject, revoke), never the assignment and never
    a DELETE; the provisioner reads and updates only the assignment, and may
    append to the tenant's audit log. Asked of the catalog."""
    customer_update = (
        "status",
        "granted_by",
        "granted_at",
        "rejected_by",
        "rejected_at",
        "reject_reason",
        "revoked_by",
        "revoked_at",
    )
    assignment = ("staff_user_id", "assigned_by", "activated_at", "expires_at")
    stamped = ("tenant_id", "workspace_id", "scopes", "scope_set_key", "requested_by", "code")
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def table(role: str, name: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege(:r, :t, :v)"),
                        {"r": role, "t": f"platform.{name}", "v": verb},
                    )
                )

            async def column(role: str, col: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text(
                            "SELECT has_column_privilege(:r, 'platform.support_grants', :c, :v)"
                        ),
                        {"r": role, "c": col, "v": verb},
                    )
                )

            assert await table("dw_app", "support_staff", "SELECT")
            for verb in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert not await table("dw_app", "support_staff", verb), verb
            assert await table("dw_app", "support_grants", "SELECT")
            for verb in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert not await table("dw_app", "support_grants", verb), verb
            for col in customer_update:
                assert await column("dw_app", col, "UPDATE"), col
            for col in (*assignment, *stamped):
                assert not await column("dw_app", col, "UPDATE"), col
            for col in assignment:
                assert not await column("dw_app", col, "INSERT"), col

            for verb in ("SELECT", "INSERT", "DELETE"):
                assert await table("dw_provisioner", "support_staff", verb), verb
            assert await table("dw_provisioner", "support_grants", "SELECT")
            for verb in ("INSERT", "UPDATE", "DELETE"):
                assert not await table("dw_provisioner", "support_grants", verb), verb
            for col in assignment:
                assert await column("dw_provisioner", col, "UPDATE"), col
            for col in (*customer_update[1:], *stamped):
                assert not await column("dw_provisioner", col, "UPDATE"), col
            assert await table("dw_provisioner", "audit_events", "INSERT")
            for verb in ("UPDATE", "DELETE"):
                assert not await table("dw_provisioner", "audit_events", verb), verb
    finally:
        await migrator.dispose()


async def test_the_application_writes_the_rule_versions_of_every_context(
    db_urls: DatabaseUrls,
) -> None:
    """`platform.rule_versions` (moved from `sales` by 5ef229da512b)
    kept the grants it had: a version is proposed, decided and superseded, so
    every verb; RLS, not a missing verb, keeps tenants apart."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            held = {
                verb
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE")
                if await conn.scalar(
                    sa.text("SELECT has_table_privilege('dw_app', 'platform.rule_versions', :v)"),
                    {"v": verb},
                )
            }
    finally:
        await migrator.dispose()
    assert held == {"SELECT", "INSERT", "UPDATE", "DELETE"}


async def test_a_model_steps_measurement_is_never_rewritten_or_removed(
    db_urls: DatabaseUrls,
) -> None:
    """`platform.model_step_measurements` (moved from `sales` by 315c7ae4844f)
    kept its grants: a live measurement is a fact about the past, like the
    audit log, so the application reads and appends only."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            held = {
                verb
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE")
                if await conn.scalar(
                    sa.text(
                        "SELECT has_table_privilege('dw_app',"
                        " 'platform.model_step_measurements', :v)"
                    ),
                    {"v": verb},
                )
            }
    finally:
        await migrator.dispose()
    assert held == {"SELECT", "INSERT"}


async def test_the_mail_folder_watch_state_is_kept_and_purged(db_urls: DatabaseUrls) -> None:
    """Migration 4718b2b84865: the lane replaces a folder's
    state as it changes and offboarding purges it, so every verb; RLS keeps
    tenants and workspaces apart."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            held = {
                verb
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE")
                if await conn.scalar(
                    sa.text(
                        "SELECT has_table_privilege('dw_app', 'platform.mail_folder_watch', :v)"
                    ),
                    {"v": verb},
                )
            }
    finally:
        await migrator.dispose()
    assert held == {"SELECT", "INSERT", "UPDATE", "DELETE"}


async def test_who_was_told_of_an_approval_is_append_only(db_urls: DatabaseUrls) -> None:
    """Migration 20ebcb19a784: the lane records who it told
    and nothing rewrites or removes it (the purge goes through the CASCADE
    from its approval); the scopes function is `dw_app`'s and nobody else's."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            held = {
                verb
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE")
                if await conn.scalar(
                    sa.text(
                        "SELECT has_table_privilege('dw_app', 'platform.approval_notices', :v)"
                    ),
                    {"v": verb},
                )
            }
            runs = {
                role: await conn.scalar(
                    sa.text(
                        "SELECT has_function_privilege(:r,"
                        " 'platform.approval_followup_scopes()', 'EXECUTE')"
                    ),
                    {"r": role},
                )
                for role in ("dw_app", "dw_agent_ro")
            }
    finally:
        await migrator.dispose()
    assert held == {"SELECT", "INSERT"}
    assert runs == {"dw_app": True, "dw_agent_ro": False}


async def test_only_the_application_takes_up_what_a_dead_process_left(
    db_urls: DatabaseUrls,
) -> None:
    """Migration 9d72a85c3703: the two functions that cross tenants are
    `dw_app`'s and nobody else's, and a table's owner's search path is fixed."""
    functions = (
        "platform.decided_runs_due(double precision, integer)",
        "platform.settle_abandoned_runs(timestamptz, integer, jsonb)",
    )
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            runs = {
                (role, function): await conn.scalar(
                    sa.text("SELECT has_function_privilege(:r, :f, 'EXECUTE')"),
                    {"r": role, "f": function},
                )
                for role in ("dw_app", "dw_agent_ro", "public")
                for function in functions
            }
            fixed = {
                function: await conn.scalar(
                    sa.text(
                        "SELECT prosecdef AND proconfig::text LIKE '%search_path=%'"
                        " FROM pg_proc WHERE oid = CAST(:f AS regprocedure)"
                    ),
                    {"f": function},
                )
                for function in functions
            }
    finally:
        await migrator.dispose()
    assert {key for key, may in runs.items() if may} == {("dw_app", f) for f in functions}
    assert all(fixed.values())


async def test_push_choices_change_only_the_choice_and_quiet_hours_may_be_removed(
    db_urls: DatabaseUrls,
) -> None:
    """Migration 52281d6a3b0d. `dw_app` reads and inserts
    a person's choices, changes only the choice itself (never whose it is,
    nor which kind), never deletes a kind's row (on again is `push = true`),
    and deletes quiet hours (a person removes them)."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def table(name: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege('dw_app', :t, :verb)"),
                        {"t": name, "verb": verb},
                    )
                )

            async def column(name: str, col: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_column_privilege('dw_app', :t, :col, :verb)"),
                        {"t": name, "col": col, "verb": verb},
                    )
                )

            keys = ("tenant_id", "workspace_id", "user_id")
            choices = "platform.notification_preferences"
            assert await table(choices, "SELECT") and await table(choices, "INSERT")
            for verb in ("UPDATE", "DELETE", "TRUNCATE"):
                assert not await table(choices, verb), verb
            assert await column(choices, "push", "UPDATE")
            for name in (*keys, "kind"):
                assert not await column(choices, name, "UPDATE"), name

            quiet = "platform.notification_quiet_hours"
            for verb in ("SELECT", "INSERT", "DELETE"):
                assert await table(quiet, verb), verb
            for verb in ("UPDATE", "TRUNCATE"):
                assert not await table(quiet, verb), verb
            for name in ("starts", "ends", "time_zone"):
                assert await column(quiet, name, "UPDATE"), name
            for name in keys:
                assert not await column(quiet, name, "UPDATE"), name
    finally:
        await migrator.dispose()


async def test_a_mail_signature_changes_only_its_text_and_may_be_removed(
    db_urls: DatabaseUrls,
) -> None:
    """Migration 5369245b35bd. `dw_app` reads, inserts and
    deletes a person's signature (they remove it) and changes only its text,
    never whose it is; `dw_agent_ro` reads none of it."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def table(role: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege(:role, :t, :verb)"),
                        {"role": role, "t": "platform.mail_signatures", "verb": verb},
                    )
                )

            async def column(col: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_column_privilege('dw_app', :t, :col, 'UPDATE')"),
                        {"t": "platform.mail_signatures", "col": col},
                    )
                )

            for verb in ("SELECT", "INSERT", "DELETE"):
                assert await table("dw_app", verb), verb
            for verb in ("UPDATE", "TRUNCATE"):
                assert not await table("dw_app", verb), verb
            assert await column("signature")
            for col in ("tenant_id", "workspace_id", "user_id", "created_at"):
                assert not await column(col), col
            assert not await table("dw_agent_ro", "SELECT")
    finally:
        await migrator.dispose()


async def test_a_grant_for_a_time_is_written_once_and_only_revoked(
    db_urls: DatabaseUrls,
) -> None:
    """Migration 192ddc1e66ff. `dw_app` reads and writes a
    grant and changes only its revocation, never whose it is, what it gives or
    when; it never deletes one (a grant is closed, never removed), and
    `dw_agent_ro` reads none of it."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def table(role: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege(:role, :t, :verb)"),
                        {"role": role, "t": "platform.membership_grants", "verb": verb},
                    )
                )

            async def column(col: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_column_privilege('dw_app', :t, :col, 'UPDATE')"),
                        {"t": "platform.membership_grants", "col": col},
                    )
                )

            for verb in ("SELECT", "INSERT"):
                assert await table("dw_app", verb), verb
            for verb in ("UPDATE", "DELETE", "TRUNCATE"):
                assert not await table("dw_app", verb), verb
            for col in ("revoked_at", "revoked_by"):
                assert await column(col), col
            for col in (
                "tenant_id",
                "workspace_id",
                "user_id",
                "permission_set_key",
                "valid_from",
                "valid_until",
                "on_behalf_of",
                "reason",
                "granted_by",
                "created_at",
            ):
                assert not await column(col), col
            assert not await table("dw_agent_ro", "SELECT")
    finally:
        await migrator.dispose()


async def test_only_the_migrator_writes_a_setup_code(db_urls: DatabaseUrls) -> None:
    """Migration c108a4a2a63b. The provisioner (the API's claim) reads and
    deletes the code and never inserts or changes one, so the API cannot mint
    a code; `dw_app` and `dw_agent_ro` hold nothing on it. The claim's other
    writes (an operator, a provisioning audit row) are the provisioner's
    already. Asked of the catalog."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def holds(role: str, name: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege(:r, :t, :v)"),
                        {"r": role, "t": f"platform.{name}", "v": verb},
                    )
                )

            for verb in ("SELECT", "DELETE"):
                assert await holds("dw_provisioner", "setup_code", verb), verb
            for verb in ("INSERT", "UPDATE", "TRUNCATE"):
                assert not await holds("dw_provisioner", "setup_code", verb), verb
            for role in ("dw_app", "dw_agent_ro"):
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    assert not await holds(role, "setup_code", verb), (role, verb)
            assert await holds("dw_provisioner", "platform_operators", "INSERT")
            assert await holds("dw_provisioner", "provisioning_audit", "INSERT")
    finally:
        await migrator.dispose()


async def test_only_the_provisioner_sets_the_served_company(db_urls: DatabaseUrls) -> None:
    """Migration aae0e31de163. The API and the worker read which
    company they serve (`dw_app`: SELECT only, the write verbs the default
    privileges gave it taken back); /platform sets it (`dw_provisioner`:
    SELECT, INSERT, UPDATE, never DELETE); `dw_agent_ro` holds nothing. Only
    the migrator removes the row. Asked of the catalog."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def holds(role: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege(:r, :t, :v)"),
                        {"r": role, "t": "platform.served_workspace", "v": verb},
                    )
                )

            verbs = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
            expected = {
                "dw_app": {"SELECT"},
                "dw_provisioner": {"SELECT", "INSERT", "UPDATE"},
                "dw_agent_ro": set(),
            }
            for role, allowed in expected.items():
                held = {verb for verb in verbs if await holds(role, verb)}
                assert held == allowed, role
    finally:
        await migrator.dispose()


async def test_the_provisioner_removes_an_org_admin(db_urls: DatabaseUrls) -> None:
    """/platform takes a company's org admin role away (the 2026-12-01 audit,
    row 15): the provisioner reads and rewrites the person's memberships,
    deletes one left with no role, and writes the provisioning audit row in
    the same transaction. Granted by the baseline (0001_platform_grants.sql);
    asserted here so a narrowing shows up as this test, not as a 500 on the
    first removal. Asked of the catalog."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def holds(name: str, verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege('dw_provisioner', :t, :v)"),
                        {"t": f"platform.{name}", "v": verb},
                    )
                )

            for verb in ("SELECT", "UPDATE", "DELETE"):
                assert await holds("memberships", verb), verb
            assert await holds("provisioning_audit", "INSERT")
            assert await holds("tenants", "UPDATE")  # the row lock, FOR UPDATE
    finally:
        await migrator.dispose()
