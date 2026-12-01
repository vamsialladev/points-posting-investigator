"""Amendment 7 (2026-12-01, before M9): the owner's alert-noise rule is in the system prompt, word for word.

Offline. The text below is typed out again on purpose: if anyone edits the prompt's copy, this fails.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.investigator import prompt

ROOT = Path(__file__).resolve().parents[1]
OWNERS_TEXT = (
    "Deciding whether something is alert noise:\n"
    '- "No points were lost" does NOT mean "no incident".\n'
    "- Duplicates, delays, restarts, wrong or shifted dates, stuck or\n"
    "  unprocessed messages, and retries that changed the outcome are\n"
    "  real incidents, even if every point balance ends up correct.\n"
    '- Call something "alert noise" only if the evidence shows nothing\n'
    "  went wrong: no duplicate, no delay, no failure, no data that is\n"
    "  wrong or out of order.\n"
    "- If you are unsure whether something went wrong, do not call it\n"
    "  alert noise. Say what you found and what is still missing.\n"
)


def test_the_rule_is_the_owners_text_byte_for_byte_at_the_end_of_the_system_prompt():
    assert prompt.ALERT_NOISE_RULE == OWNERS_TEXT
    assert prompt.SYSTEM == prompt.BASE + "\n" + OWNERS_TEXT
    assert prompt.SYSTEM.count("Deciding whether something is alert noise:") == 1


def test_the_prompt_version_changed_and_the_earlier_runs_keep_theirs():
    assert prompt.PROMPT_VERSION == "investigator-2026-12-01.1"
    first = json.loads((ROOT / "benchmarks/results/live/runs/live-dev-S05-pass1.json").read_text(encoding="utf-8"))
    assert first["investigation"]["prompt_version"] == "investigator-2026-11-28.1"
    stored = json.loads((ROOT / "benchmarks/results/live/investigator-live-dev.json").read_text(encoding="utf-8"))
    assert stored["prompt_version"] == "investigator-2026-11-28.1", "a result names the prompt its runs used"


def test_the_amendment_is_registered():
    amendments = (ROOT / "docs" / "preregistration-amendments.md").read_text(encoding="utf-8")
    assert "## Amendment 7 (2026-12-01, before M9)" in amendments
    assert "sanity check, not evidence" in amendments
