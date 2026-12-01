"""Amendment 5: the rule that tells an uncited statement of absence from an asserted false claim. Offline.

The examples are written here, not taken from held-out data (none exists). The rule is fixed before M9; this file
fails if it changes without the amendment changing too.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.evaluation import claims

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "statement",
    [
        "No recent configuration changes were recorded.",
        "The alert rule evaluation query returned no records.",
        "Metrics and runbook search are not stored yet (Milestone 4).",
        "The dead-letter topic was empty in the window.",
        "Nothing was parked during the window.",
        "There were zero ERROR-level log lines.",
        "Service health didn't return any evaluation.",
        "The window has no lag readings above 0.",
    ],
)
def test_an_uncited_statement_that_something_is_not_there_is_an_absence(statement):
    assert claims.is_absence(statement, ())


@pytest.mark.parametrize(
    "statement",
    [
        "The ledger rejected the event with a 422.",  # asserts something, no absence word
        "An alert fired while nothing was wrong at offset 97.",  # names an offset
        "GR-30401's points were not credited.",  # names a member
        "Stay ML-0262 has no posting row.",  # names a stay
        "Event 03a0c78f-44a0-5706-9d73-6236814142fb was not posted.",  # names an event
        "Partition 2 had no lag.",  # names a partition
        "The relay published every outbox row.",
    ],
)
def test_an_assertion_or_a_statement_about_one_particular_thing_is_not_an_absence(statement):
    assert not claims.is_absence(statement, ())


def test_a_statement_that_cites_anything_is_never_an_absence():
    assert not claims.is_absence("No configuration changes were recorded.", ("change:1",))


def test_an_answer_is_split_into_absence_and_asserted_exactly_as_the_verifier_removes():
    raw = {
        "facts": [
            {"statement": "A message is on the dead-letter topic.", "citations": ["dead_letter:t/1@0"]},  # kept
            {"statement": "No configuration changes were recorded.", "citations": []},  # absence
            {"statement": "Metrics are not stored yet.", "citations": ["metrics:lag"]},  # unreturned: asserted
            {"statement": "The ledger timed out twice.", "citations": []},  # asserted
        ],
        "timeline": [{"at": "t", "statement": "Nothing was parked.", "citations": []}],  # absence
    }
    assert claims.split(raw, {"dead_letter:t/1@0"}) == {"absence": 2, "asserted": 2, "total": 4}
    assert claims.split("not an answer", set()) == {"absence": 0, "asserted": 0, "total": 0}


def test_the_rule_is_registered_as_amendment_5_and_the_live_scorer_uses_it():
    """Until 2026-12-01 this test said no scorer used the rule. The owner then asked for it to be wired in; the
    amendment records when, and the rules arm (pre-registered, deterministic) still does not read it."""
    amendments = (ROOT / "docs" / "preregistration-amendments.md").read_text(encoding="utf-8")
    assert "## Amendment 5 (2026-12-01, before M9)" in amendments and claims.RULE_VERSION in amendments
    assert "**Used by the scorer since 2026-12-01** (before any held-out run)" in amendments
    pattern = r"^from app\.evaluation import .*\bclaims\b"
    assert re.search(pattern, (ROOT / "app/evaluation/live_dev.py").read_text(encoding="utf-8"), re.MULTILINE)
    assert not re.search(pattern, (ROOT / "app/arms/report.py").read_text(encoding="utf-8"), re.MULTILINE)
