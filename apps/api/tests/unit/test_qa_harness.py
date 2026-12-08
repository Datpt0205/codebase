"""`scripts/qa.py`, the quality harness: a lane goes red when a mandatory
suite fails, says UNKNOWN (never PASS) when one could not run, keeps secrets
out of its evidence, and picks suites from what a change touched.

The suites run here are throwaway bash steps in a temporary folder: what is
under test is the harness's bookkeeping, not the repository's own suites
(those are what the lanes run)."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[4]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("qa_harness", REPO / "scripts" / "qa.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["qa_harness"] = module
    spec.loader.exec_module(module)
    return module


qa = _load()


def _suite(name: str, *steps: str, **kw: Any) -> Any:
    return qa.Suite(name, tuple(steps), f"fake {name}", **kw)


def _run(
    suite: Any, tmp_path: Path, env: dict[str, str] | None = None, mandatory: bool = True
) -> Any:
    env = {**os.environ, **(env or {})}
    return qa.run_suite(suite, mandatory, tmp_path / suite.name, env, qa.Redactor(env))


# ------------------------------------------------------------- the lane table --


def test_every_lane_names_suites_that_exist() -> None:
    for lane, plan in qa.LANES.items():
        for name, _ in plan:
            assert name in qa.SUITES, f"{lane} names unknown suite {name}"


def test_no_suite_is_a_placeholder_that_always_passes() -> None:
    hollow = {"true", ":", "exit 0", ""}
    for suite in qa.SUITES.values():
        assert suite.steps, suite.name
        for step in suite.steps:
            assert step.strip() not in hollow and not step.strip().startswith("echo"), suite.name


def test_every_precondition_a_suite_needs_has_a_check() -> None:
    for suite in qa.SUITES.values():
        assert set(suite.needs) <= set(qa.PRECONDITIONS), suite.name


def test_the_release_lane_has_no_advisory_browser_or_api_suite() -> None:
    release = dict(qa.LANES["release"])
    for name in ("e2e-a11y", "e2e-platform", "api-fuzz", "perf-api", "py-unit-all"):
        assert release[name] is True, name


# ---------------------------------------------------------------- one suite --


def test_a_passing_suite_passes(tmp_path: Path) -> None:
    result = _run(_suite("ok", "printf 'fine\\n'"), tmp_path)
    assert result.status == qa.PASS
    assert result.exit_code == 0
    assert (tmp_path / "ok" / "output.log").read_text(encoding="utf-8") == "fine\n"


def test_a_failing_step_fails_the_suite_and_says_why(tmp_path: Path) -> None:
    result = _run(
        _suite(
            "bad", "printf 'step one\\n'", "printf 'assert 1 == 2\\n'; exit 7", "printf 'never\\n'"
        ),
        tmp_path,
    )
    assert result.status == qa.FAIL
    assert result.exit_code == 7
    assert "assert 1 == 2" in result.reason
    assert "never" not in (tmp_path / "bad" / "output.log").read_text(encoding="utf-8")


def test_a_failure_inside_a_pipe_is_not_swallowed(tmp_path: Path) -> None:
    result = _run(_suite("piped", "exit 3 | cat"), tmp_path)
    assert result.status == qa.FAIL


def test_an_opt_in_suite_is_not_run_unless_asked(tmp_path: Path) -> None:
    suite = _suite("live", "exit 1", opt_in="QA_FAKE_OPT_IN")
    assert _run(suite, tmp_path, {"QA_FAKE_OPT_IN": ""}).status == qa.NOT_RUN
    assert _run(suite, tmp_path, {"QA_FAKE_OPT_IN": "1"}).status == qa.FAIL


def test_a_missing_precondition_blocks_without_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(qa.PRECONDITIONS, "fake", lambda: "no fake service")
    marker = tmp_path / "ran"
    result = _run(_suite("needs", f"touch '{marker.as_posix()}'", needs=("fake",)), tmp_path)
    assert result.status == qa.BLOCKED
    assert result.reason == "no fake service"
    assert not marker.exists()


def test_a_suite_past_its_timeout_fails(tmp_path: Path) -> None:
    result = _run(_suite("slow", "sleep 20", timeout=1), tmp_path)
    assert result.status == qa.FAIL
    assert "timed out" in result.reason


def test_pytests_nothing_collected_is_not_run_not_pass(tmp_path: Path) -> None:
    result = _run(_suite("empty", "exit 5", no_tests_rc=5), tmp_path)
    assert result.status == qa.NOT_RUN


def test_secrets_never_reach_the_log(tmp_path: Path) -> None:
    secret = "s3cr3t-value-xyz"
    # Joined at run time: written whole, it is a JWT-shaped literal that
    # gitleaks rightly flags in the history (it did, in this file's first draft).
    jwt = ".".join(("eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiJkZXZ8YW4ifQ", "c2lnbmF0dXJlLXNpZ25hdHVyZQ"))
    suite = _suite(
        "leaky",
        f"printf '%s\\n' \"pw=$FAKE_DB_PASSWORD\" 'Authorization: Bearer {jwt}'"
        " 'mail an@example.vn'"
        ' > "$QA_OUT/report.xml"; cat "$QA_OUT/report.xml"',
    )
    _run(suite, tmp_path, {"FAKE_DB_PASSWORD": secret})
    for name in ("output.log", "report.xml"):
        text = (tmp_path / "leaky" / name).read_text(encoding="utf-8")
        assert secret not in text and jwt not in text and "an@example.vn" not in text, name
        assert "[REDACTED:FAKE_DB_PASSWORD]" in text


def test_a_dataset_version_is_not_taken_for_an_email() -> None:
    redact = qa.Redactor({})
    line = "[PASS] platform_triage@1.0.0 (platform) -> evals/reports/platform_triage@1.0.0.json"
    assert redact(line) == line
    assert redact("to an.nguyen@example.vn") == "to [email]"


def test_the_reason_names_the_failing_line_not_the_last(tmp_path: Path) -> None:
    result = _run(
        _suite("evals", "printf '[PASS] a@1 ok\n[FAIL] b@1: 5/6 cases\n[PASS] c@1 ok\n'; exit 1"),
        tmp_path,
    )
    assert "[FAIL] b@1" in result.reason


# --------------------------------------------------------------- the verdict --


def _result(status: str, mandatory: bool = True) -> Any:
    return qa.Result("x", mandatory, status, "x")


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([(qa.PASS, True), (qa.PASS, True)], ("PASS", 0)),
        ([(qa.PASS, True), (qa.FAIL, True)], ("FAIL", 1)),
        ([(qa.BLOCKED, True), (qa.FAIL, True)], ("FAIL", 1)),
        ([(qa.PASS, True), (qa.BLOCKED, True)], ("UNKNOWN", 3)),
        ([(qa.PASS, True), (qa.NOT_RUN, True)], ("UNKNOWN", 3)),
        ([(qa.PASS, True), (qa.FAIL, False), (qa.BLOCKED, False)], ("PASS", 0)),
    ],
)
def test_verdict(statuses: list[tuple[str, bool]], expected: tuple[str, int]) -> None:
    assert qa.verdict([_result(s, m) for s, m in statuses]) == expected


def test_a_lane_with_a_failing_mandatory_suite_exits_red_with_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(qa, "EVIDENCE_ROOT", tmp_path)
    monkeypatch.setitem(qa.SUITES, "fake-ok", _suite("fake-ok", "printf ok"))
    monkeypatch.setitem(qa.SUITES, "fake-bad", _suite("fake-bad", "exit 1"))
    monkeypatch.setitem(
        qa.SUITES, "fake-idle", _suite("fake-idle", "exit 0", opt_in="QA_NEVER_SET_X")
    )
    monkeypatch.setitem(
        qa.LANES, "fake", (("fake-ok", True), ("fake-bad", True), ("fake-idle", False))
    )
    assert qa.run_lane("fake", None, None) == 1
    run_id = (tmp_path / "latest-fake.txt").read_text(encoding="utf-8").strip()
    manifest = json.loads((tmp_path / run_id / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == qa.SCHEMA
    assert manifest["verdict"] == "FAIL"
    assert [(s["name"], s["status"]) for s in manifest["suites"]] == [
        ("fake-ok", "PASS"),
        ("fake-bad", "FAIL"),
        ("fake-idle", "NOT_RUN"),
    ]
    for key in (
        "commit",
        "branch",
        "started_at",
        "finished_at",
        "tools",
        "environment",
        "redaction",
    ):
        assert manifest[key], key
    junit = (tmp_path / run_id / "junit.xml").read_text(encoding="utf-8")
    assert 'failures="1"' in junit and 'skipped="1"' in junit
    assert "a mandatory suite failed" in (tmp_path / run_id / "summary.md").read_text(
        encoding="utf-8"
    )


def test_a_lane_whose_mandatory_suite_is_blocked_is_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(qa, "EVIDENCE_ROOT", tmp_path)
    monkeypatch.setitem(qa.PRECONDITIONS, "fake", lambda: "absent")
    monkeypatch.setitem(
        qa.SUITES, "fake-blocked", _suite("fake-blocked", "exit 0", needs=("fake",))
    )
    monkeypatch.setitem(qa.LANES, "fake", (("fake-blocked", True),))
    assert qa.run_lane("fake", None, None) == 3


# --------------------------------------------------------- pr: risk selection --


def _selected(*paths: str) -> tuple[set[str], list[str]]:
    plan, _, tests = qa.select_for_pr(paths)
    return {name for name, _ in plan}, tests


def test_a_migration_selects_the_database_suites() -> None:
    names, _ = _selected("db/migrations/versions/0275_x.py")
    assert {"migrations-linear", "db-invariants", "py-lint"} <= names


def test_a_web_change_selects_the_web_suites_and_no_python_tests() -> None:
    names, tests = _selected("apps/web/app/page.tsx")
    assert {"web-unit", "web-typecheck", "web-lint"} <= names
    assert "py-unit-selected" not in names and tests == []


def test_a_package_change_runs_that_packages_unit_tests() -> None:
    names, tests = _selected("packages/python/dw_memory/src/dw_memory/x.py")
    assert "py-unit-selected" in names
    assert tests == ["packages/python/dw_memory/tests"]


def test_a_prompt_or_grader_change_runs_the_evals() -> None:
    assert "eval-smoke" in _selected("configs/prompts/platform/x@1.0.0.yaml")[0]
    assert "eval-smoke" in _selected("packages/python/dw_evals/src/dw_evals/graders.py")[0]


def test_a_docs_change_runs_only_the_cheap_guards() -> None:
    names, _ = _selected("docs/quality-engineering/inventory.md")
    assert names == set(qa.PR_ALWAYS)


# -------------------------------------------------------------- report inputs --


def test_junit_counts_sum_every_suite(tmp_path: Path) -> None:
    (tmp_path / "a.xml").write_text(
        '<testsuites><testsuite tests="3" failures="1" errors="0" skipped="1"/>'
        '<testsuite tests="2" failures="0" errors="1" skipped="0"/></testsuites>',
        encoding="utf-8",
    )
    assert qa.junit_counts(tmp_path) == {"tests": 5, "failures": 1, "errors": 1, "skipped": 1}


def test_eval_lines_are_read_from_run_evals_output(tmp_path: Path) -> None:
    path = tmp_path / "evals.txt"
    path.write_text(
        "[PASS] pf@1.2.0 (platform): 40/40 cases, security coverage ok → evals/reports/x.json\n"
        "[FAIL] platform_smoke@1.3.0 (platform): 9/10 cases, security coverage MISSING → y\n"
        "    \u2717 pf-1 [prompt_injection] {}\n",
        encoding="utf-8",
    )
    assert qa.eval_counts(path) == {"datasets": 2, "tests": 50, "failures": 1, "datasets_failed": 1}
    assert qa.eval_lines(path)[1]["security_coverage"] == "MISSING"


def test_the_defect_register_is_well_formed() -> None:
    assert isinstance(qa.load_defects(), list)


def test_a_defect_missing_its_repro_is_refused(tmp_path: Path) -> None:
    register = tmp_path / "defects.yaml"
    register.write_text(
        "defects:\n  - {id: DEF-X-001, title: t, severity: minor, status: open,\n"
        "     requirement: r, found: f, expected: e, actual: a}\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit, match="lacks"):
        qa.load_defects(register)


def test_colour_codes_do_not_reach_the_log_or_the_reason(tmp_path: Path) -> None:
    result = _run(
        _suite("coloured", "printf '\033[33mWRN\033[0m leaks found: 1\n'; exit 1"), tmp_path
    )
    assert result.reason == "exit 1: WRN leaks found: 1"
    assert "\x1b" not in (tmp_path / "coloured" / "output.log").read_text(encoding="utf-8")
