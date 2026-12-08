# Quality policy

What "tested" means in this repository. `CLAUDE.md` is the architecture of
record and wins; this file says how quality is shown, and the
`quality-engineering` skill says how to do it.

## Principles

1. **Evidence, not assertion.** A claim of PASS names a run
   (`build/qa/<run-id>/`) and its commit. No run id, no claim.
2. **Unknown is not pass.** A mandatory check that did not run (BLOCKED: its
   precondition is missing; NOT_RUN: opt-in, or nothing collected) makes the
   lane UNKNOWN. A release with an UNKNOWN lane is not ready.
3. **Every check can fail.** A new gate is shown red once on a controlled
   failure, then green (`failure-modes.md` #3).
4. **Healing never weakens.** A selector or a setup may be repaired; an
   assertion, an expected value, a skip or a timeout is not the place to make
   a red test green (`.claude/rules/quality-engineering.md`).
5. **Safety invariants before metrics.** Tenant isolation, approval gates,
   no unauthorised effect, injection resistance and abstention are 100 % or a
   defect. Model accuracy is a rate with its n, reported beside them, never
   instead.
6. **Fictional data, no effects.** No real customer data in tests or
   evidence; no ERP write, no outbound mail, no production target.
7. **Existing suites first.** The harness runs what the repository already
   runs, at the same pins; a new tool earns its place by a gap it closes
   (`docs/quality-engineering/decisions.md`).

## Gates

| Lane              | When                                            | Mandatory to pass                                                                 |
| ----------------- | ----------------------------------------------- | --------------------------------------------------------------------------------- |
| `make qa-smoke`   | before a commit                                 | harness, invariants, architecture, migration chain, platform evals, design checks |
| `make qa-pr`      | every merge request (suites from the diff)      | everything it selects                                                             |
| `make qa-full`    | nightly, on a server                            | CI's checks + DB invariants + integration + security                              |
| `make qa-release` | a release candidate, on a server with the stack | all of `full` + browser, API fuzz, performance                                    |

Exit codes: 0 PASS, 1 FAIL, 3 UNKNOWN. Thresholds that came from a first
measurement (k6 p95) are provisional and say so.

## Defects

Every product defect found goes to `docs/quality-engineering/defects.yaml`
with a repro, expected and actual, a cause written as a hypothesis, and the
regression test that will go red without the fix. Harness defects are kept
apart (`kind: harness`). Fixes happen when someone asked for them; the same
lane is rerun after.

## Release recommendation

GO only from a `release` run whose every mandatory suite passed. Otherwise
NO-GO (a failure) or UNKNOWN (something mandatory did not run), with the
list. An external system QA cannot reach (a customer's ERP) is BLOCKED and
stays a named risk until a person tests it on that system's test instance.

## Where things are

- Workflow: `.claude/skills/quality-engineering/`
- Rules for tests: `.claude/rules/quality-engineering.md`
- Independent reviewer: `.claude/agents/qa-reviewer.md`
- Harness: `scripts/qa.py`, `make qa-*`
- Coverage matrix, decisions, defects: `docs/quality-engineering/`
