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
            # Moved from `sales` by 5ef229da512b: every context's versions.
            "platform.rule_versions",
            # Moved from `sales` by 315c7ae4844f: every context's model steps.
            "platform.model_step_measurements",
            "knowledge.documents",
            "memory.items",
            *_SALES_TABLES,
            # Migration 32c1f04b76d6: a second worker's own stored mailbox.
            "purchasing.mailbox_messages",
            "purchasing.mailbox_attachments",
            "purchasing.mailbox_files",
            # Migration 0d26773da7ff (FSO-a second worker-NVL S2): each case's thread and read
            # marks.
            "fsodw2nvl.case_messages",
            "fsodw2nvl.case_reads",
            # Migration 37cbb8c56d2e (FSO-a second worker-NVL S3): each case's sourcing session
            # data.
            "fsodw2nvl.sourcing",
            # Migration 24be846ee9f8 (FSO-a second worker-NVL S5): the files its mail lane handled.
            "fsodw2nvl.mail_files",
            # Migration d42bfb46406c: the mails a case owner hands to their own send flow.
            "fsodw2nvl.mail_sends",
            # Migration 99141593a6b4: what the SLA lane said, and since when it runs.
            "fsodw2nvl.sla_reminders",
            "fsodw2nvl.sla_starts",
            # Migration 56dc707b0db5 (FSO-a second worker-CCDC "Tin nhắn"): the same thread, its
            # own tables.
            "fsodw2ccdc.case_messages",
            "fsodw2ccdc.case_reads",
            # Migration 90a9631643d0: the files and questions of that thread.
            "fsodw2ccdc.chat_files",
            "fsodw2ccdc.chat_questions",
            # Migration a5c96ad8dc29 (FSO-a second worker-NVL stage 1): each later stage's session
            # data.
            "fsodw2nvl.stage_states",
            # Migration f4fdd2b47c3a: what a go-back reset, kept (append-only,
            # asserted in `test_stage_history_db.py`).
            "fsodw2nvl.stage_state_history",
            # Migration 891821dc080a: each workspace's one Purchasing Supervisor, for both
            # flows (it replaced the tables of 474dc94be8aa and 8006f238de2c).
            "dw2common.supervisors",
            # Migration f1896cd01a3d: each person's mails, «Hộp thư» of Purchasing.
            "dw2common.mailbox_mails",
            # Migration cbaca671b3cf: each model call, on its case.
            "fsodw2nvl.model_calls",
            # Migration e830608e3f83: «Tin nhắn»'s files and questions.
            "fsodw2nvl.chat_files",
            "fsodw2nvl.chat_questions",
            # Migration 9e51bbddf825: who holds each
            # line, and each person's the ERP login.
            "fsodw2nvl.line_holders",
            "fsodw2nvl.pic_profiles",
        ):
            # The count is irrelevant; being allowed to ask is the assertion.
            await conn.execute(sa.text(f"SELECT count(*) FROM {table}"))


