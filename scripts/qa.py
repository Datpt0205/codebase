"""Quality harness: run the repository's own suites by lane and keep the evidence.

Usage (from the repository root; `make qa-<lane>` loads `.env` first):
    uv run python scripts/qa.py <lane>                # smoke, pr, slice, full, ui, api, db,
                                                      # security, ai, performance, release
    uv run python scripts/qa.py pr --base origin/main # suites chosen from what changed
    uv run python scripts/qa.py --list                # every lane and its suites
    uv run python scripts/qa.py report                # latest run per lane + open defects

This is not a test framework. Every suite is a command the repository already
runs (Makefile, `.github/workflows/ci.yml`), with the same
pins; the harness only decides which ones a lane runs, whether their
preconditions hold, and records what happened. Evidence goes to
`build/qa/<run-id>/` (gitignored): `manifest.json`, `summary.md`, one log per
suite with secrets masked, native reports (JUnit, SARIF, Playwright HTML), and
`junit.xml` with one case per suite.

Statuses: PASS, FAIL, BLOCKED (a precondition does not hold: no database, no
stack, no tool), NOT_RUN (opt-in and not asked for, or nothing to run).
Exit code: 0 every mandatory suite passed; 1 a mandatory suite failed; 3 none
failed but a mandatory one was BLOCKED or NOT_RUN, so readiness is UNKNOWN;
2 usage. An advisory suite's result is recorded and never changes the exit.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fnmatch import fnmatch
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

REPO = Path(__file__).resolve().parents[1]
EVIDENCE_ROOT = REPO / "build" / "qa"
DEFECTS = REPO / "docs" / "quality-engineering" / "defects.yaml"
KEEP_RUNS = 30
SCHEMA = "dw-qa-run/1"

PASS, FAIL, BLOCKED, NOT_RUN = "PASS", "FAIL", "BLOCKED", "NOT_RUN"

# Pins. The ones CI also runs are the same versions as ci.yml;
# a bump changes both (failure-modes.md #2: the second copy is named here).
GITLEAKS_IMAGE = "zricethezav/gitleaks:v8.24.3"  # ci.yml: gitleaks 8.24.3
BANDIT = "bandit@1.8.6"  # ci.yml
PIP_AUDIT = "pip-audit@2.9.0"  # ci.yml
SEMGREP_IMAGE = "semgrep/semgrep:1.188.0"
SCHEMATHESIS = "schemathesis==4.35.1"
K6_IMAGE = "grafana/k6:1.8.3"

# Scanners share a laptop or a server with other work: bounded, always.
DOCKER_LIMITS = "--memory 4g --cpus 2"
BANDIT_DIRS = "apps/api/src apps/docgen/src apps/worker/src packages/python/*/src"
PERF_HOSTS = ("localhost", "127.0.0.1")


# --------------------------------------------------------------------- suites --


@dataclass(frozen=True)
class Suite:
    """One existing check, as the shell runs it. `steps` run in order under
    `bash -eo pipefail`; the first failing step fails the suite. `$QA_OUT` is
    the suite's evidence folder, `$QA_PY_TESTS` the selected test paths."""

    name: str
    steps: tuple[str, ...]
    what: str
    needs: tuple[str, ...] = ()
    opt_in: str | None = None  # env var that must be "1", else NOT_RUN
    timeout: int = 1800
    no_tests_rc: int | None = None  # pytest's 5: nothing collected -> NOT_RUN


def _pytest(marker: str, paths: str, junit: str = "pytest") -> str:
    return f'uv run pytest -m {marker} {paths} -p no:cacheprovider --junitxml="$QA_OUT/{junit}.xml"'


def _playwright(spec: str) -> str:
    return (
        'PLAYWRIGHT_JUNIT_OUTPUT_NAME="$QA_OUT/playwright.xml" '
        'PLAYWRIGHT_HTML_OUTPUT_DIR="$QA_OUT/html" '
        f"pnpm --filter @dw/web exec playwright test {spec} --project chromium "
        '--reporter=list,junit,html --output="$QA_OUT/test-results"'
    )


SLICE_UNIT = (
    "packages/python/dw_agent_runtime/tests/unit/test_executor.py "
    "apps/api/tests/unit/test_migration_heads.py"
)
DB_INVARIANTS = (
    "packages/python/dw_platform/tests/integration/test_rls_coverage.py "
    "packages/python/dw_platform/tests/integration/test_privileges.py "
    "packages/python/dw_platform/tests/integration/test_approval_visibility.py"
)

