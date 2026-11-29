"""The machine-readable list of evidence kinds says what the frozen catalog says, and nothing else.

Pre-M9 amendment 1 (docs/preregistration-amendments.md): meaning unchanged. Every kind in the list carries the exact
words of the entry's Evidence line it stands for, and this test checks those words are there.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.evidence.model import KINDS
from app.scenarios import catalog, evidence_kinds

ROOT = Path(__file__).resolve().parents[1]
CATALOG = (ROOT / "docs" / "failure-catalog.md").read_text(encoding="utf-8")
SCENARIOS = sorted(catalog.SCENARIOS)


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def evidence_line(scenario: str) -> str:
    """The entry's Evidence bullet, from the frozen catalog, with line breaks folded."""
    entry = re.search(rf"^### {scenario}: .*?(?=^### |\Z)", CATALOG, flags=re.M | re.S)
    assert entry, scenario
    bullet = re.search(r"^- \*\*Evidence:\*\*(.*?)(?=^- \*\*|\Z)", entry.group(0), flags=re.M | re.S)
    assert bullet, scenario
    return flat(bullet.group(1))


def test_the_list_covers_the_18_scenarios_and_points_at_the_catalog():
    document = evidence_kinds.load()
    assert document["version"] == 1 and document["catalog"] == "docs/failure-catalog.md"
    assert sorted(document["scenarios"]) == SCENARIOS and len(SCENARIOS) == 18
    assert evidence_kinds.PATH.parent == ROOT / "docs", "it sits beside the catalog"


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_every_kind_is_a_real_kind_and_every_quote_is_in_that_entrys_evidence_line(scenario):
    entry = evidence_kinds.load()["scenarios"][scenario]
    line = evidence_line(scenario)
    assert set(entry) <= {"present", "absent", "not_stored", "notes", "same_as", "union_of", "quote"}
    for part in ("present", "absent"):
        for item in entry.get(part, ()):
            assert set(item) == {"kind", "quote"} and item["kind"] in KINDS, f"{scenario}: {item}"
            assert flat(item["quote"]) in line, f"{scenario}: not the entry's words: {item['quote']!r}"
    for quote in entry.get("not_stored", ()):
        assert flat(quote) in line, f"{scenario}: not the entry's words: {quote!r}"
    if "quote" in entry:
        assert flat(entry["quote"]) in line
    named = [(item["kind"], part) for part in ("present", "absent") for item in entry.get(part, ())]
    assert len(named) == len(set(named)), "a kind is listed once per part"
    present = {kind for kind, part in named if part == "present"}
    absent = {kind for kind, part in named if part == "absent"}
    assert not present & absent, "a kind is there, or its absence is the evidence, not both"


def test_an_absence_is_only_listed_where_the_entry_says_no():
    for scenario in SCENARIOS:
        for item in evidence_kinds.load()["scenarios"][scenario].get("absent", ()):
            words = flat(item["quote"])
            position = evidence_line(scenario).index(words)
            before = evidence_line(scenario)[max(0, position - 4) : position]
            assert re.search(r"\bno\b|nothing", words) or before.endswith("no "), f"{scenario}: {words!r}"


def test_what_each_scenario_lists():
    listed = evidence_kinds.listed
    assert listed("S01") == {"dead_letter", "posting", "parked", "credit"}
    assert listed("S04") == {"parked"}
    assert listed("S05") == {"parked", "dead_letter"} == listed("S17"), "S17's evidence is S05's"
    assert listed("S11") == {"parked", "dead_letter", "posting"}
    assert listed("S16") == {"event", "posting", "parked", "skipped", "dead_letter", "credit"}
    assert listed("S18") == {"alert", "lag", "parked", "outbox", "dead_letter"}
    assert listed("S15", "A") == listed("S04") | listed("S10")
    assert listed("S15", "B") == listed("S11") | listed("S01")
    with pytest.raises(ValueError, match="needs a pair"):
        listed("S15")
    assert evidence_kinds.load()["scenarios"]["S15"]["union_of"] == {
        pair: list(found.parts) for pair, found in catalog.S15_PAIRS.items()
    }
    everything = set().union(*(listed(s, "A" if s == "S15" else None) for s in SCENARIOS))
    assert everything <= set(KINDS) and "question" not in everything, "no Evidence line names the question record"


def test_no_score_uses_the_list_yet_and_the_catalog_is_untouched():
    """The owner's order: in its own commit, before any score uses it. The scorers don't import it."""
    for module in ("app/arms/report.py", "app/evaluation/mock_dev.py", "app/arms/rules.py"):
        assert "evidence_kinds" not in (ROOT / module).read_text(encoding="utf-8"), module
    assert "evidence-kinds" not in CATALOG, "the frozen catalog was not edited to point at the list"