# Migration 621864952a54. A context's schema is granted like the platform's.
_SALES_TABLES = (
    "sales.order_cases",
    "sales.order_revisions",
    "sales.order_lines",
    "sales.order_findings",
    "sales.quote_cases",
    "sales.messages",
    "sales.artifacts",
    "sales.source_served",
    "sales.worker_state",
    "sales.case_events",
    # Migration 63242ec52c4b: the PO layouts people map and decide.
    "sales.po_layouts",
    # Migration af89f3f5d27d: SO line writes proposed for the ERP.
    "sales.bravo_line_writes",
    # Migration 6afc8d5fc637 (91, 92): creates proposed for the ERP.
    "sales.bravo_creates",
    # Migration 0a78ca5e96d3: each message's processing job.
    "sales.processing_jobs",
    # Migration d2b1394c67b1: what the worker's follow-ups delivered.
    "sales.followup_deliveries",
    # Migration 511ef1b71dee: master-data imports.
    "sales.catalog_snapshots",
    "sales.catalog_import_files",
    "sales.catalog_rows",
    # Migration 42868d8c21c5: rule drafts from a company's template.
    "sales.rule_drafts",
    "sales.rule_draft_files",
    # Migration 1e3642372797: layout batches and their samples.
    "sales.po_layout_batches",
    "sales.po_layout_batch_files",
    # Migration 46af3f0a8b19 (Box B05.1): who is away.
    "sales.away_periods",
    # Migration d94bf01066d2: worked examples a customer's
    # SalesOrder rules are learned from.
    "sales.salesorder_examples",
    "sales.salesorder_example_files",
    # Migration e544ff20fad6: the stored mailbox, and the files
    # the drop lane has handled.
    "sales.mailbox_messages",
    "sales.mailbox_attachments",
    "sales.mailbox_files",
    # Migration c1c192e011e1: the quotations Sales sent and confirmed.
    "sales.recorded_quotations",
    # Migration bbf5aa95bf6f: the item codes Sales confirmed.
    "sales.recorded_convert_entries",
    "sales.recorded_customer_senders",
    "sales.outbound_mails",
    # Migration e0940c90ce04: the status assistant's sessions.
    "sales.assistant_sessions",
    "sales.assistant_turns",
    # Migration e41a53228108: the worker's messages in a case's
    # conversation.
    "sales.case_news",
    # Migration ff529d0b052b: answers rated "Chưa đúng".
    "sales.chat_answer_reviews",
    # Migration 0eed3dad098b: colleagues named in a case's chat.
    "sales.chat_mentions",
    # Migration 24736a5734f1: files attached in a case's chat.
    "sales.chat_files",
    # Migration 3fcedec4e4f1: a message's further order cases.
    "sales.message_cases",
    # Migration 7f3def432f82: the messages Sales sent the worker took up.
    "sales.sent_messages",
    # Migration c7d0730fcccd: a customer's change requests.
    "sales.change_requests",
    # Migration eac4fabdb31a: what a person kept of a model's
    # proposal.
    "sales.labelled_cases",
    # Migration efc46a50e75e: each step's threshold for what
    # applies itself.
    "sales.step_thresholds",
    # Migration e1b1e0cadb66: a proposed skill version's replay.
    "sales.skill_replays",
    # Migration a201f3d7ad6f: what a step read in shadow.
    "sales.shadow_readings",
    # Migration 711e8b760139: a customer's worked pairs.
    "sales.salesorder_pairs",
    # Migration 99ae8f7eb765: each customer's notation record.
    "sales.customer_notations",
    # Migration 7c6ad2350566 (03): every ERP export Sales
    # uploaded, and each order case's sales order read back.
    "sales.bravo_exports",
    "sales.bravo_export_files",
    "sales.order_bravo_read_backs",
    # Migration d533225350dd: what the cross-check lane did per
    # order version, and what a person then decided.
    "sales.order_cross_check_routes",
    # Migration c4cfe6bab216: a new customer's scanned PO
    # transcribed with no layout yet.
    "sales.message_transcriptions",
    # Migration 6a09a1895930: the Denial list at a new contact's first mail.
    "sales.denial_screenings",
    # Migration ec93052c070d: the steps the worker is running.
    "sales.run_steps",
    "sales.dw1_tries",
    # Migration 1a3adb4612fe: a customer's file password and rule.
    "sales.customer_file_passwords",
    # Migration 85b4d2fa927e (Box B53.3): the company's blank forms.
    "sales.company_forms",
)