SUITES: dict[str, Suite] = {
    s.name: s
    for s in (
        Suite("py-lint", ("uv run ruff check .", "uv run ruff format --check ."), "ruff, as CI"),
        Suite("py-typecheck", ("uv run mypy",), "mypy strict, as CI", timeout=3600),
        Suite(
            "invariants",
            ("uv run python scripts/verify_invariants.py",),
            "RLS in migrations, unread fields, unhandled literals",
        ),
        Suite(
            "architecture",
            ("uv run lint-imports", "uv run python scripts/verify_architecture.py"),
            "import boundaries and declared dependencies",
        ),
        Suite(
            "migrations-linear",
            (_pytest("unit", "apps/api/tests/unit/test_migration_heads.py"),),
            "one alembic head, no reused revision id",
        ),
        Suite(
            "py-unit-all",
            (_pytest("unit", "", "pytest-unit"),),
            "every Python unit test",
            timeout=4 * 3600,
        ),
        Suite(
            "py-unit-selected",
            (_pytest("unit", "$QA_PY_TESTS", "pytest-unit"),),
            "unit tests of the packages the change touches",
            timeout=2 * 3600,
            no_tests_rc=5,
        ),
        Suite(
            "py-contract",
            (_pytest("contract", ""),),
            "pytest -m contract",
            no_tests_rc=5,
        ),
        Suite(
            "harness-self-test",
            (_pytest("unit", "apps/api/tests/unit/test_qa_harness.py"),),
            "this harness",
        ),
        Suite("hooks", ("bash scripts/test_claude_hooks.sh",), "the coding-agent commit gate"),
        Suite(
            "slice-critical",
            (_pytest("unit", SLICE_UNIT),),
            "the executor authorizes, approves, audits; one migration head",
        ),
        Suite(
            "eval-smoke",
            ('uv run python scripts/run_evals.py --smoke | tee "$QA_OUT/evals.txt"',),
            "every eval dataset, deterministic graders, security coverage",
        ),
        Suite(
            "eval-slice",
            (
                "uv run python scripts/run_evals.py --dataset evals/datasets/platform@1.2.0.json"
                ' | tee "$QA_OUT/evals.txt"',
            ),
            "the platform dataset: injection, cross-tenant, missing evidence",
        ),
        Suite(
            "db-invariants",
            (_pytest("integration", DB_INVARIANTS, "pytest-db"),),
            "RLS forced on every tenant table and partition, grants, approval visibility",
            needs=("postgres",),
            timeout=3600,
        ),
        Suite(
            "py-integration-all",
            (_pytest("integration", "", "pytest-integration"),),
            "every integration test (Postgres, Qdrant, Valkey, S3)",
            needs=("postgres", "docker"),
            timeout=4 * 3600,
        ),
        Suite(
            "api-snapshot",
            ("uv run python scripts/generate_contracts.py --check",),
            "the committed OpenAPI snapshot matches the routes",
        ),
        Suite(
            "api-fuzz",
            ('uv run python scripts/qa.py _fuzz "$QA_OUT"',),
            "Schemathesis, GET only, against a dev-auth API: no 5xx, responses match the schema",
            needs=("api", "dev_auth"),
            timeout=1800,
        ),
        Suite(
            "web-unit",
            (
                "pnpm --filter @dw/web exec vitest run --reporter=default --reporter=junit "
                '--outputFile.junit="$QA_OUT/vitest.xml"',
            ),
            "vitest, every web unit test",
            needs=("node_modules",),
        ),
        Suite(
            "web-design",
            (
                "pnpm --filter @dw/web exec vitest run lib/__tests__/design-literals.test.ts "
                "components/__tests__/a11y-shared.test.tsx lib/__tests__/antd-only.test.ts "
                '--reporter=default --reporter=junit --outputFile.junit="$QA_OUT/vitest.xml"',
            ),
            "the design harness: literals, axe on shared pieces, one component system",
            needs=("node_modules",),
        ),
        Suite(
            "web-typecheck", ("pnpm run typecheck",), "tsc, every package", needs=("node_modules",)
        ),
        Suite("web-lint", ("pnpm run lint",), "eslint, every package", needs=("node_modules",)),
        Suite(
            "e2e-a11y",
            (_playwright("e2e/a11y.spec.ts"),),
            "axe on every menu page, per persona, in Chromium",
            needs=("node_modules", "web", "api"),
            timeout=3600,
        ),
        Suite(
            "e2e-platform",
            (_playwright("e2e/platform-pages.spec.ts"),),
            "platform pages render and act, in Chromium",
            needs=("node_modules", "web", "api"),
            timeout=3600,
        ),
        Suite(
            "secrets",
            (
                f"docker run --rm {DOCKER_LIMITS} "
                f'-v "$QA_REPO:/repo:ro" -v "$QA_OUT:/out" {GITLEAKS_IMAGE} '
                # HEAD's history, what a push publishes and CI scans; --all would
                # read every local branch (a backup branch held 20 old hits).
                "git /repo --log-opts=HEAD --no-banner --redact --report-format sarif "
                "--report-path /out/gitleaks.sarif",
            ),
            "gitleaks over the history of HEAD",
            needs=("docker",),
        ),
        Suite(
            "sast-python",
            (f"uvx --python 3.12 {BANDIT} -r {BANDIT_DIRS} -ll",),
            "bandit, medium and above",
        ),
        Suite(
            "sast-semgrep",
            (
                f"docker run --rm {DOCKER_LIMITS} "
                f'-v "$QA_REPO:/src:ro" -v "$QA_OUT:/out" -w /src {SEMGREP_IMAGE} '
                "semgrep scan --metrics=off "
                "--config p/python --config p/typescript --config p/react "
                "--sarif --output /out/semgrep.sarif --error "
                "apps/api/src apps/worker/src apps/web/app apps/web/lib apps/web/components "
                "packages/python packages/typescript/ui/src --exclude=tests --exclude=__tests__",
            ),
            "semgrep registry rules for Python, TypeScript and React (advisory until triaged)",
            needs=("docker",),
            timeout=3600,
        ),
        Suite(
            "deps-python",
            (
                "uv export --all-packages --all-extras --no-emit-workspace "
                '--format requirements.txt > "$QA_OUT/requirements.txt"',
                f'uvx {PIP_AUDIT} -r "$QA_OUT/requirements.txt" --disable-pip'
                # The dated ignores, the one list CI reads too.
                " $(uv run python scripts/pip_audit_ignores.py)",
            ),
            "pip-audit, optional extras included",
        ),
        Suite(
            "deps-node",
            ("pnpm audit --audit-level high",),
            "pnpm audit, high and above",
            needs=("node_modules",),
        ),
        Suite(
            "perf-api",
            ('uv run python scripts/qa.py _k6 "$QA_OUT"',),
            "k6, 2 virtual users for 30 s on health and readiness (provisional thresholds)",
            needs=("docker", "perf_target"),
            opt_in="QA_PERF",
        ),
    )
}


