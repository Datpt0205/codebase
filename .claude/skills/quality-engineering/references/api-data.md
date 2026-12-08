# API boundary and database

## API

- **Snapshot:** `api-snapshot` runs `scripts/generate_contracts.py --check`:
  the committed `contracts/openapi/openapi.json` matches the
  routes. A route change regenerates it (`make generate-contracts`).
- **Fuzz (Schemathesis, pinned `schemathesis==4.35.1`, run with `uvx`):**
  `api-fuzz` reads the committed OpenAPI, sends **GET only**, skips `/dev/`
  and `/setup`, signs in as a seeded dev persona (`QA_FUZZ_SUBJECT`, default
  `dev|an.nguyen`, a token from `scripts/issue_dev_token.py`), checks no 5xx
  and schema conformance, 5 examples per operation. It needs an API in dev
  auth mode on `QA_API_URL`; against anything else it is BLOCKED. Writes are
  not fuzzed: a POST fuzz creates rows, and the only safe target for that is
  a throwaway stack started for it (not done yet).
- **Authorization** is tested where the mutation happens: a route test that
  calls the endpoint as the wrong role or tenant and expects the refusal,
  and "not yours" answers like "never existed" (CLAUDE.md). A hidden button
  is not a test.

## Database

- `db-invariants` runs on a database the suite creates
  (`tests/support/pg_test_db.py`), never the dev database:
    - `test_rls_coverage.py`: every tenant table and partition has RLS enabled
      and forced, every policy reads the tenant setting, an unscoped connection
      reads nothing (asks `pg_class`, not migration text);
    - `test_privileges.py`: grants ship with the migration;
    - `test_approval_visibility.py`: who sees which approval.
- `migrations-linear`: one alembic head, no reused revision id.
- `py-integration-all` is the whole integration suite (Postgres, Qdrant,
  Valkey, S3); it belongs on a server.
- Negative cross-tenant tests are mandatory for any new tenant table (the
  commit gate asks).

## External systems of record

No access, and none assumed. The write boundary is the context's gateway
contract and its fake; tests prove a write waits for its approval and is
refused when its kind is off. A real write to a customer's system in a test is
a defect in the test.