async def test_the_application_writes_the_sales_tables_it_serves(db_urls: DatabaseUrls) -> None:
    """Asked of the catalog: the case tables take every verb, the records that
    are facts about the past take no UPDATE, and the case event log, every
    partition included, takes no UPDATE or DELETE, like the audit log."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            held = {
                (row.tbl, row.verb)
                for row in await conn.execute(
                    sa.text(
                        """
                        SELECT c.relname AS tbl, v.verb
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE'])
                            AS v(verb)
                        WHERE n.nspname = 'a context's AND c.relkind IN ('r', 'p')
                          AND has_table_privilege('dw_app', c.oid, v.verb)
                        """
                    )
                )
            }
    finally:
        await migrator.dispose()

    every = {"SELECT", "INSERT", "UPDATE", "DELETE"}
    for table in ("order_cases", "order_revisions", "order_lines", "order_findings"):
        assert {verb for tbl, verb in held if tbl == table} == every, table
    for table in (
        "quote_cases",
        "messages",
        "worker_state",
        "po_layouts",
        "processing_jobs",
        "catalog_snapshots",
        "rule_drafts",
        "salesorder_examples",
        # A layout batch is settled, applied and pruned in place (1e3642372797).
        "po_layout_batches",
        # A customer's notation is replaced and forgotten by people (99ae8f7eb765).
        "customer_notations",
        "bravo_exports",
        # A case's read-back is replaced by the next (7c6ad2350566).
        "order_bravo_read_backs",
        # An ERP write proposal is settled in place (af89f3f5d27d).
        "bravo_line_writes",
        # And a create's (6afc8d5fc637).
        "bravo_creates",
    ):
        assert {verb for tbl, verb in held if tbl == table} == every, table
    # An import's file and its parsed records are never updated,
    # nor is a template kept for a rule draft, nor a worked example's file.
    for table in (
        "catalog_import_files",
        "catalog_rows",
        "rule_draft_files",
        "salesorder_example_files",
        "bravo_export_files",
        "po_layout_batch_files",
    ):
        assert {verb for tbl, verb in held if tbl == table} == every - {"UPDATE"}, table
    for table in ("artifacts", "source_served", "followup_deliveries"):
        assert {verb for tbl, verb in held if tbl == table} == every - {"UPDATE"}, table
    # A quotation sent is a fact about the past (c1c192e011e1).
    assert {verb for tbl, verb in held if tbl == "recorded_quotations"} == {"SELECT", "INSERT"}
    # A code Sales confirmed is kept as confirmed (bbf5aa95bf6f).
    assert {verb for tbl, verb in held if tbl == "recorded_convert_entries"} == {
        "SELECT",
        "INSERT",
    }
    # A message's further cases are how it was processed (3fcedec4e4f1).
    assert {verb for tbl, verb in held if tbl == "message_cases"} == {"SELECT", "INSERT"}
    # A sent message's record is how it was processed (7f3def432f82).
    assert {verb for tbl, verb in held if tbl == "sent_messages"} == {"SELECT", "INSERT"}
    # A change request moves on line by line, and is never removed (c7d0730fcccd).
    assert {verb for tbl, verb in held if tbl == "change_requests"} == {
        "SELECT",
        "INSERT",
        "UPDATE",
    }
    # A mail Sales asked the worker to send moves on, and is never removed (c42ed45c73a2);
    # it moves through column grants only (`status`, `error`, `settled_at`), so
    # the signature stamped at the press is never rewritten (5a3dab06b5fe,
    # whose test in test_outbound_mails_db.py refuses each other column).
    assert {verb for tbl, verb in held if tbl == "outbound_mails"} == {"SELECT", "INSERT"}
    # A Denial list result is what the case owner found that day (6a09a1895930).
    assert {verb for tbl, verb in held if tbl == "denial_screenings"} == {"SELECT", "INSERT"}
    # A step the worker runs moves on through column grants only, and leaves
    # through `sales.prune_run_steps()` (ec93052c070d).
    assert {verb for tbl, verb in held if tbl == "run_steps"} == {"SELECT", "INSERT"}
    # the worker's tries on a case are counted on through column grants only, and
    # leave with their case by the foreign key (c51d7e0a9b34).
    assert {verb for tbl, verb in held if tbl == "dw1_tries"} == {"SELECT", "INSERT"}
    # A customer's file password is replaced, never deleted (1a3adb4612fe).
    assert {verb for tbl, verb in held if tbl == "customer_file_passwords"} == {
        "SELECT",
        "INSERT",
        "UPDATE",
    }
    # And a sender confirmed as a customer's (7f94b09d1905).
    assert {verb for tbl, verb in held if tbl == "recorded_customer_senders"} == {
        "SELECT",
        "INSERT",
    }
    # The status assistant's turns are appended; a session moves only its
    # `last_turn_at` and `last_read_at` (column grants, which
    # `has_table_privilege` does not count; bfe2d1aeadcd's test refuses its
    # case moving) and leaves through `sales.prune_assistant_sessions()` (e0940c90ce04).
    for table in ("assistant_sessions", "assistant_turns"):
        assert {verb for tbl, verb in held if tbl == table} == {"SELECT", "INSERT"}, table
    # the worker's messages in a case's conversation are appended, never rewritten,
    # and leave with their conversation by the foreign key (e41a53228108).
    assert {verb for tbl, verb in held if tbl == "case_news"} == {"SELECT", "INSERT"}
    # A rated answer's candidate is written, withdrawn while open and decided
    # through column grants (`note`, `status`, `decided_*`), never rewritten
    # otherwise (ff529d0b052b); `rating` is the turn's one column grant.
    assert {verb for tbl, verb in held if tbl == "chat_answer_reviews"} == {
        "SELECT",
        "INSERT",
        "DELETE",
    }
    # A colleague named in a case's chat is appended and never rewritten; it
    # leaves only with its turn, by the foreign key's cascade (0eed3dad098b).
    assert {verb for tbl, verb in held if tbl == "chat_mentions"} == {"SELECT", "INSERT"}
    # A file attached in a case's chat is settled by the worker through the
    # column grant, never deleted by the application: the prune removes it
    # (24736a5734f1).
    assert {verb for tbl, verb in held if tbl == "chat_files"} == {"SELECT", "INSERT"}
    # Stored mail and the files it came from, every partition:
    # what arrived is never rewritten or removed by the application.
    for prefix in ("mailbox_messages", "mailbox_attachments", "mailbox_files"):
        tables = {tbl for tbl, _ in held if tbl.startswith(prefix)}
        assert {prefix, f"{prefix}_default"} <= tables, prefix
        for table in tables:
            assert {verb for tbl, verb in held if tbl == table} == {"SELECT", "INSERT"}, table
    # Each step's threshold: the lane replaces it, never removes it.
    assert {verb for tbl, verb in held if tbl == "step_thresholds"} == {
        "SELECT",
        "INSERT",
        "UPDATE",
    }
    # What a person kept of a model's proposal, every partition:
    # a decision is a fact about the past.
    labelled = {tbl for tbl, _ in held if tbl.startswith("labelled_cases")}
    assert {"labelled_cases", "labelled_cases_default"} <= labelled
    for table in labelled:
        assert {verb for tbl, verb in held if tbl == table} == {"SELECT", "INSERT"}, table
    # A cross-check route is decided once and never removed.
    assert {verb for tbl, verb in held if tbl == "order_cross_check_routes"} == {
        "SELECT",
        "INSERT",
        "UPDATE",
    }
    # A new customer's scan transcription: replaced when its
    # message is processed again, never rewritten (c4cfe6bab216).
    assert {verb for tbl, verb in held if tbl == "message_transcriptions"} == {
        "SELECT",
        "INSERT",
        "DELETE",
    }
    # A proposed skill version's replay: a fact about one version.
    assert {verb for tbl, verb in held if tbl == "skill_replays"} == {"SELECT", "INSERT"}
    # A shadow reading is taken (deleted) when labelled, never rewritten.
    assert {verb for tbl, verb in held if tbl == "shadow_readings"} == {
        "SELECT",
        "INSERT",
        "DELETE",
    }
    # A customer's worked pair: a PO and the file the case owner made,
    # never changed; withdrawn by a person or dropped past the tenant's term.
    assert {verb for tbl, verb in held if tbl == "salesorder_pairs"} == {
        "SELECT",
        "INSERT",
        "DELETE",
    }
    event_tables = {tbl for tbl, _ in held if tbl.startswith("case_events")}
    assert {"case_events", "case_events_default"} <= event_tables
    for table in event_tables:
        assert {verb for tbl, verb in held if tbl == table} == {"SELECT", "INSERT"}, table


async def test_dw2s_stored_mail_is_append_only_on_every_partition(
    db_urls: DatabaseUrls,
) -> None:
    """Migration 32c1f04b76d6: the schema's default privileges give every verb,
    so the migration REVOKEs UPDATE and DELETE by name, and the partition
    function withholds them from each month it makes. Asked of the catalog,
    after a month has been made."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.begin() as conn:
            await conn.execute(sa.text("SELECT platform.ensure_time_partitions(1)"))
        async with migrator.connect() as conn:
            held = {
                (row.tbl, row.verb)
                for row in await conn.execute(
                    sa.text(
                        """
                        SELECT c.relname AS tbl, v.verb
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE'])
                            AS v(verb)
                        WHERE n.nspname = 'purchasing' AND c.relkind IN ('r', 'p')
                          AND starts_with(c.relname, 'mailbox_')
                          AND has_table_privilege('dw_app', c.oid, v.verb)
                        """
                    )
                )
            }
    finally:
        await migrator.dispose()

    for prefix in ("mailbox_messages", "mailbox_attachments", "mailbox_files"):
        tables = {tbl for tbl, _ in held if tbl.startswith(prefix)}
        # The parent, DEFAULT, and at least this month's.
        assert len(tables) >= 3 and {prefix, f"{prefix}_default"} <= tables, prefix
        for table in tables:
            assert {verb for tbl, verb in held if tbl == table} == {"SELECT", "INSERT"}, table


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