# Lanes: (suite, mandatory). Mandatory decides the exit code; advisory informs.
M, A = True, False
LANES: dict[str, tuple[tuple[str, bool], ...]] = {
    "smoke": (
        ("harness-self-test", M),
        ("invariants", M),
        ("architecture", M),
        ("migrations-linear", M),
        ("eval-slice", M),
        ("web-design", M),
    ),
    "pr": (),  # chosen from the diff: select_for_pr()
    "slice": (
        ("slice-critical", M),
        ("eval-slice", M),
        ("db-invariants", M),
        ("api-fuzz", M),
        ("web-design", M),
        ("e2e-a11y", M),
        ("sast-python", M),
        ("secrets", M),
    ),
    "ui": (
        ("web-unit", M),
        ("web-typecheck", M),
        ("web-lint", M),
        ("e2e-a11y", M),
        ("e2e-platform", M),
    ),
    "api": (("api-snapshot", M), ("py-contract", A), ("api-fuzz", M)),
    "db": (("migrations-linear", M), ("invariants", M), ("db-invariants", M)),
    "security": (
        ("secrets", M),
        ("sast-python", M),
        ("deps-python", M),
        ("deps-node", M),
        ("sast-semgrep", A),
    ),
    "ai": (("eval-smoke", M),),
    "performance": (("perf-api", M),),
    "full": (
        ("py-lint", M),
        ("py-typecheck", M),
        ("invariants", M),
        ("architecture", M),
        ("migrations-linear", M),
        ("hooks", M),
        ("harness-self-test", M),
        ("py-unit-all", M),
        ("py-contract", A),
        ("eval-smoke", M),
        ("api-snapshot", M),
        ("web-unit", M),
        ("web-typecheck", M),
        ("web-lint", M),
        ("db-invariants", M),
        ("py-integration-all", M),
        ("secrets", M),
        ("sast-python", M),
        ("deps-python", M),
        ("deps-node", M),
        ("sast-semgrep", A),
        ("perf-api", A),
    ),
}
# A release is everything, and nothing in it is advisory except what still is
# for every lane (semgrep until triaged; contract has no tests yet).
LANES["release"] = tuple(
    dict.fromkeys(
        [(n, m) for n, m in LANES["full"] if n != "perf-api"]
        + [("api-fuzz", M), ("e2e-a11y", M), ("e2e-platform", M), ("perf-api", M)]
    )
)


# ------------------------------------------------------- risk-based selection --

# Path pattern -> suites a change there puts at risk. Read top to bottom; every
# matching rule adds its suites. The unit tests of a touched package are added
# by package, below, not listed here.
PR_ALWAYS = ("invariants", "architecture", "harness-self-test")
PR_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("*.py", ("py-lint", "py-typecheck")),
    ("db/migrations/*", ("migrations-linear", "db-invariants")),
    ("packages/python/dw_platform/src/*", ("db-invariants",)),
    ("apps/api/src/*", ("api-snapshot",)),
    ("packages/python/*/presentation/*", ("api-snapshot",)),
    ("contracts/openapi/*", ("api-snapshot",)),
    ("apps/web/*", ("web-unit", "web-typecheck", "web-lint")),
    ("packages/typescript/*", ("web-unit", "web-typecheck", "web-lint")),
    ("configs/*", ("eval-smoke",)),
    ("evals/*", ("eval-smoke",)),
    ("packages/python/*/testing/*", ("eval-smoke",)),
    ("packages/python/dw_evals/*", ("eval-smoke",)),
    ("scripts/run_evals.py", ("eval-smoke",)),
    ("pyproject.toml", ("deps-python",)),
    ("*/pyproject.toml", ("deps-python",)),
    ("uv.lock", ("deps-python",)),
    ("package.json", ("deps-node",)),
    ("*/package.json", ("deps-node",)),
    ("pnpm-lock.yaml", ("deps-node",)),
    (".claude/hooks/*", ("hooks",)),
    ("scripts/test_claude_hooks.sh", ("hooks",)),
)
_TEST_ROOT = re.compile(r"^(packages/python/dw_[a-z_]+|apps/[a-z-]+)/")


