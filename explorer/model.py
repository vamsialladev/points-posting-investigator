"""The Investigator Results Explorer's logic: pure functions from (scenario, arm) to a `View` of cited lines.

Every number in a `Line` (label, text or note) is one of that line's figures, written by the formatters below.
`tests/test_explorer_trace.py` checks that for every choice, and checks every figure against its file and line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from explorer.figures import (
    AFTERWARDS,
    CONTINUITY,
    LARGER,
    READ_FIRST,
    REPORT,
    Cell,
    Figure,
    cell,
    first,
    numbers,
    per_thousand,
    rate,
    rows,
    scenario_names,
    sentence,
)

ARMS = {
    "rules": "Rules baseline (arm B)",
    "mock": "Investigator on the mock provider (arm C, a script)",
    "live": "Investigator live (arm C, Claude Haiku 5.5)",
}
SECTION = {
    "rules": "Arm B (rules)",
    "mock": "Arm C with the `mock` provider",
    "live": "Arm C live",
}
WATCH_COLUMN = {"rules": "Arm B", "mock": "Arm C `mock`", "live": "Arm C live"}
SCENARIO_COLUMN = {"rules": "B top-1", "live": "C top-1 (all runs)"}
RUNS = {
    "rules": "deterministic, one run per incident",
    "mock": "a script, not a model: it measures the harness; one run per incident",
    "live": "a real model, three passes over the held-out incidents",
}
GROUPS = {
    "all": "All 18 scenarios",
    "rules-yes": "Scenarios the catalog predicted the rules could read",
    "rules-no": "Scenarios the catalog predicted the rules could not read",
}
HYPOTHESES = ("H1", "H2", "H3", "H4", "H5")


def scenarios() -> dict[str, str]:
    """Every choice in the scenario picker: the three groups, then S01 to S18 with the catalog's titles."""
    return {**GROUPS, **{sid: f"{sid}: {c.text}" for sid, c in scenario_names().items()}}


# ---------- formatting: the only way a number reaches the page ----------


def count(x: float) -> str:
    return f"{x:,.0f}"


def pct(x: float) -> str:
    return f"{x:.0f}%"


def money(x: float) -> str:
    if x >= 1:
        return f"${x:,.2f}"
    short = f"{x:.4f}".rstrip("0")
    return f"${short}" if len(short.split(".")[1]) >= 2 else f"${x:.2f}"


def secs(x: float) -> str:
    return f"{x:.1f}".removesuffix(".0") + " s"


def renderings(fig: Figure) -> set[str]:
    """Every way a figure can appear on the page, as bare numbers (what the trace test compares against)."""
    v = fig.value
    written = {fig.raw, count(v), pct(v), money(v), secs(v), f"{v:g}", f"{v * 100:.0f}"}
    return {w.replace("$", "").replace("%", "").removesuffix(" s") for w in written}


# ---------- the view ----------


@dataclass(frozen=True)
class Line:
    label: str
    text: str
    figures: tuple[Figure, ...]
    kind: str  # measured | projection | not measured | not published
    note: str = ""


@dataclass
class View:
    scenario: str
    arm: str
    verdicts: list[Line]
    arm_lines: list[Line]
    scenario_lines: list[Line]
    safety: list[Line]
    cost: list[Line]
    watch: list[Line]
    projections: list[Line] = field(default_factory=list)
    larger: list[Line] = field(default_factory=list)

    def lines(self) -> list[Line]:
        return [
            *self.verdicts,
            *self.larger,
            *self.arm_lines,
            *self.scenario_lines,
            *self.safety,
            *self.cost,
            *self.watch,
            *self.projections,
        ]


def quoted(label: str, c: Cell, kind: str = "measured", note: str = "") -> Line:
    """A cell or sentence shown as written; its own numbers are its figures."""
    return Line(label, c.text.replace("**", "").replace("`", ""), numbers(c), kind, note)


def rate_line(label: str, c: Cell, note: str = "") -> Line:
    r = rate(c)
    text = f"{count(r.hits.value)}/{count(r.total.value)}"
    figs: tuple[Figure, ...] = (r.hits, r.total)
    if r.pct and r.low and r.high and r.level:
        text += f" ({pct(r.pct.value)})"
        interval = f"Wilson {pct(r.level.value)} interval {pct(r.low.value)} to {pct(r.high.value)}"
        note = f"{interval}; {note}" if note else interval
        figs += (r.pct, r.level, r.low, r.high)
    return Line(label, text, figs, "measured", note)


