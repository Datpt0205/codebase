---
paths:
    - "**/tests/**"
    - "apps/web/e2e/**"
    - "apps/web/**/__tests__/**"
    - "evals/**"
    - "packages/python/*/src/*/testing/**"
    - "scripts/qa.py"
    - "tests/**"
    - "docs/quality-engineering/**"
---

# Tests and evidence: what may not happen to them

Loaded when a test, an eval, a fixture or the harness is touched. The
workflow is the `quality-engineering` skill; this file is the short list of
what a change to a test must never do. `failure-modes.md` #3 ("a test that
cannot fail", found 4 times) is why it exists.

1. **No weakened assertion to get green.** Never change an expected value to
   the observed one, loosen a matcher, raise a timeout over a hang, catch the
   error, or add `skip`, `xfail`, `.only`, `test.fixme`, `--deselect`. A
   product change that moves an expected value is decided by a person and
   says so in the commit.
2. **A new check is shown red once.** Break what it guards (outside product
   code, or by feeding the bad input), run it, watch it fail, restore. A
   suite that passes on its first run is a reason to check it.
3. **Fictional data only.** No customer document, real mail, customer,
   person or ERP row in a test, fixture, recording or evidence.
4. **No external effect.** No ERP write, no outbound mail, no call to a
   provider other than the configured live model in an opt-in lane.
5. **BLOCKED is not PASS.** A suite whose precondition is missing reports
   BLOCKED with the reason; never remove the precondition to make it run
   green, and never report a lane PASS with a mandatory suite not run.
6. **Evidence stays out of git.** Reports go to `build/qa/` (ignored);
   nothing with a secret or a person's data is committed.
7. **One owner per pin.** A tool version in `scripts/qa.py` that CI also
   runs changes in `.github/workflows/ci.yml` in the same commit.