def changed_files(base: str) -> list[str]:
    """Committed since the merge base, plus what the working tree changed."""
    committed = _git("diff", "--name-only", f"{base}...HEAD")
    working = _git("diff", "--name-only", "HEAD")
    untracked = _git("ls-files", "--others", "--exclude-standard")
    return sorted({p for p in (committed + working + untracked) if p})


def select_for_pr(paths: Iterable[str]) -> tuple[list[tuple[str, bool]], list[str], list[str]]:
    """Suites (all mandatory), the reasons, and the Python test dirs to run."""
    chosen: dict[str, str] = dict.fromkeys(PR_ALWAYS, "always")
    test_dirs: set[str] = set()
    for path in paths:
        for pattern, suites in PR_RULES:
            if fnmatch(path, pattern):
                for suite in suites:
                    chosen.setdefault(suite, f"{pattern} ({path})")
        root = _TEST_ROOT.match(path)
        if root and path.endswith(".py") and (REPO / root.group(1) / "tests").is_dir():
            test_dirs.add(f"{root.group(1)}/tests")
    if test_dirs:
        chosen.setdefault("py-unit-selected", "Python package touched")
    order = list(SUITES)
    names = sorted(chosen, key=order.index)
    return [(n, M) for n in names], [f"{n}: {chosen[n]}" for n in names], sorted(test_dirs)


# -------------------------------------------------------------- preconditions --


def _http_ok(url: str, timeout: float = 5.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            status: int = response.status
            return 200 <= status < 400
    except (urllib.error.URLError, OSError, ValueError):
        return False


def api_url() -> str:
    return os.environ.get(
        "QA_API_URL", os.environ.get("E2E_API_URL", "http://127.0.0.1:8000")
    ).rstrip("/")


def web_url() -> str:
    return os.environ.get(
        "QA_WEB_URL", os.environ.get("E2E_WEB_URL", "http://localhost:3000")
    ).rstrip("/")


def _postgres() -> str | None:
    host = os.environ.get("DW_TEST_DB_HOST", "localhost")
    port = int(os.environ.get("DW_TEST_DB_PORT", "5432"))
    try:
        socket.create_connection((host, port), timeout=3).close()
    except OSError:
        return (
            f"no PostgreSQL on {host}:{port} (DW_TEST_DB_HOST/PORT; `make infra-up`, .env loaded)"
        )
    return None


def _docker() -> str | None:
    if not shutil.which("docker"):
        return "docker is not installed"
    try:
        done = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, timeout=20
        )
    except (OSError, subprocess.TimeoutExpired):
        return "docker engine did not answer in 20 s"
    return None if done.returncode == 0 else "docker engine is not running"


def _perf_target() -> str | None:
    target = os.environ.get("QA_PERF_TARGET", "")
    if not target:
        return (
            "QA_PERF_TARGET is not set (an isolated stack you started, e.g. http://127.0.0.1:8000)"
        )
    host = urlparse(target).hostname or ""
    if not any(host == h or host.startswith(f"{h}.") for h in PERF_HOSTS):
        return f"QA_PERF_TARGET host {host!r} is not an approved isolated target {PERF_HOSTS}"
    return None


PRECONDITIONS: dict[str, Callable[[], str | None]] = {
    "postgres": _postgres,
    "docker": _docker,
    "node_modules": lambda: (
        None
        if (REPO / "apps" / "web" / "node_modules").is_dir()
        else "apps/web/node_modules missing (pnpm install)"
    ),
    "api": lambda: (
        None if _http_ok(f"{api_url()}/api/v1/health") else f"no API answering on {api_url()}"
    ),
    "web": lambda: None if _http_ok(web_url()) else f"no web answering on {web_url()}",
    "dev_auth": lambda: (
        None
        if os.environ.get("DW_API_DEV_SECRET") and _http_ok(f"{api_url()}/api/v1/dev/demo-users")
        else "the API is not in dev auth mode, or DW_API_DEV_SECRET is not set"
    ),
    "perf_target": _perf_target,
}


# ------------------------------------------------------------------ redaction --

_SECRET_NAME = re.compile(
    r"(PASSWORD|SECRET|TOKEN|API_KEY|_KEY$|CREDENTIAL|DATABASE_URL|_DSN$|DENYLIST)"
)
_PATTERNS = (
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [REDACTED]"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[REDACTED:jwt]"),
    (re.compile(r"(?i)(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)[^@\s]+@"), r"\1[REDACTED]@"),
    # A domain label starts with a letter, so `dataset@1.0.0.json` is not mail.
    (re.compile(r"[A-Za-z0-9._%+-]+@(?:[A-Za-z][A-Za-z0-9-]*\.)+[A-Za-z]{2,}"), "[email]"),
)


class Redactor:
    """Masks secret values from the environment and secret-shaped text. Logs
    are the evidence a person reads; they must never be a second copy of .env."""

    def __init__(self, env: Mapping[str, str]) -> None:
        values = {
            (value, name)
            for name, value in env.items()
            if _SECRET_NAME.search(name) and value and len(value) >= 6
        }
        self._values = sorted(values, key=lambda pair: -len(pair[0]))
        self.replacements = 0

    def __call__(self, text: str) -> str:
        for value, name in self._values:
            if value in text:
                self.replacements += text.count(value)
                text = text.replace(value, f"[REDACTED:{name}]")
        for pattern, replacement in _PATTERNS:
            text, count = pattern.subn(replacement, text)
            self.replacements += count
        return text