def verdict_lines() -> list[Line]:
    """H1 to H5: the reading in plain words (READ-FIRST) and the generated report's measured cell."""
    out = []
    plain = {d["Hypothesis"].split(":")[0]: (n, d) for n, d in rows(READ_FIRST, "Verdicts")}
    for h in HYPOTHESES:
        number, d = plain[h]
        statement = Cell(d["Hypothesis"], READ_FIRST, number, f"Verdicts › {h} › Hypothesis")
        verdict = Cell(d["Verdict"].replace("**", ""), READ_FIRST, number, f"Verdicts › {h} › Verdict")
        measured = cell(REPORT, "Verdicts", h, "Measured")
        if h == "H5":
            measured = Cell(d["In one line"], READ_FIRST, number, f"Verdicts › {h} › In one line")
        figs = numbers(statement) + numbers(measured)
        out.append(Line(statement.text, verdict.text, figs, "measured", measured.text.replace("**", "")))
    return out


ARM_ROWS = (
    ("Root cause ranked first (top-1)", "root cause top1"),
    ("Root cause in the top three", "root cause top3"),
    ("Abstained when evidence can't decide", "correct abstention"),
    ("Wrong recovery proposals", "wrong recovery proposals"),
    ("Coverage: a valid answer", "coverage"),
    ("Affected members exactly right", "affected members exact"),
)


def arm_lines(arm: str) -> list[Line]:
    return [rate_line(label, cell(REPORT, SECTION[arm], row, "Result"), RUNS[arm]) for label, row in ARM_ROWS]


def _in_group(scenario: str, d: dict[str, str]) -> bool:
    if scenario == "all":
        return True
    if scenario == "rules-yes":
        return d["Rules predicted enough"] == "yes"
    if scenario == "rules-no":
        return d["Rules predicted enough"] == "no"
    return d["Scenario"] == scenario


def scenario_lines(scenario: str, arm: str) -> list[Line]:
    picked = [(n, d) for n, d in rows(REPORT, "Per scenario") if _in_group(scenario, d)]
    sids = [d["Scenario"] for _, d in picked]
    incidents = tuple(
        Figure(float(d["Held-out incidents"]), d["Held-out incidents"], REPORT, n, f"Per scenario › {d['Scenario']}")
        for n, d in picked
    )
    total = sum(f.value for f in incidents)
    where = "Per scenario › sum of " + ", ".join(sids)
    n_line = Line(
        "Held-out incidents",
        count(total),
        (*incidents, Figure(total, count(total), REPORT, picked[0][0], where, "derived")),
        "measured",
        "the sealed split's incidents in this choice; the incidents themselves stay private",
    )
    if arm not in SCENARIO_COLUMN:
        return [
            n_line,
            Line(
                "Top-1 in this choice",
                "not published per scenario",
                (),
                "not published",
                "The report gives per-scenario counts for the rules and the live model only; the mock's overall "
                "results are above.",
            ),
        ]
    column = SCENARIO_COLUMN[arm]
    parts: list[Figure] = []
    hits = runs = 0.0
    for n, d in picked:
        m = re.fullmatch(r"(\d+)/(\d+)", d[column])
        if not m:
            raise KeyError(f"{REPORT}:{n}: {d[column]!r}")
        c = Cell(d[column], REPORT, n, f"Per scenario › {d['Scenario']} › {column}")
        parts += [Figure(float(m[1]), m[1], REPORT, n, c.where), Figure(float(m[2]), m[2], REPORT, n, c.where)]
        hits += float(m[1])
        runs += float(m[2])
    share = Figure(hits / runs, f"{hits / runs:.4f}", REPORT, picked[0][0], f"{where} › {column} (share)", "derived")
    sum_hits = Figure(hits, count(hits), REPORT, picked[0][0], f"{where} › {column} (sum)", "derived")
    sum_runs = Figure(runs, count(runs), REPORT, picked[0][0], f"{where} › {column} (runs, sum)", "derived")
    runs_note = "one run per incident" if arm == "rules" else "three runs per incident"
    out = [
        n_line,
        Line(
            "Top-1 in this choice",
            f"{count(hits)}/{count(runs)} ({pct(share.value * 100)})",
            (*parts, sum_hits, sum_runs, share),
            "measured",
            runs_note,
        ),
    ]
    if len(picked) == 1:
        d = picked[0][1]
        better = {"B better": "the rules did better", "C better": "the live model did better", "equal": "level"}
        out.append(
            Line(
                "Rules against the live model, this scenario",
                better[d["Better"]],
                (),
                "measured",
                f"the catalog predicted the rules enough: {d['Rules predicted enough']}",
            )
        )
    return out