async def test_dws_copy_of_bravo_is_marked_never_deleted(db_urls: DatabaseUrls) -> None:
    """Migration ffd0c95da906: the copy of the ERP's read
    tables and its cursors take SELECT, INSERT and UPDATE; a row the ERP
    deleted is marked gone, so the application holds no DELETE."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            held = {
                (row.tbl, row.verb)
                for row in await conn.execute(
                    sa.text(
                        """
                        SELECT c.relname AS tbl, v.verb
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE'])
                            AS v(verb)
                        WHERE n.nspname = 'bravo' AND c.relname LIKE 'mirror_%'
                          AND has_table_privilege('dw_app', c.oid, v.verb)
                        """
                    )
                )
            }
    finally:
        await migrator.dispose()
    for table in ("mirror_rows", "mirror_cursors"):
        assert {verb for tbl, verb in held if tbl == table} == {"SELECT", "INSERT", "UPDATE"}, table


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


async def test_a_chat_file_is_settled_through_its_settling_columns_only(
    db_urls: DatabaseUrls,
) -> None:
    """Migration 24736a5734f1. `dw_app` reads and inserts
    a file attached in a case's chat and updates only what settles it
    (`state`, `reason`, `text`, `content`, `settled_at`) and, since
    e634c4ab2d12, where its bytes are (`object_key`,
    written by the copy lane and cleared on refusal): never whose it is
    (`uploaded_by` decides who may download it), which case it is on, its
    name, size or hash. Column grants, which `has_table_privilege` does not
    count. Asked of the catalog."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def column(col: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_column_privilege('dw_app', :t, :col, 'UPDATE')"),
                        {"t": "sales.chat_files", "col": col},
                    )
                )

            for col in ("state", "reason", "text", "content", "settled_at", "object_key"):
                assert await column(col), col
            for col in (
                "id",
                "tenant_id",
                "workspace_id",
                "case_kind",
                "case_id",
                "uploaded_by",
                "uploaded_at",
                "name",
                "size_bytes",
                "sha256",
            ):
                assert not await column(col), col
    finally:
        await migrator.dispose()