# ------------------------------------------------------------------- running --


@dataclass
class Result:
    name: str
    mandatory: bool
    status: str
    what: str
    reason: str = ""
    steps: tuple[str, ...] = ()
    exit_code: int | None = None
    started_at: str = ""
    duration_s: float = 0.0
    counts: dict[str, int] = field(default_factory=dict)
    evidence: list[str] = field(default_factory=list)


def bash() -> str:
    """Git's bash on Windows (System32's bash.exe is WSL, a different machine)."""
    explicit = os.environ.get("QA_BASH")
    if explicit:
        return explicit
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            candidate = Path(git).resolve().parents[1] / "bin" / "bash.exe"
            if candidate.exists():
                return str(candidate)
    found = shutil.which("bash")
    if not found:
        raise SystemExit("qa: bash not found (set QA_BASH)")
    return found


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False
        )
    else:
        os.killpg(process.pid, signal.SIGKILL)


def run_suite(
    suite: Suite, mandatory: bool, out: Path, env: dict[str, str], redact: Redactor
) -> Result:
    result = Result(suite.name, mandatory, NOT_RUN, suite.what, steps=suite.steps)
    if suite.opt_in and env.get(suite.opt_in) != "1":
        result.reason = f"opt-in: set {suite.opt_in}=1 to run"
        return result
    for need in suite.needs:
        missing = PRECONDITIONS[need]()
        if missing:
            result.status, result.reason = BLOCKED, missing
            return result
    out.mkdir(parents=True, exist_ok=True)
    script = "set -eo pipefail\n" + "\n".join(suite.steps) + "\n"
    suite_env = {**env, "QA_OUT": out.as_posix(), "QA_REPO": REPO.as_posix()}
    result.started_at = _now()
    start = time.monotonic()
    process = subprocess.Popen(
        [bash(), "-c", script],
        cwd=REPO,
        env=suite_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=os.name != "nt",
        # getattr: mypy narrows `subprocess` per platform (failure-modes.md #4).
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0,
    )
    try:
        output, _ = process.communicate(timeout=suite.timeout)
        result.exit_code = process.returncode
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        output, _ = process.communicate()
        result.exit_code = None
        result.reason = f"timed out after {suite.timeout} s"
    result.duration_s = round(time.monotonic() - start, 1)
    log = redact(_ANSI.sub("", output.decode("utf-8", errors="replace")))
    (out / "output.log").write_text(log, encoding="utf-8")
    _redact_files(out, redact)
    if result.exit_code == 0:
        result.status = PASS
    elif suite.no_tests_rc is not None and result.exit_code == suite.no_tests_rc:
        result.status, result.reason = NOT_RUN, "no tests collected"
    else:
        result.status = FAIL
        result.reason = result.reason or f"exit {result.exit_code}: {_last_line(log)}"
    result.counts = junit_counts(out) or eval_counts(out / "evals.txt")
    result.evidence = sorted(
        p.relative_to(out.parent).as_posix() for p in out.rglob("*") if p.is_file()
    )[:50]
    return result


def _redact_files(out: Path, redact: Redactor) -> None:
    """Text reports a tool wrote (JUnit, SARIF, JSON) pass through the same
    mask; binary ones (Playwright traces, screenshots) cannot, and the
    manifest says so."""
    for path in out.rglob("*"):
        if (
            path.is_file()
            and path.suffix in {".xml", ".sarif", ".json", ".txt", ".md"}
            and path.stat().st_size < 50_000_000
        ):
            text = path.read_text(encoding="utf-8", errors="replace")
            masked = redact(text)
            if masked != text:
                path.write_text(masked, encoding="utf-8")


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_FAILURE_LINE = re.compile(r"^(\[FAIL\]|FAILED |ERROR |E\s{2,}|\u2717 )|Error:|error:|\u2717")


def _last_line(log: str) -> str:
    """The line a person needs first: the first that reads as a failure,
    else the last line (the summary most tools end with)."""
    lines = [line.strip() for line in log.splitlines() if line.strip()]
    if not lines:
        return "no output"
    failing = next((line for line in lines if _FAILURE_LINE.search(line)), lines[-1])
    return failing[:200]


def junit_counts(out: Path) -> dict[str, int]:
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    found = False
    for path in out.rglob("*.xml"):
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue
        suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
        for suite in suites:
            found = True
            for key in totals:
                totals[key] += int(float(suite.get(key, 0) or 0))
    return totals if found else {}


_EVAL_LINE = re.compile(
    r"^\[(PASS|FAIL)\] (\S+)@(\S+) .*?: (\d+)/(\d+) cases, security coverage (\w+)"
)


