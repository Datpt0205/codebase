---
name: quality-engineering
description: The test-and-evidence workflow for this repository - deciding what a change puts at risk, which existing suites prove it, running them through `scripts/qa.py` lanes, and reporting PASS/FAIL/BLOCKED/NOT_RUN with evidence and defects. Use when asked to test, verify, QA, check release readiness, add or repair a test, triage a failing or flaky suite, run evals, or write a quality report. Not for designing a screen (product-design-engineering) or a security review of one feature (reviewing-feature-security), which it calls.
---

# Quality engineering in this repository

The suites already exist; this skill is how to choose, run and report them.
The harness (`scripts/qa.py`, `make qa-<lane>`) runs only commands the
repository already has, writes evidence to `build/qa/<run-id>/`, and exits
red on a mandatory failure. QUALITY.md is the policy; this is the workflow.

## The loop

1. **Change -> risk.** Read the diff. Name what could break for whom: a
   tenant boundary, an approval gate, an external write, a model step, a screen.
   `references/strategy.md` maps areas to risks;
   `docs/quality-engineering/coverage-matrix.md` maps risks to suites.
2. **Select suites.** `make qa-pr` picks from the diff (rules in
   `scripts/qa.py` `PR_RULES`). Add lanes the risk needs: `qa-db` for a
   migration or RLS, `qa-ai` for a prompt, tool spec, skill or grader,
   `qa-ui` for a screen, `qa-api` for a route, `qa-security` for a
   dependency or container.
3. **Expected outcomes first, independently.** Write what PASS must look like
   before running: the count, the refused call, the 404 for another tenant.
   An expected value copied from the code's own output proves nothing.
4. **Isolated data.** Integration suites create their own database
   (`tests/support/pg_test_db.py`); evals read `evals/fixtures`; browser
   specs use the seeded demo personas. Fictional data only: no customer
   document in a test, a fixture, a log or a prompt.
5. **Execute** through the harness so the run is recorded.
6. **Evidence.** `build/qa/<run-id>/summary.md` and `manifest.json`; native
   reports beside them. Cite the run id, never "tests pass".
7. **Classify each failure** before touching anything:
    - product defect -> `docs/quality-engineering/defects.yaml` (id, severity,
      repro, expected/actual, cause as a hypothesis, regression test);
    - harness or test defect (wrong selector, stale fixture, missing
      precondition) -> fix the harness/test, say so in the report;
    - environment (no database, no stack, Tailscale down) -> BLOCKED with the
      reason, never PASS;
    - flaky -> rerun the one test three times, record n and passes, open a
      defect; never retry until green.
8. **Report** in the shape of `references/reporting.md`: what ran, what did
   not and why, defects, risks, release recommendation.
9. **Fix only when authorised** (the person asked for the fix, or the
   failure is in the harness itself), then **rerun** the same lane and show
   red -> green.
10. **Release recommendation** from the release lane only: GO needs every
    mandatory suite PASS. Any BLOCKED or NOT_RUN mandatory suite means
    readiness UNKNOWN, said in those words.

## Healing a test: what is allowed

Allowed: a selector that moved (same element, same role and name), a
missing wait for a state the product really reaches, setup data the test
forgot, a precondition the harness should have checked.

Never: loosening an assertion, changing an expected value to the observed
one, adding `skip`/`xfail`/`.only`/`test.fixme`, raising a timeout to hide a
hang, catching the error, deleting the test. Any of these turns a defect
into a green build (`failure-modes.md` #3). If the product changed on
purpose, the person who decided says so and the expected value changes with
a reason in the commit.

## Every new check proves it can fail

A new gate, test or grader ships with a run where it is red: mutate the
guarded line (or feed the bad input) outside product code, watch the suite
fail through the harness, restore, watch it pass. Record both run ids.

## Where to read next

| Topic                                              | Reference                          |
| -------------------------------------------------- | ---------------------------------- |
| Risk areas, lanes, what each suite proves          | `references/strategy.md`           |
| Screens: reuse the design harness, browser specs   | `references/ui-ux.md`              |
| API boundary, contracts, database, RLS, migrations | `references/api-data.md`           |
| Integration, queues, idempotency, performance      | `references/system-performance.md` |
| Security scanners and their pins                   | `references/security.md`           |
| Models, prompts, tools, evals                      | `references/ai-evaluation.md`      |
| Run manifest, evidence, defects, the report        | `references/reporting.md`          |
| Skills and tools considered, installed, rejected   | `references/skill-registry.md`     |

The independent reviewer is the `qa-reviewer` agent (`.claude/agents/`): it
challenges a test plan or a report and changes nothing.
