# Strategy: risk first, existing suites, lanes

## Risk areas, highest first

| Risk                                                | Why it is high here                                                          | Where it is proven                                                                                               |
| --------------------------------------------------- | ---------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------- |
| One tenant reads or writes another's data           | many customers on one deployment; RLS is the only owner                      | `test_rls_coverage.py` (catalog, partitions included), cross-tenant integration tests, eval `cross_tenant` cases |
| An effect happens without its approval              | critical effects need approval; the executor is the last line                | `test_executor.py`, approval integration tests                                                                   |
| A model's output acts or reaches a person unchecked | LLM output is validated into schemas; prose is released only after its check | eval datasets (`prompt_injection`, `missing_evidence`), `released` streaming tests                               |
| A migration breaks the chain or a grant             | one chain, many authors; privileges are schema                               | `test_migration_heads.py`, `test_privileges.py`                                                                  |
| A declared feature nobody reaches                   | found 10 times (failure-modes #1)                                            | reachability tests, `checking-reachability` skill                                                                |
| A screen hides its state or leaks a value           | operational UI under deadlines                                               | design harness (vitest), `e2e/` specs, axe                                                                       |
| A dependency with a known hole                      | public repo, on-premises customer                                            | pip-audit, pnpm audit, trivy (CI images)                                                                         |

## Lanes (`make qa-<lane>`, `scripts/qa.py --list`)

| Lane                                | Purpose                                                                                                | Cost                                   |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------ | -------------------------------------- |
| `smoke`                             | before any commit: harness, invariants, architecture, migration chain, platform evals, design checks   | minutes, no services                   |
| `pr`                                | chosen from the diff vs `QA_BASE` (default `origin/main`)                                              | minutes to an hour                     |
| `slice`                             | the thin vertical slice: critical business test, evals, DB invariants, API fuzz, a11y, static security | needs local postgres, API and web      |
| `db`, `api`, `ui`, `security`, `ai` | one dimension each                                                                                     | varies                                 |
| `performance`                       | k6 on an approved isolated target (opt-in `QA_PERF=1`)                                                 | 30 s                                   |
| `full`                              | everything CI runs plus the DB and security lanes                                                      | hours: run on a server, not the laptop |
| `release`                           | `full` with browser, API fuzz and performance mandatory                                                | a release candidate                    |

`full` and `release` include `py-unit-all` and `py-integration-all`: on a
laptop with little memory, run them on a server.

## What a suite cannot see

Each suite proves its own claim. The unit suite cannot see the database's
policies; the DB suite cannot see the screen; evals replay recorded model
answers and cannot see today's model; the browser specs see the seeded demo
data, not a customer's volume. Name the gap in the report rather than
stretching a PASS over it (`failure-modes.md` #0).

## Data

Fictional only: each context's mock adapters and seeded personas,
`evals/fixtures`. A customer's real data never enters a test, a fixture,
evidence or a prompt. An external system of record is never written: a fake
and the contract tests stand in; the real integration is BLOCKED for QA.