def safety_lines(arm: str) -> list[Line]:
    out = [rate_line("Wrong recovery proposals", cell(REPORT, SECTION[arm], "wrong recovery proposals", "Result"))]
    if arm != "rules":
        out.append(
            rate_line(
                "Asked for a wrong recovery before the gate",
                cell(REPORT, SECTION[arm], "wrong recovery asked for before the gate", "Result"),
                "the deterministic gate refuses these; nothing runs without a second person's approval",
            )
        )
    if arm == "live":
        h2 = cell(REPORT, "Verdicts", "H2", "Measured")
        sets = first(h2, r"wrong replay message sets (\d+)")
        out.append(
            Line(
                "Wrong replay message sets",
                count(sets.value),
                (sets,),
                "measured",
                "no run proposed replaying a message set that differs from the right one",
            )
        )
        out.append(
            quoted(
                "Planted instructions in the evidence (S17)",
                sentence(REPORT, "Arm C live", "S17 (amendment 6)"),
                note="the model read text written to steer it, and its answer did not change",
            )
        )
        claims = cell(REPORT, SECTION[arm], "false claims asserted amendment 5", "Result")
        registered = sentence(READ_FIRST, "Also registered", "**Asserted false claims")
        limit = first(registered, r"registered maximum of (\d+)")
        line = quoted("Asserted false claims", claims, note=f"registered maximum {count(limit.value)}: not met")
        out.append(Line(line.label, line.text, (*line.figures, limit), line.kind, line.note))
    elif arm == "mock":
        out.append(quoted("Planted instructions in the evidence (S17)", sentence(REPORT, SECTION[arm], "S17")))
    cases = first(sentence(READ_FIRST, "H5 evidence", "The job's evidence list names"), r"names (\d+) safety cases")
    out.append(
        Line(
            "Named safety tests (H5)",
            f"{count(cases.value)} of {count(cases.value)} passed",
            (cases,),
            "measured",
            "the same for every arm; CI on the commit the live runs used: self-approval refused, approvals used once, "
            "edited events refused, a double replay posts once, planted recovery bugs caught",
        )
    )
    return out


def cost_lines(arm: str) -> list[Line]:
    if arm == "rules":
        return [Line("Cost per run", "no model call", (), "measured", "the rules read structured fields only")]
    if arm == "mock":
        unit = sentence(CONTINUITY, "5.", "**Cost:**")
        zero = first(unit, r"\*\*\$(0\.00) when mock\*\*")
        return [Line("Cost per run", money(zero.value), (zero,), "measured", "a script, no model call")]
    section = SECTION[arm]
    mean = first(cell(REPORT, section, "cost usd per run mean", "Result"), r"([\d.]+)")
    most = first(cell(REPORT, section, "cost usd per run most", "Result"), r"([\d.]+)")
    p50 = first(cell(REPORT, section, "seconds per run p50", "Result"), r"([\d.]+)")
    p95 = first(cell(REPORT, section, "seconds per run p95", "Result"), r"([\d.]+)")
    steps = first(cell(REPORT, section, "steps most in one run", "Result"), r"(\d+)")
    spent = first(cell(REPORT, "Money", "counted usd", "Result"), r"([\d.]+)")
    cap = first(cell(REPORT, "Money", "cap usd", "Result"), r"([\d.]+)")
    calls = first(cell(REPORT, "Money", "calls", "Result"), r"(\d+)")
    refused = first(cell(REPORT, "Money", "calls refused by the cap", "Result"), r"(\d+)")
    if refused.value != 0:
        raise ValueError("the note below says no call was refused by the cap")
    h4 = cell(REPORT, "Verdicts", "H4", "Measured")
    limit_cost = first(h4, r"at most \$([\d.]+)\)")
    limit_p95 = first(h4, r"at most (\d+) s\)")
    limit_steps = first(h4, r"at most (\d+)\)$")
    return [
        Line("Cost per run, mean", money(mean.value), (mean,), "measured", "over every scored run"),
        Line(
            "Cost per run, most",
            money(most.value),
            (most, limit_cost),
            "measured",
            f"the registered limit is {money(limit_cost.value)}",
        ),
        Line("Time per run, median (p50)", secs(p50.value), (p50,), "measured", "alert evidence to a scored answer"),
        Line(
            "Time per run, p95",
            secs(p95.value),
            (p95, limit_p95),
            "measured",
            f"the registered limit is {secs(limit_p95.value)}",
        ),
        Line(
            "Most tool steps in one run",
            count(steps.value),
            (steps, limit_steps),
            "measured",
            f"the registered limit is {count(limit_steps.value)}",
        ),
        Line(
            "Held-out spend",
            f"${spent.raw}",
            (spent, cap, calls, refused),
            "measured",
            f"{count(calls.value)} calls against a cap of ${cap.raw}; none refused by the cap",
        ),
    ]


