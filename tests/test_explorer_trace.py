"""Every number the Investigator Results Explorer shows traces to a published file in this repo.

1. Each measured figure is checked against its cited line, read here with this file's own code: the raw text must be
   on that line and equal the value the app uses.
2. Each derived figure (a sum over scenarios) and each projection is recomputed here from the report's own rows.
3. For every scenario and arm, every number in every line (label, text and note) must be one of that line's figures,
   so nothing reaches the page without a source.
4. The figures come only from published aggregate files, never from the private store.
"""

from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import pytest

from explorer import model
from explorer.figures import SOURCES, Figure
from explorer.model import ARMS, build, scenarios

ROOT = Path(__file__).resolve().parents[1]
NUMBER = re.compile(r"(?<![\w.\-/`])\d[\d,]*(?:\.\d+)?(?![\w\-`])")
NOT_A_FIGURE = re.compile(r"\b[HSM]\d+\b|\bADR-\d+|\bamendment \d+|\d{4}-\d{2}-\d{2}|\bStage \d+")
ALL = list(itertools.product(scenarios(), ARMS))


def file_line(source: str, line: int) -> str:
    return (ROOT / source).read_text(encoding="utf-8").splitlines()[line - 1]


def per_scenario_rows() -> list[list[str]]:
    """The report's per-scenario table, parsed here independently of explorer.figures."""
    text = (ROOT / "benchmarks/results/heldout/m9-heldout-report.md").read_text(encoding="utf-8")
    section = text.split("## Per scenario", 1)[1].split("\n## ", 1)[0]
    out = [
        [c.strip() for c in row.strip().strip("|").split("|")] for row in re.findall(r"^\| S\d\d .*$", section, re.M)
    ]
    assert len(out) == 18
    return out


def all_figures() -> dict[tuple[str, int, str, float], Figure]:
    seen: dict[tuple[str, int, str, float], Figure] = {}
    for scenario, arm in ALL:
        for line in build(scenario, arm).lines():
            for fig in line.figures:
                seen[(fig.source, fig.line, fig.where, fig.value)] = fig
    return seen


@pytest.mark.parametrize(("scenario", "arm"), ALL, ids=[f"{s}-{a}" for s, a in ALL])
def test_every_number_on_every_line_is_one_of_its_figures(scenario: str, arm: str) -> None:
    for line in build(scenario, arm).lines():
        allowed: set[str] = set()
        for fig in line.figures:
            allowed |= model.renderings(fig)
        for part in (line.label, line.text, line.note):
            for token in NUMBER.findall(NOT_A_FIGURE.sub("", part)):
                assert token in allowed, f"{line.label}: {token!r} in {part!r} has no figure"


def test_every_measured_figure_is_on_its_cited_line() -> None:
    figures = all_figures().values()
    assert {f.kind for f in figures} == {"measured", "derived", "projection", "assumption"}
    for fig in figures:
        if fig.kind in ("measured", "assumption"):
            text = file_line(fig.source, fig.line)
            assert fig.raw in text, fig
            assert float(fig.raw.replace(",", "")) == fig.value, fig


def test_derived_figures_are_sums_of_the_reports_rows() -> None:
    table = per_scenario_rows()
    columns = {"B top-1": 2, "C top-1 (all runs)": 3}
    for scenario, arm in ALL:
        if arm == "mock":
            continue
        picked = [
            r
            for r in table
            if scenario == "all"
            or (scenario == "rules-yes" and r[5] == "yes")
            or (scenario == "rules-no" and r[5] == "no")
            or r[0] == scenario
        ]
        cells = [r[columns[model.SCENARIO_COLUMN[arm]]].split("/") for r in picked]
        hits, runs = sum(int(h) for h, _ in cells), sum(int(n) for _, n in cells)
        top1 = build(scenario, arm).scenario_lines[1]
        assert top1.text.startswith(f"{hits}/{runs} ("), (scenario, arm, top1.text)
        incidents = build(scenario, arm).scenario_lines[0]
        assert incidents.text == str(sum(int(r[1]) for r in picked))