async def test_a_mail_attachments_key_is_written_only_through_its_function(
    db_urls: DatabaseUrls,
) -> None:
    """Migration c3cd8f7d444a. `sales.mailbox_attachments`
    stays append-only: `dw_app` holds no UPDATE, not even of `object_key`, and
    runs `sales.keep_mailbox_attachment_key()`, which nobody else may run."""
    signature = "sales.keep_mailbox_attachment_key(text, timestamp with time zone, text, text)"
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            update = await conn.scalar(
                sa.text(
                    "SELECT has_column_privilege('dw_app', 'sales.mailbox_attachments',"
                    " 'object_key', 'UPDATE')"
                )
            )
            app_runs = await conn.scalar(
                sa.text("SELECT has_function_privilege('dw_app', :f, 'EXECUTE')"),
                {"f": signature},
            )
            public_runs = await conn.scalar(
                sa.text(
                    "SELECT bool_or(a.grantee = 0) FROM pg_proc p,"
                    " aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a"
                    " WHERE p.oid = CAST(:f AS regprocedure) AND a.privilege_type = 'EXECUTE'"
                ),
                {"f": signature},
            )
    finally:
        await migrator.dispose()

    assert (update, app_runs, public_runs) == (False, True, False)


@pytest.mark.parametrize(
    ("table", "signature"),
    [
        ("sales.catalog_import_files", "sales.keep_catalog_import_file_key(uuid, text)"),
        ("sales.rule_draft_files", "sales.keep_rule_draft_file_key(uuid, text)"),
        ("sales.bravo_export_files", "sales.keep_bravo_export_file_key(uuid, text)"),
        (
            "sales.salesorder_example_files",
            "sales.keep_salesorder_example_file_key(uuid, text, text)",
        ),
        (
            "purchasing.mailbox_attachments",
            "purchasing.keep_mailbox_attachment_key(text, timestamp with time zone, text, text)",
        ),
    ],
)
async def test_a_kept_files_key_is_written_only_through_its_function(
    db_urls: DatabaseUrls, table: str, signature: str
) -> None:
    """Migration 598c06fee07e. Each append-only table holding a
    file stays append-only: `dw_app` holds no UPDATE, not even of
    `object_key`, and runs the table's own key function, which nobody else
    may run."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            update = await conn.scalar(
                sa.text("SELECT has_column_privilege('dw_app', :t, 'object_key', 'UPDATE')"),
                {"t": table},
            )
            app_runs = await conn.scalar(
                sa.text("SELECT has_function_privilege('dw_app', :f, 'EXECUTE')"),
                {"f": signature},
            )
            public_runs = await conn.scalar(
                sa.text(
                    "SELECT bool_or(a.grantee = 0) FROM pg_proc p,"
                    " aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a"
                    " WHERE p.oid = CAST(:f AS regprocedure) AND a.privilege_type = 'EXECUTE'"
                ),
                {"f": signature},
            )
    finally:
        await migrator.dispose()

    assert (update, app_runs, public_runs) == (False, True, False)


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


async def test_the_bravo_replays_are_read_and_appended_only(db_urls: DatabaseUrls) -> None:
    """Migration 071c468d792b: the `bravo_watch` lane keeps
    each replay of the recorded saves; nothing rewrites or removes one."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:
            held = {
                verb
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
                if await conn.scalar(
                    sa.text("SELECT has_table_privilege('dw_app', 'bravo.watch_replays', :v)"),
                    {"v": verb},
                )
            }
    finally:
        await migrator.dispose()
    assert held == {"SELECT", "INSERT"}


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