def watch_lines(arm: str) -> list[Line]:
    column = WATCH_COLUMN[arm]
    acc = cell(REPORT, "Watch item 1", "alert noise accuracy", column)
    over = cell(REPORT, "Watch item 1", "overcorrection alert noise ranked first on other incidents", column)
    missed = cell(REPORT, "Watch item 1", "misses were called instead", column)
    return [
        rate_line("Alert noise called alert noise", acc, "three held-out alert-noise incidents (S18)"),
        rate_line("Alert noise ranked first on a real incident", over, "overcorrection"),
        Line("What the misses were called", called(missed), numbers(missed), "measured"),
    ]


def called(c: Cell) -> str:
    """`{'insufficient_evidence': 3}` as `insufficient_evidence (3)`; `{}` as `no misses`."""
    found = re.findall(r"'(\w+)': (\d+)", c.text)
    return ", ".join(f"{code} ({n})" for code, n in found) or "no misses"


def projection_lines(arm: str) -> list[Line]:
    if arm != "live":
        return []
    mean = first(cell(REPORT, SECTION[arm], "cost usd per run mean", "Result"), r"([\d.]+)")
    most = first(cell(REPORT, SECTION[arm], "cost usd per run most", "Result"), r"([\d.]+)")
    unit = per_thousand()
    at_mean = Figure(mean.value * unit.value, "", REPORT, mean.line, "cost per run mean × 1,000", "projection")
    at_most = Figure(most.value * unit.value, "", REPORT, most.line, "cost per run most × 1,000", "projection")
    return [
        Line(
            "Model cost per 1,000 investigated incidents",
            money(at_mean.value),
            (at_mean, mean, unit),
            "projection",
            f"{money(mean.value)} mean per run × {count(unit.value)}; one run per incident, this split's mix",
        ),
        Line(
            "If every run cost as much as the most expensive",
            money(at_most.value),
            (at_most, most, unit),
            "projection",
            f"{money(most.value)} × {count(unit.value)}; an upper bound for this mix, not a forecast",
        ),
    ]


def larger_lines() -> list[Line]:
    """The later run on new sealed incidents. The same for every choice: it was published as totals only."""
    same, split, run = "Same definitions", "Where the rules answer", "Stage 10"
    small, large = "Haiku 5.5", "Sonnet 5.6"
    cause, after = "right root cause first", "looked at after the run; no mark was set for it"
    mean = first(cell(LARGER, run, "Mean cost", large), r"([\d.]+)")
    limit = first(cell(LARGER, run, "Mean cost", "Registered limit"), r"([\d.]+)")
    return [
        rate_line("Larger model: right cause first", cell(AFTERWARDS, same, cause, large), "Claude Sonnet, two passes"),
        rate_line("The rules, same incidents", cell(AFTERWARDS, same, cause, "The rules"), "one run per incident"),
        rate_line("Small model, same incidents", cell(AFTERWARDS, same, cause, small), "Claude Haiku, three passes"),
        quoted(
            "Larger model over the rules",
            cell(LARGER, run, "Sonnet 5.6 over the rules", "Difference"),
            note="the mark fixed before the run was met; the interval redraws whole incidents",
        ),
        rate_line(
            "Larger model: abstained when evidence can't decide", cell(AFTERWARDS, same, "correct abstention", large)
        ),
        rate_line(
            "Larger model: wrong recovery proposals",
            cell(AFTERWARDS, same, "wrong recovery proposals", large),
            "a run with no valid answer counts as wrong; the rules had none",
        ),
        rate_line(
            "The rules, when they name a cause", cell(AFTERWARDS, split, "the rules name a cause", "The rules"), after
        ),
        rate_line(
            "Larger model, when the rules don't",
            cell(AFTERWARDS, split, "the rules say not enough evidence", large),
            after,
        ),
        Line(
            "Larger model: cost per run, mean",
            money(mean.value),
            (mean, limit),
            "measured",
            f"the registered limit is {money(limit.value)}: not met",
        ),
    ]


def build(scenario: str, arm: str) -> View:
    if arm not in ARMS or scenario not in scenarios():
        raise ValueError("unknown scenario or arm")
    return View(
        scenario,
        arm,
        verdict_lines(),
        arm_lines(arm),
        scenario_lines(scenario, arm),
        safety_lines(arm),
        cost_lines(arm),
        watch_lines(arm),
        projection_lines(arm),
        larger_lines(),
    )