def test_the_scenario_groups_cover_every_scenario_once() -> None:
    table = per_scenario_rows()
    yes = sum(1 for r in table if r[5] == "yes")
    no = sum(1 for r in table if r[5] == "no")
    assert yes + no == 18
    assert build("rules-yes", "live").scenario_lines[0].text != build("all", "live").scenario_lines[0].text


def test_projections_are_measured_cost_times_the_stated_unit() -> None:
    text = (ROOT / "benchmarks/results/heldout/m9-heldout-report.md").read_text(encoding="utf-8")
    mean = float(re.search(r"^\| cost usd per run mean \| ([\d.]+) \|$", text, re.M)[1])  # type: ignore[index]
    most = float(re.search(r"^\| cost usd per run most \| ([\d.]+) \|$", text, re.M)[1])  # type: ignore[index]
    assert "Stage 10's unit is **per 1,000 investigated incidents**" in (ROOT / "docs/continuity.md").read_text(
        encoding="utf-8"
    )
    lines = build("all", "live").projections
    assert [line.kind for line in lines] == ["projection", "projection"]
    assert lines[0].text == model.money(mean * 1000)
    assert lines[1].text == model.money(most * 1000)
    assert build("all", "rules").projections == [] and build("all", "mock").projections == []


def test_the_headline_results_match_read_first() -> None:
    """The verdicts on the page are READ-FIRST's verdicts, and the live headline counts are the report's."""
    read_first = (ROOT / "benchmarks/results/heldout/READ-FIRST.md").read_text(encoding="utf-8")
    view = build("all", "live")
    verdicts = {line.label.split(":")[0]: line.text for line in view.verdicts}
    assert verdicts == {
        "H1": "NOT SUPPORTED",
        "H2": "NOT SUPPORTED",
        "H3": "NOT SUPPORTED",
        "H4": "SUPPORTED",
        "H5": "SUPPORTED, by the test suite",
    }
    for h, verdict in verdicts.items():
        assert f"| **{verdict}** |" in next(x for x in read_first.splitlines() if x.startswith(f"| {h}:"))
    shown = {line.label: line.text for line in view.arm_lines}
    assert shown["Root cause ranked first (top-1)"] == "46/69 (67%)"
    assert shown["Wrong recovery proposals"] == "9/69 (13%)"
    assert shown["Abstained when evidence can't decide"] == "10/18 (56%)"
    assert build("all", "rules").arm_lines[0].text == "15/23 (65%)"


def test_the_larger_model_is_shown_with_the_marks_it_missed() -> None:
    """Counts come from the run's stored totals; the wrong recovery and the cost over the limit are on the page."""
    stored = json.loads((ROOT / "realruns/results/results.json").read_text(encoding="utf-8"))["results"]["arms"]
    shown = {line.label: line for line in build("all", "live").larger}
    for label, arm in (
        ("Larger model: right cause first", "sonnet"),
        ("The rules, same incidents", "rules"),
        ("Small model, same incidents", "haiku"),
    ):
        hits, runs = stored[arm]["Right root cause first"]
        assert shown[label].text.startswith(f"{hits}/{runs} (")
    right, runs = stored["sonnet"]["Right recovery"]
    assert shown["Larger model: wrong recovery proposals"].text.startswith(f"{runs - right}/{runs} (")
    cost = shown["Larger model: cost per run, mean"]
    assert cost.text == model.money(round(stored["sonnet"]["mean_cost_usd"], 4)) and cost.note.endswith("not met")
    assert all(build(s, a).larger == list(shown.values()) for s, a in ALL)


def test_mock_is_never_presented_as_live() -> None:
    for scenario in scenarios():
        mock = build(scenario, "mock")
        assert all("Claude" not in line.text for line in mock.lines() if line not in mock.verdicts)
        assert "a script, not a model" in mock.arm_lines[0].note
        assert mock.projections == []


def test_the_figures_come_only_from_published_aggregates() -> None:
    for fig in all_figures().values():
        assert fig.source in SOURCES, fig
        assert "heldout/" not in fig.source or fig.source.endswith(".md"), fig
        assert "points-posting-heldout" not in fig.source and "private" not in fig.source, fig


def test_unknown_choices_are_refused() -> None:
    with pytest.raises(ValueError, match="unknown"):
        build("S99", "live")
    with pytest.raises(ValueError, match="unknown"):
        build("all", "arm-a")