def eval_lines(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = _EVAL_LINE.match(line)
        if match:
            status, dataset, version, passed, total, coverage = match.groups()
            rows.append(
                {
                    "dataset": dataset,
                    "version": version,
                    "status": status,
                    "passed": int(passed),
                    "total": int(total),
                    "security_coverage": coverage,
                }
            )
    return rows


def eval_counts(path: Path) -> dict[str, int]:
    rows = eval_lines(path)
    if not rows:
        return {}
    return {
        "datasets": len(rows),
        "tests": sum(r["total"] for r in rows),
        "failures": sum(r["total"] - r["passed"] for r in rows),
        "datasets_failed": sum(r["status"] == "FAIL" for r in rows),
    }


def verdict(results: list[Result]) -> tuple[str, int]:
    mandatory = [r for r in results if r.mandatory]
    if any(r.status == FAIL for r in mandatory):
        return "FAIL", 1
    if any(r.status in (BLOCKED, NOT_RUN) for r in mandatory):
        return "UNKNOWN", 3
    return "PASS", 0


# ----------------------------------------------------------------- evidence --


def _git(*args: str) -> list[str]:
    done = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=False)
    return done.stdout.splitlines() if done.returncode == 0 else []


def _row(*cells: object) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def _rel(path: Path) -> str:
    return path.relative_to(REPO).as_posix() if path.is_relative_to(REPO) else path.as_posix()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _version(*argv: str) -> str:
    exe = shutil.which(argv[0])
    if not exe:
        return "absent"
    try:
        done = subprocess.run(
            [exe, *argv[1:]], capture_output=True, text=True, timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    return (
        (done.stdout or done.stderr).strip().splitlines()[0]
        if (done.stdout or done.stderr).strip()
        else "unknown"
    )


def tool_versions() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "uv": _version("uv", "--version"),
        "node": _version("node", "--version"),
        "pnpm": _version("pnpm", "--version"),
        "docker": _version("docker", "--version"),
        "pins": f"{GITLEAKS_IMAGE} {BANDIT} {PIP_AUDIT} {SEMGREP_IMAGE} {SCHEMATHESIS} {K6_IMAGE}",
    }


def write_junit(path: Path, lane: str, results: list[Result]) -> None:
    suite = ET.Element(
        "testsuite",
        name=f"qa.{lane}",
        tests=str(len(results)),
        failures=str(sum(r.status == FAIL for r in results)),
        skipped=str(sum(r.status in (BLOCKED, NOT_RUN) for r in results)),
        time=str(sum(r.duration_s for r in results)),
    )
    for r in results:
        case = ET.SubElement(
            suite, "testcase", classname=f"qa.{lane}", name=r.name, time=str(r.duration_s)
        )
        if r.status == FAIL:
            ET.SubElement(case, "failure", message=r.reason).text = r.reason
        elif r.status in (BLOCKED, NOT_RUN):
            ET.SubElement(case, "skipped", message=f"{r.status}: {r.reason}")
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)


