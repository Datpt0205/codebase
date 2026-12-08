# Evidence and reporting

## The run manifest (`build/qa/<run-id>/manifest.json`, schema `dw-qa-run/1`)

run id (`<UTC time>-<lane>-<commit8>`), lane, commit, branch, dirty tree,
base (pr lane), environment (OS, CI or not, profile, API and web URLs), tool
versions and pins, start, finish, duration, and per suite: name, mandatory,
status (PASS, FAIL, BLOCKED, NOT_RUN), reason, steps (the exact commands),
exit code, counts (from JUnit, or datasets and cases from the evals),
duration, evidence paths. Then the verdict (PASS, FAIL, UNKNOWN), the exit
code and what was redacted.

Beside it: `summary.md` (the table a person reads), `junit.xml` (one case per
suite, for a CI widget), and per suite `output.log` plus whatever the tool
wrote (pytest/vitest/Playwright JUnit, Playwright HTML and traces, SARIF,
k6 summary, eval summaries). `build/qa/latest-<lane>.txt` names the newest
run of each lane; `make qa-report` builds `build/qa/report.md` from those and
the defect register. The last 30 runs are kept.

`build/` is gitignored: evidence is never committed. Logs and text reports
are masked (secret-named env values, bearer tokens, JWTs, DSN passwords,
e-mail addresses); binary artifacts (traces, screenshots) are not, which is
one more reason inputs are fictional.

## Statuses, honestly

- PASS: the command ran and exited 0.
- FAIL: it ran and did not, or timed out.
- BLOCKED: a precondition did not hold (no database, no stack, no Docker, no
  server); the reason is the precondition.
- NOT_RUN: opt-in and not asked for, or nothing collected.

A lane with a BLOCKED or NOT_RUN mandatory suite is UNKNOWN (exit 3), never
PASS. Do not rerun a suite with its precondition removed to make it green.

## Defects (`docs/quality-engineering/defects.yaml`)

id, title, kind (product or harness), severity, status (open, fixed,
wontfix, needs-decision), requirement, found (where, when, by what), repro,
expected, actual, artifacts (local paths), cause (a hypothesis until
proven), regression test. Fictional data only.

## What a person gets at the end

1. What changed and the risks it carries.
2. What ran: lane, run id, commit, counts, each suite's status.
3. What did not run, and why (BLOCKED with the precondition, NOT_RUN with
   the opt-in).
4. Defects found, new and known, by severity; product separate from
   harness.
5. Release recommendation: GO only from a release lane with every mandatory
   suite PASS; otherwise NO-GO (failures) or UNKNOWN (not run), stated as such.
6. Next steps and what needs a decision from the product's owner.

No number without its run id, no "all green" over a lane that had BLOCKED
suites, no score in place of evidence.