async def test_an_away_period_is_written_once_and_only_withdrawn(
    db_urls: DatabaseUrls,
) -> None:
    """Migration 46af3f0a8b19 (Box B05.1). `dw_app` reads and writes a
    period and changes only its withdrawal, never whose it is, its days or
    who said it; it never deletes one (withdrawn, never removed)."""
    migrator = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with migrator.connect() as conn:

            async def table(verb: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_table_privilege('dw_app', :t, :verb)"),
                        {"t": "sales.away_periods", "verb": verb},
                    )
                )

            async def column(col: str) -> bool:
                return bool(
                    await conn.scalar(
                        sa.text("SELECT has_column_privilege('dw_app', :t, :col, 'UPDATE')"),
                        {"t": "sales.away_periods", "col": col},
                    )
                )

            for verb in ("SELECT", "INSERT"):
                assert await table(verb), verb
            for verb in ("UPDATE", "DELETE", "TRUNCATE"):
                assert not await table(verb), verb
            for col in ("withdrawn_by", "withdrawn_at"):
                assert await column(col), col
            for col in ("tenant_id", "workspace_id", "user_id", "starts_on", "ends_on", "set_by"):
                assert not await column(col), col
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


@pytest.mark.parametrize(
    "table",
    [
        "fsodw2nvl.case_messages",
        "fsodw2ccdc.case_messages",
        "fsodw2nvl.chat_files",
        "fsodw2ccdc.chat_files",
    ],
)
async def test_a_case_threads_message_is_never_rewritten(db_urls: DatabaseUrls, table: str) -> None:
    """Migrations 0d26773da7ff (NVL) and 56dc707b0db5 (CCDC): a case's thread is
    append-only, and so, since e830608e3f83 (NVL) and 90a9631643d0
    (CCDC), is each file a person attached in it. UPDATE is REVOKEd, because the schema's default
    privileges would grant it; DELETE stays for the case's own lifecycle."""
    engine = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            held = {
                verb
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE")
                if (
                    await conn.execute(
                        sa.text("SELECT has_table_privilege('dw_app', :t, :v)"),
                        {"t": table, "v": verb},
                    )
                ).scalar_one()
            }
    finally:
        await engine.dispose()
    assert held == {"SELECT", "INSERT", "DELETE"}


