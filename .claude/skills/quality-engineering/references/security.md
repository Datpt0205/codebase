# Security checks

Most of this already runs in CI; the harness runs the same tools at the
same pins so a local or server run means what CI means.

| Suite             | Tool, pin                                                                   | Same as CI                                                                                   | Mandatory                                                           |
| ----------------- | --------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| `secrets`         | gitleaks `v8.24.3` (Docker image), full history, redacted, SARIF            | yes (binary in CI)                                                                           | yes                                                                 |
| `sast-python`     | `uvx bandit@1.8.6 -ll` on every `src`                                       | yes                                                                                          | yes                                                                 |
| `deps-python`     | `uvx pip-audit@2.9.0` on `uv export --all-extras`                           | yes                                                                                          | yes                                                                 |
| `deps-node`       | `pnpm audit --audit-level high`                                             | yes                                                                                          | yes                                                                 |
| `sast-semgrep`    | `semgrep/semgrep:1.188.0`, `p/python p/typescript p/react`, `--metrics=off` | no (new)                                                                                     | advisory until its first findings are triaged                       |
| image scan        | trivy `HIGH,CRITICAL --ignore-unfixed` on built images                      | CI `containers` job                                                                          | not in the harness (needs the images built)                         |
| public-repo guard | `scripts/check_public_repo.py` (deny-list outside git)                      | pre-commit and the commit gate; CI once the repository holds a `PUBLIC_REPO_DENYLIST` secret | not in the harness: the deny-list lives with the repository's owner |

A pin changed here is changed in `.github/workflows/ci.yml` in the same
commit, or the harness and CI disagree on what passing
means (`failure-modes.md` #2).

The judgement half stays with the skills: `reviewing-feature-security` for
the six trust boundaries and their negative tests,
`reviewing-deployment-security` for what a profile exposes. Active scans (a
DAST, a fuzz with writes) only against a container the tester started on
a server set aside for it, bounded and gentle.

Findings: a real vulnerability is a defect in `defects.yaml` with its
advisory id; a false positive is suppressed in the tool's own ignore file
with the reason, never by lowering the severity gate.
