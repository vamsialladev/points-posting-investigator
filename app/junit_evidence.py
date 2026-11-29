"""Name the planted-bug and no-double-posting tests in CI, from pytest's JUnit report.

    python -m app.junit_evidence --profile offline|real REPORT.xml [REPORT.xml ...] [--summary FILE]

CI's test log is quiet: it prints counts, not test names. So "the planted-bug tests passed" used to be inferred from
a count (verification log, M3 Phase 5 #9). This reads the JUnit report the same run wrote and, for each test that
must have run, prints its full name and result, writes the same table to the job summary, and fails unless every
one of them is there, in the expected number, and passed.

A check that tests nothing must fail (standing rule 7): no report, an empty report, a missing test, a skipped test
and a failed test each end non-zero. Exit codes: 0 all named and passed, 1 a problem, 3 NOT RUN (nothing to read).
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

PASSED, NOT_RUN_EXIT = "passed", 3
_BAD_CHILDREN = {"failure": "failed", "error": "error", "skipped": "skipped"}


@dataclass(frozen=True)
class Required:
    module: str  # pytest's classname for a test function: the module's dotted path
    test: str  # the function's name; parametrized cases are `test[...]`
    cases: int  # how many cases of it must have run and passed
    proves: str


_BUGS = "tests.test_recovery_planted_bugs"
_UNIT = "tests.test_recovery_unit"
_POSTGRES = "tests.test_recovery_postgres"
_PIPELINE = "tests.test_replay_pipeline_real"
PLANTED_GUARDS = 10  # tests/test_recovery_planted_bugs.py GUARDS; tests/test_junit_evidence.py keeps the two equal

REQUIRED: dict[str, tuple[Required, ...]] = {
    # The offline job: every guard removed on purpose, in code.
    "offline": (
        Required(_BUGS, "test_the_owners_four_bugs_are_all_planted", 1, "the four named bugs are in the list"),
        Required(_BUGS, "test_the_check_passes_on_the_real_code", PLANTED_GUARDS, "each check holds as the code is"),
        Required(_BUGS, "test_a_planted_bug_fails_its_check", PLANTED_GUARDS, "with its guard removed, each fails"),
        Required(_BUGS, "test_a_plant_breaks_only_its_own_guard", PLANTED_GUARDS, "a plant breaks one guard only"),
        Required(
            _UNIT,
            "test_a_credit_added_between_approval_and_replay_is_refused_audited_and_reopens_nothing",
            1,
            "a ledger change after approval is refused and audited",
        ),
        Required(
            _UNIT,
            "test_every_request_for_something_that_is_not_stored_is_audited_with_no_run_and_who_asked",
            1,
            "an unknown reference is audited",
        ),
    ),
    # The real-stack job: the same guards against real Postgres roles, and the real pipeline.
    "real": (
        Required(
            _POSTGRES,
            "test_a_planted_bug_in_the_database_function_is_caught_by_the_edited_event_check",
            1,
            "the digest check removed from the real database function is caught",
        ),
        Required(
            _POSTGRES,
            "test_a_planted_bug_in_the_ledger_check_is_caught_on_the_real_stack",
            1,
            "the ledger check removed is caught, on real Postgres",
        ),
        Required(
            _POSTGRES,
            "test_a_credit_planted_between_approval_and_replay_is_refused_and_audited_and_nothing_is_reopened",
            1,
            "a credit planted after approval: refused, audited, nothing re-opened",
        ),
        Required(
            _POSTGRES,
            "test_a_credit_that_lands_between_the_ledger_read_and_the_reopen_is_refused_on_the_real_stack",
            1,
            "a credit landing between the ledger read and the re-open: refused (ADR-0029)",
        ),
        Required(
            _POSTGRES,
            "test_an_event_edited_after_approval_is_refused_by_the_database_and_stays_dead",
            7,
            "an event edited after approval is refused by the database",
        ),
        Required(
            _POSTGRES,
            "test_postgres_refuses_a_self_approval_even_when_the_code_does_not_check",
            3,
            "self-approval is refused by a database check",
        ),
        Required(
            _POSTGRES,
            "test_an_approval_is_claimed_once_and_only_while_it_is_live_and_current",
            1,
            "an approval is single use, in the database",
        ),
        Required(
            _POSTGRES,
            "test_a_request_that_names_nothing_stored_is_audited_with_a_null_run_and_who_asked",
            1,
            "an unknown reference is audited with a null run",
        ),
        Required(
            _POSTGRES,
            "test_every_recovery_role_has_its_own_password_and_no_other_roles_password_logs_it_in",
            1,
            "six roles, six passwords",
        ),
        Required(
            _PIPELINE,
            "test_a_second_replay_of_the_same_event_posts_nothing_more",
            1,
            "a second replay posts once (real pipeline)",
        ),
        Required(
            _PIPELINE,
            "test_concurrent_replayers_and_two_retry_workers_post_once",
            1,
            "concurrent replays post once (real pipeline)",
        ),
        Required(
            _PIPELINE,
            "test_a_replay_that_crashes_and_is_resumed_posts_once",
            2,
            "a crashed replay posts once (real pipeline)",
        ),
        Required(
            _PIPELINE,
            "test_with_every_replay_guard_bypassed_a_forced_second_replay_still_posts_once",
            1,
            "a forced double replay posts once (real pipeline)",
        ),
    ),
}


@dataclass(frozen=True)
class Case:
    module: str
    name: str
    result: str  # passed | failed | error | skipped


def read(paths: list[Path]) -> list[Case]:
    """Every test case of the given JUnit reports. A missing file is not an empty report: it raises."""
    cases = []
    for path in paths:
        # Our own pytest wrote this file a moment ago, in this job; it is not input from outside.
        root = ElementTree.parse(path).getroot()  # noqa: S314
        for element in root.iter("testcase"):
            results = [_BAD_CHILDREN[child.tag] for child in element if child.tag in _BAD_CHILDREN]
            cases.append(Case(element.get("classname", ""), element.get("name", ""), results[0] if results else PASSED))
    return cases


def _is(case: Case, required: Required) -> bool:
    return case.module == required.module and (case.name == required.test or case.name.startswith(required.test + "["))


def evaluate(cases: list[Case], profile: str) -> tuple[list[tuple[Required, list[Case]]], list[str]]:
    """Each required test with the cases found for it, and every reason this is not proof."""
    found = [
        (required, sorted((c for c in cases if _is(c, required)), key=lambda c: c.name))
        for required in REQUIRED[profile]
    ]
    problems = []
    for required, matched in found:
        where = f"{required.module}::{required.test}"
        if len(matched) != required.cases:
            problems.append(f"{where}: {len(matched)} case(s) in the report, {required.cases} expected")
        problems.extend(f"{c.module}::{c.name}: {c.result}" for c in matched if c.result != PASSED)
    return found, problems


def render(profile: str, found: list[tuple[Required, list[Case]]], problems: list[str], total: int) -> str:
    named = sum(len(matched) for _, matched in found)
    lines = [
        f"### Planted-bug and replay evidence ({profile})",
        "",
        f"{named} named test cases out of {total} in this job's JUnit report. Each one ran in this job.",
        "",
        "| Test | Result | What it proves |",
        "|---|---|---|",
    ]
    for required, matched in found:
        if not matched:
            lines.append(f"| `{required.module}::{required.test}` | **missing** | {required.proves} |")
        lines.extend(f"| `{case.module}::{case.name}` | {case.result} | {required.proves} |" for case in matched)
    lines.append("")
    lines.append("**Problems:** " + ("; ".join(problems) if problems else "none."))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.junit_evidence", description=__doc__.splitlines()[0])
    parser.add_argument("--profile", required=True, choices=sorted(REQUIRED))
    parser.add_argument("--summary", help="append the table to this file (default: $GITHUB_STEP_SUMMARY, if set)")
    parser.add_argument("reports", nargs="+", type=Path)
    args = parser.parse_args(argv)
    missing = [str(path) for path in args.reports if not path.is_file()]
    if missing:
        print(f"NOT RUN: no JUnit report at {', '.join(missing)}")
        return NOT_RUN_EXIT
    cases = read(args.reports)
    if not cases:
        print("NOT RUN: the JUnit report holds no test case")
        return NOT_RUN_EXIT
    found, problems = evaluate(cases, args.profile)
    table = render(args.profile, found, problems, len(cases))
    print(table)
    summary = args.summary or os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as handle:
            handle.write(table)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
