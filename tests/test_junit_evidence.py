"""The CI evidence check: each planted-bug test is named and passed in the JUnit report, or the job fails.

It replaces an inference from a test count (verification log, M3 Phase 5 #9). A check that tests nothing must
fail, so every way of proving nothing is tried here: no report, an empty one, a missing test, too few cases, a
skip and a failure.
"""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from app import junit_evidence as evidence
from app.junit_evidence import REQUIRED, Case
from tests.test_recovery_planted_bugs import GUARDS

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def no_real_job_summary(monkeypatch):
    """In CI these tests must not write their made-up tables into the job's real summary."""
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


def passing(profile: str) -> list[Case]:
    cases = []
    for required in REQUIRED[profile]:
        if required.cases == 1:
            cases.append(Case(required.module, required.test, "passed"))
        else:
            cases.extend(Case(required.module, f"{required.test}[case{n}]", "passed") for n in range(required.cases))
    return cases


def write(path: Path, cases: list[Case]) -> Path:
    body = []
    for case in cases:
        child = "" if case.result == "passed" else f'<{case.result.replace("failed", "failure")} message="x"/>'
        body.append(f'<testcase classname="{case.module}" name="{case.name}" time="0.1">{child}</testcase>')
    path.write_text(
        f'<?xml version="1.0" encoding="utf-8"?><testsuites><testsuite name="pytest" tests="{len(cases)}">'
        + "".join(body)
        + "</testsuite></testsuites>",
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize("profile", sorted(REQUIRED))
def test_a_report_with_every_required_test_passing_is_accepted_and_each_one_is_named(profile, tmp_path, capsys):
    report = write(tmp_path / "report.xml", [*passing(profile), Case("tests.test_other", "test_else", "passed")])
    summary = tmp_path / "summary.md"
    assert evidence.main(["--profile", profile, "--summary", str(summary), str(report)]) == 0
    out = capsys.readouterr().out
    for case in passing(profile):
        assert f"| `{case.module}::{case.name}` | passed |" in out
    assert "tests.test_other" not in out and "**Problems:** none." in out
    assert summary.read_text(encoding="utf-8") == out[:-1], "the job summary gets the same table"
    named = sum(required.cases for required in REQUIRED[profile])
    assert f"{named} named test cases out of {named + 1}" in out


def test_the_summary_goes_to_the_github_job_summary_when_there_is_one(tmp_path, monkeypatch, capsys):
    report = write(tmp_path / "report.xml", passing("offline"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "step.md"))
    assert evidence.main(["--profile", "offline", str(report)]) == 0
    assert "Planted-bug and replay evidence (offline)" in (tmp_path / "step.md").read_text(encoding="utf-8")
    capsys.readouterr()


@pytest.mark.parametrize("profile", sorted(REQUIRED))
@pytest.mark.parametrize("result", ["failed", "error", "skipped"])
def test_one_required_test_that_did_not_pass_fails_the_check_and_is_named(profile, result, tmp_path, capsys):
    for position in range(len(passing(profile))):
        cases = passing(profile)
        bad = cases[position]
        cases[position] = Case(bad.module, bad.name, result)
        report = write(tmp_path / f"{position}.xml", cases)
        assert evidence.main(["--profile", profile, str(report)]) == 1
        out = capsys.readouterr().out
        assert f"{bad.module}::{bad.name}: {result}" in out and f"| `{bad.module}::{bad.name}` | {result} |" in out


@pytest.mark.parametrize("profile", sorted(REQUIRED))
def test_a_required_test_that_is_missing_or_has_too_few_or_too_many_cases_fails_the_check(profile, tmp_path, capsys):
    for position, gone in enumerate(passing(profile)):
        cases = passing(profile)
        del cases[position]
        assert evidence.main(["--profile", profile, str(write(tmp_path / "less.xml", cases))]) == 1
        assert "expected" in capsys.readouterr().out, gone.name
    extra = REQUIRED[profile][0]
    more = [*passing(profile), Case(extra.module, f"{extra.test}[one-more]", "passed")]
    assert evidence.main(["--profile", profile, str(write(tmp_path / "more.xml", more))]) == 1
    assert f"{extra.cases + 1} case(s) in the report, {extra.cases} expected" in capsys.readouterr().out


def test_a_test_with_the_same_name_in_another_module_or_a_longer_name_does_not_count(tmp_path, capsys):
    cases = passing("offline")
    first = cases[0]
    cases[0] = Case("tests.test_elsewhere", first.name, "passed")
    cases.append(Case(first.module, first.name + "_but_not_really", "passed"))
    assert evidence.main(["--profile", "offline", str(write(tmp_path / "r.xml", cases))]) == 1
    assert f"| `{first.module}::{first.name}` | **missing** |" in capsys.readouterr().out


def test_no_report_and_an_empty_report_are_not_run_and_never_a_pass(tmp_path, capsys):
    assert evidence.main(["--profile", "real", str(tmp_path / "absent.xml")]) == evidence.NOT_RUN_EXIT == 3
    assert "NOT RUN: no JUnit report" in capsys.readouterr().out
    assert evidence.main(["--profile", "real", str(write(tmp_path / "empty.xml", []))]) == 3
    assert "NOT RUN: the JUnit report holds no test case" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        evidence.main(["--profile", "everything", str(tmp_path / "absent.xml")])


def test_two_reports_are_read_together(tmp_path, capsys):
    cases = passing("real")
    one, two = write(tmp_path / "1.xml", cases[:5]), write(tmp_path / "2.xml", cases[5:])
    assert evidence.main(["--profile", "real", str(one), str(two)]) == 0
    assert evidence.main(["--profile", "real", str(one)]) == 1
    capsys.readouterr()


# ---------- the list names real tests ----------


def functions(module: str) -> dict[str, ast.FunctionDef]:
    tree = ast.parse((ROOT / (module.replace(".", "/") + ".py")).read_text(encoding="utf-8"))
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def test_every_required_test_exists_in_its_module_and_the_guard_count_is_the_real_one():
    for profile, requirements in REQUIRED.items():
        assert len({(r.module, r.test) for r in requirements}) == len(requirements), profile
        for required in requirements:
            assert required.test in functions(required.module), f"{profile}: {required.module}::{required.test}"
            assert required.cases >= 1 and required.proves
    assert len(GUARDS) == evidence.PLANTED_GUARDS
    # Every test of the planted-bug file is required: none can be dropped without this check failing.
    assert {r.test for r in REQUIRED["offline"] if r.module == "tests.test_recovery_planted_bugs"} == {
        name for name in functions("tests.test_recovery_planted_bugs") if name.startswith("test_")
    }
    real_modules = {r.module for r in REQUIRED["real"]}
    assert real_modules == {"tests.test_recovery_postgres", "tests.test_replay_pipeline_real"}


def test_ci_writes_a_junit_report_in_both_jobs_and_checks_it_even_after_a_test_failure():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for profile, report in (("offline", "test-reports/offline.xml"), ("real", "test-reports/real-stack.xml")):
        assert f"--junitxml={report}" in workflow
        assert f"uv run python -m app.junit_evidence --profile {profile} {report}" in workflow
    assert workflow.count("if: success() || failure()") >= 2, "the evidence step runs when a test failed too"
    assert workflow.count("name: junit-") == 2 and "path: test-reports/" in workflow


def test_the_real_junit_report_of_the_planted_bug_tests_passes_the_offline_check(tmp_path, capsys):
    """End to end, with pytest's own report: no hand-written XML. This is the offline CI job in small."""
    report = tmp_path / "offline.xml"
    command = [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}",
        "tests/test_recovery_planted_bugs.py", "tests/test_recovery_unit.py",
    ]  # fmt: skip
    finished = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    assert finished.returncode == 0, finished.stdout[-2000:]
    assert evidence.main(["--profile", "offline", "--summary", str(tmp_path / "s.md"), str(report)]) == 0
    out = capsys.readouterr().out
    for guard in GUARDS:
        assert f"| `tests.test_recovery_planted_bugs::test_a_planted_bug_fails_its_check[{guard}]` | passed |" in out
    # And the same report is no proof for the real-stack job: none of its tests are in it.
    assert evidence.main(["--profile", "real", "--summary", str(tmp_path / "s.md"), str(report)]) == 1
    assert "**missing**" in capsys.readouterr().out