@pytest.mark.parametrize("table", ["dw2common.supervisors"])
async def test_a_workspace_s_supervisor_is_replaced_never_deleted(
    db_urls: DatabaseUrls, table: str
) -> None:
    """Migration 891821dc080a (after 8006f238de2c, and 474dc94be8aa, one table each
    for NVL and CCDC): `dw_app`
    chooses and replaces the workspace's Supervisor; DELETE is REVOKEd,
    because the schema's default privileges would grant it. A row goes with
    its membership, workspace or tenant, by cascade."""
    engine = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            held = {
                verb
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE")
                if (
                    await conn.execute(
                        sa.text("SELECT has_table_privilege('dw_app', :t, :v)"),
                        {"t": table, "v": verb},
                    )
                ).scalar_one()
            }
    finally:
        await engine.dispose()
    assert held == {"SELECT", "INSERT", "UPDATE"}


@pytest.mark.parametrize("table", ["fsodw2nvl.line_holders", "fsodw2nvl.pic_profiles"])
async def test_a_workspace_s_line_holders_and_logins_are_changed_and_cleared(
    db_urls: DatabaseUrls, table: str
) -> None:
    """Migration 9e51bbddf825: `dw_app` gives a
    line, moves it, leaves it unheld, and clears an ERP login, each audited
    by the adapter: all four verbs, granted by the migration itself."""
    engine = create_async_engine(db_urls.migrator, poolclass=NullPool)
    try:
        async with engine.connect() as conn:
            held = {
                verb
                for verb in ("SELECT", "INSERT", "UPDATE", "DELETE")
                if (
                    await conn.execute(
                        sa.text("SELECT has_table_privilege('dw_app', :t, :v)"),
                        {"t": table, "v": verb},
                    )
                ).scalar_one()
            }
    finally:
        await engine.dispose()
    assert held == {"SELECT", "INSERT", "UPDATE", "DELETE"}