def summary_markdown(manifest: dict[str, Any]) -> str:
    lines = [
        f"# QA run {manifest['run_id']}",
        "",
        f"- Lane: `{manifest['lane']}`; verdict **{manifest['verdict']}**"
        f" (exit {manifest['exit_code']})",
        f"- Commit `{manifest['commit'][:12]}` on `{manifest['branch']}`"
        + (" (working tree had uncommitted changes)" if manifest["dirty"] else ""),
        f"- {manifest['started_at']} to {manifest['finished_at']} ({manifest['duration_s']} s),"
        f" {manifest['environment']['os']}",
        "",
        "| Suite | Mandatory | Status | Counts | Time (s) | Reason |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for s in manifest["suites"]:
        counts = ", ".join(f"{k} {v}" for k, v in s["counts"].items())
        lines.append(
            _row(
                s["name"],
                "yes" if s["mandatory"] else "advisory",
                s["status"],
                counts,
                s["duration_s"],
                s["reason"].replace("|", "/"),
            )
        )
    if manifest.get("selection"):
        lines += [
            "",
            "## Why these suites (pr)",
            "",
            *[f"- {r}" for r in manifest["selection"]["reasons"]],
        ]
    lines += [
        "",
        "Readiness: "
        + {
            "PASS": "every mandatory suite of this lane passed.",
            "FAIL": "a mandatory suite failed: not ready.",
            "UNKNOWN": "a mandatory suite did not run: readiness is UNKNOWN, not PASS.",
        }[manifest["verdict"]],
        "",
    ]
    return "\n".join(lines)


def prune(root: Path, keep: int = KEEP_RUNS) -> None:
    runs = sorted(
        (p for p in root.iterdir() if p.is_dir() and (p / "manifest.json").exists()),
        key=lambda p: p.name,
    )
    for old in runs[:-keep]:
        shutil.rmtree(old, ignore_errors=True)


def run_lane(lane: str, base: str | None, only: list[str] | None) -> int:
    if lane == "pr":
        base = base or os.environ.get("QA_BASE", "origin/main")
        plan, reasons, test_dirs = select_for_pr(changed_files(base))
    else:
        plan, reasons, test_dirs = list(LANES[lane]), [], []
    if only:
        plan = [(n, m) for n, m in plan if n in only]
    commit = (_git("rev-parse", "HEAD") or ["unknown"])[0]
    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{lane}-{commit[:8]}"
    root = EVIDENCE_ROOT / run_id
    root.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["QA_PY_TESTS"] = " ".join(test_dirs)
    env.setdefault("PROMPTFOO_DISABLE_TELEMETRY", "1")
    env.setdefault("PYTHONUNBUFFERED", "1")
    env.setdefault("NO_COLOR", "1")
    # Git Bash rewrites "/repo" in a docker argument to "C:/Program Files/Git/repo".
    env.setdefault("MSYS_NO_PATHCONV", "1")
    env.setdefault("SCHEMATHESIS_TELEMETRY", "false")
    env.setdefault("K6_NO_USAGE_REPORT", "true")
    redact = Redactor(env)
    started, t0 = _now(), time.monotonic()
    results: list[Result] = []
    print(f"qa {lane}: {len(plan)} suites -> {_rel(root)}")
    for name, mandatory in plan:
        suite = SUITES[name]
        print(f"  .. {name} ({'mandatory' if mandatory else 'advisory'})", flush=True)
        result = run_suite(suite, mandatory, root / name, env, redact)
        results.append(result)
        print(f"  {result.status:7} {name} {result.duration_s}s {result.reason}", flush=True)
    status, code = verdict(results)
    manifest = {
        "schema": SCHEMA,
        "run_id": run_id,
        "lane": lane,
        "commit": commit,
        "branch": (_git("rev-parse", "--abbrev-ref", "HEAD") or ["unknown"])[0],
        "dirty": bool(_git("status", "--porcelain")),
        "base": base,
        "only": only,
        "environment": {
            "os": f"{platform.system()} {platform.release()}",
            "ci": bool(os.environ.get("CI")),
            "profile": os.environ.get("DW_ENV", os.environ.get("DW_API_ENV", "local")),
            "api_url": api_url(),
            "web_url": web_url(),
        },
        "tools": tool_versions(),
        "started_at": started,
        "finished_at": _now(),
        "duration_s": round(time.monotonic() - t0, 1),
        "suites": [r.__dict__ for r in results],
        "selection": {"reasons": reasons, "python_tests": test_dirs} if lane == "pr" else None,
        "verdict": status,
        "exit_code": code,
        "redaction": {
            "applied_to": "suite logs and text reports (xml, sarif, json, txt, md)",
            "rules": "secret-named env values, bearer tokens, JWTs, DSN passwords, e-mails",
            "replacements": redact.replacements,
            "not_redacted": "binary artifacts (traces, screenshots): fictional data, local",
        },
    }
    (root / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (root / "summary.md").write_text(summary_markdown(manifest), encoding="utf-8")
    write_junit(root / "junit.xml", lane, results)
    (EVIDENCE_ROOT / f"latest-{lane}.txt").write_text(run_id + "\n", encoding="utf-8")
    prune(EVIDENCE_ROOT)
    print(f"qa {lane}: {status} (exit {code}); {_rel(root)}/summary.md")
    return code


# ------------------------------------------------------------------- report --


def load_defects(path: Path = DEFECTS) -> list[dict[str, Any]]:
    import yaml

    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    defects: list[dict[str, Any]] = data.get("defects", [])
    required = {
        "id",
        "title",
        "severity",
        "status",
        "requirement",
        "found",
        "repro",
        "expected",
        "actual",
    }
    for d in defects:
        missing = required - set(d)
        if missing:
            raise SystemExit(f"defects.yaml: {d.get('id', '?')} lacks {sorted(missing)}")
        if d["severity"] not in {"critical", "major", "minor"}:
            raise SystemExit(f"defects.yaml: {d['id']} severity {d['severity']!r}")
        if d["status"] not in {"open", "fixed", "wontfix", "needs-decision"}:
            raise SystemExit(f"defects.yaml: {d['id']} status {d['status']!r}")
    ids = [d["id"] for d in defects]
    if len(ids) != len(set(ids)):
        raise SystemExit("defects.yaml: duplicate id")
    return defects


def report() -> int:
    lines = [
        "# QA report",
        "",
        f"Generated {_now()} from `build/qa/latest-*.txt` and the defect register.",
        "",
    ]
    lines += [
        "| Lane | Run | Commit | Verdict | Failed | Blocked/not run |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for lane in LANES:
        pointer = EVIDENCE_ROOT / f"latest-{lane}.txt"
        if not pointer.exists():
            lines.append(f"| {lane} | never run | | UNKNOWN | | |")
            continue
        run_id = pointer.read_text(encoding="utf-8").strip()
        manifest = json.loads(
            (EVIDENCE_ROOT / run_id / "manifest.json").read_text(encoding="utf-8")
        )
        failed = [s["name"] for s in manifest["suites"] if s["status"] == FAIL]
        idle = [s["name"] for s in manifest["suites"] if s["status"] in (BLOCKED, NOT_RUN)]
        lines.append(
            _row(
                lane + (" (partial: --only)" if manifest.get("only") else ""),
                run_id,
                manifest["commit"][:8],
                manifest["verdict"],
                ", ".join(failed),
                ", ".join(idle),
            )
        )
    defects = load_defects()
    open_ = [d for d in defects if d["status"] in ("open", "needs-decision")]
    lines += [
        "",
        f"## Open defects: {len(open_)} of {len(defects)}",
        "",
        "| Id | Severity | Status | Title |",
        "| --- | --- | --- | --- |",
    ]
    lines += [f"| {d['id']} | {d['severity']} | {d['status']} | {d['title']} |" for d in open_]
    EVIDENCE_ROOT.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE_ROOT / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\n-> {_rel(path)}")
    return 0


# ------------------------------------------- helpers some suites shell out to --


def _get_json(url: str, headers: dict[str, str]) -> Any:
    request = urllib.request.Request(url, headers=headers)
    # 60 s: the first request to a cold dev API measured 42-46 s on the laptop.
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def fuzz(out: Path) -> int:
    """`api-fuzz`: Schemathesis over the committed OpenAPI, GET only, signed in
    as a seeded dev persona. Reads only; `/dev/` and `/setup` routes left out."""
    subject = os.environ.get("QA_FUZZ_SUBJECT", "dev|an.nguyen")
    token = (
        subprocess.run(
            [sys.executable, "scripts/issue_dev_token.py", subject, "--hours", "1"],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.strip()
        .splitlines()[-1]
    )
    # A token the API refuses, or a request with no workspace, turns every
    # case into a 401/403, which passes "no 5xx" while testing nothing: prove
    # the sign-in and one scoped read first.
    bearer = {"Authorization": f"Bearer {token}"}
    try:
        boot = _get_json(f"{api_url()}/api/v1/auth/bootstrap", bearer)
        member = boot["memberships"][0]
        scope = {"X-Tenant-Id": member["tenant_id"], "X-Workspace-Id": member["workspace_id"]}
        _get_json(f"{api_url()}/api/v1/notifications", {**bearer, **scope})
    except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError) as error:
        print(f"api-fuzz: {subject} cannot sign in and read on {api_url()}: {error}")
        return 2
    argv = [
        "uvx",
        SCHEMATHESIS,
        "run",
        str(REPO / "contracts" / "openapi" / "openapi.json"),
        "--url",
        api_url(),
        "--include-method",
        "GET",
        "--exclude-path-regex",
        "/(dev|setup)(/|$)",
        "--header",
        f"Authorization: Bearer {token}",
        "--header",
        f"X-Tenant-Id: {scope['X-Tenant-Id']}",
        "--header",
        f"X-Workspace-Id: {scope['X-Workspace-Id']}",
        "--checks",
        os.environ.get("QA_FUZZ_CHECKS", "not_a_server_error,response_schema_conformance"),
        "--max-examples",
        os.environ.get("QA_FUZZ_EXAMPLES", "5"),
        "--workers",
        "1",
        "--request-timeout",
        "30",
        "--report",
        "junit",
        "--report-dir",
        str(out),
        "--no-color",
    ]
    exe = shutil.which(argv[0]) or argv[0]
    # cwd = the evidence folder: Schemathesis keeps its .schemathesis cache in
    # its working directory, which must not be the checkout.
    return subprocess.run([exe, *argv[1:]], cwd=out, check=False).returncode


def k6(out: Path) -> int:
    target = os.environ["QA_PERF_TARGET"].rstrip("/")
    host = urlparse(target).hostname or ""
    inside = (
        target.replace(host, "host.docker.internal")
        if host in ("localhost", "127.0.0.1")
        else target
    )
    script = REPO / "tests" / "performance" / "k6" / "api-health.js"
    argv = [
        "docker",
        "run",
        "--rm",
        *DOCKER_LIMITS.split(),
        "--add-host=host.docker.internal:host-gateway",
        "-e",
        f"TARGET={inside}",
        "-e",
        "K6_NO_USAGE_REPORT=true",
        "-v",
        f"{script.parent.as_posix()}:/scripts:ro",
        "-v",
        f"{out.as_posix()}:/out",
        K6_IMAGE,
        "run",
        "--summary-export",
        "/out/k6-summary.json",
        "/scripts/api-health.js",
    ]
    return subprocess.run(argv, check=False).returncode


# ---------------------------------------------------------------------- main --


def main(argv: list[str] | None = None) -> int:
    # A Windows console is cp1252: a tool's "→" must not crash the harness.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")
    args = list(sys.argv[1:] if argv is None else argv)
    helpers = {"_fuzz": fuzz, "_k6": k6}
    if args and args[0] in helpers:
        return helpers[args[0]](Path(args[1]))
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("lane", nargs="?", choices=[*LANES, "report"])
    parser.add_argument(
        "--base", help="pr lane: the ref the change is measured from (default origin/main)"
    )
    parser.add_argument("--only", nargs="+", help="run only these suites of the lane")
    parser.add_argument("--list", action="store_true", help="print every lane and its suites")
    ns = parser.parse_args(args)
    if ns.list:
        for lane, plan in LANES.items():
            names = (
                ", ".join(n + ("" if m else " (advisory)") for n, m in plan)
                or "chosen from the diff"
            )
            print(f"{lane}: {names}")
        for suite in SUITES.values():
            print(
                f"  {suite.name}: {suite.what}"
                + (f" [needs {', '.join(suite.needs)}]" if suite.needs else "")
            )
        return 0
    if not ns.lane:
        parser.error("name a lane, `report` or --list")
    if ns.lane == "report":
        return report()
    unknown = set(ns.only or ()) - set(SUITES)
    if unknown:
        parser.error(f"unknown suites: {sorted(unknown)}")
    return run_lane(ns.lane, ns.base, ns.only)


if __name__ == "__main__":
    raise SystemExit(main())
