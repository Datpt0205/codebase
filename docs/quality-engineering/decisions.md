# Quality engineering decisions

Each: the decision, why, and what would change it.

**QE-01 One harness over existing suites, not a new framework.**
`scripts/qa.py` runs commands the repository already has (Makefile, CI) and
records them. A new framework would be a second answer to "how is X tested".
Revisit: never for the suites; only the bookkeeping grows.

**QE-02 No QA skill pack vendored.** The local rules and review skills are
more specific than any candidate; the best pack found (petrkindlmann/qa-skills,
MIT) teaches auto-repair the healing rule forbids. Details:
`.claude/skills/quality-engineering/references/skill-registry.md`. Revisit:
a specific gap a single upstream skill fills, vendored with `skills-lock.json`.

**QE-03 Neither Promptfoo nor DeepEval.** `evals/` already has versioned
datasets with enforced security categories, deterministic graders and
recorded replay. Revisit: generated adversarial cases (Promptfoo red-team)
once a generator model can run on fictional data locally.

**QE-04 Schemathesis, GET only.** It finds 5xx and schema drift over every
path no hand test enumerates. Writes are left out because a write fuzz
creates rows; it needs a throwaway stack. Pinned, run by `uvx`, no lockfile
change.

**QE-05 k6 for performance, opt-in, allowlisted targets.** A first baseline
on health and readiness; thresholds provisional. Targets limited to
localhost (`PERF_HOSTS` in `scripts/qa.py`): a stack the tester started.

**QE-06 Same pins as CI for shared tools** (gitleaks via its image, bandit,
pip-audit). Semgrep added as advisory until its findings are triaged; trivy
stays in CI's container job (it needs the built images).

**QE-07 Exit 3 for UNKNOWN.** A lane with a BLOCKED or NOT_RUN mandatory
suite is neither green nor a failure of the code.

**QE-08 Evidence in `build/qa/`, already gitignored, last 30 runs kept.**
Logs and text reports masked; binary artifacts not, hence fictional data.
No Allure server, no upload.

**QE-09 No live-model lane yet.** `scripts/run_evals.py` here replays recorded
answers only; a lane that repeats model steps on a live model, with a pass
rate and its n, comes with a `--live` mode in the eval runner. Until then a
model's accuracy is not measured by this harness, and a report says so.
