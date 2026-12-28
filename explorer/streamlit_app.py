"""Investigator Results Explorer: Stage 10's held-out results, explored. Simulated engagement, synthetic data.

    streamlit run explorer/streamlit_app.py

Reads only published aggregate files in this repo. No API keys, no model calls, no network, no analytics.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from explorer.codeguard import refresh

refresh(Path(__file__).resolve().parent)  # before the import below: an updated app can still hold the old modules

from explorer.model import ARMS, Line, build, scenarios  # noqa: E402

REPO = "https://github.com/vamsialladev/points-posting-investigator"
CASE_STUDY = "https://vamsialla.com/projects/points-posting-investigator.html"
DOCS = {
    "The held-out report (generated)": f"{REPO}/blob/main/benchmarks/results/heldout/m9-heldout-report.md",
    "Read this first: the report in plain words": f"{REPO}/blob/main/benchmarks/results/heldout/READ-FIRST.md",
    "The larger-model run (generated)": f"{REPO}/blob/main/realruns/results/report.md",
    "The larger-model run, by the first test's definitions": f"{REPO}/blob/main/realruns/results/afterwards.md",
    "The decision memo": f"{REPO}/blob/main/docs/decision-memo.md",
    "Why H1 to H3 missed": f"{REPO}/blob/main/docs/failure-analysis.md",
    "The pre-registered hypotheses": f"{REPO}/blob/main/docs/hypotheses.md",
    "Reproduce it": f"{REPO}/blob/main/docs/reproducibility.md",
}
TAG = {
    "measured": "Measured",
    "projection": "Projection",
    "not published": "Not published",
    "not measured": "Not measured",
}

st.set_page_config(page_title="Investigator Results Explorer · Stage 10", page_icon="🔎", layout="wide")
# Metric tiles cut labels and values off with "…" when a column is narrow; wrap them instead, so no figure is hidden.
st.html(
    "<style>"
    "[data-testid='stMetricLabel'] *, [data-testid='stMetricValue'], [data-testid='stMetricValue'] * "
    "{ white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }"
    "</style>"
)


def sources(line: Line) -> str:
    seen: list[str] = []
    for fig in line.figures:
        if fig.kind in ("derived", "projection"):
            cite = f"computed here: {fig.where} (from `{fig.source}` line {fig.line})"
        else:
            where = re.sub(r" \((count|of)\)$", "", fig.where)
            cite = f"[`{fig.source}` line {fig.line}]({REPO}/blob/main/{fig.source}#L{fig.line}) · {where}"
        if cite not in seen:
            seen.append(cite)
    return "\n".join(f"- {c}" for c in seen) or "- no number on this line; the wording comes from the report"


LONG = 16  # characters a metric tile shows in a third of the page before it cuts the value off with "…"
MARKDOWN = re.compile(r"([\\`*_\[\]$~#|<>])")


def escape(text: str) -> str:
    """Plain text for st.markdown: no emphasis, links or LaTeX from the report's wording."""
    return MARKDOWN.sub(lambda m: "\\" + m.group(0), text)


def show(line: Line, col: st.delta_generator.DeltaGenerator, key: str) -> None:
    with col:
        if len(line.text) <= LONG:
            st.metric(line.label, line.text)
        else:
            # A metric tile cuts long values off; wrapped text shows all of it, with the same label above.
            st.markdown(f"{escape(line.label)}  \n**{escape(line.text)}**")
        st.caption(f"**{TAG[line.kind]}** · {line.note}" if line.note else f"**{TAG[line.kind]}**")
        with st.popover("Source", key=key):
            st.markdown(sources(line))


def grid(lines: list[Line], prefix: str, width: int = 3) -> None:
    for start in range(0, len(lines), width):
        cols = st.columns(width)
        for i, line in enumerate(lines[start : start + width]):
            show(line, cols[i], f"{prefix}-{start + i}")


st.title("Investigator Results Explorer")
st.markdown(
    "An AI investigator reads the evidence when a points-posting alert fires, and proposes a root cause and a "
    "recovery. Was it better than plain rules? This page shows the answer from a test fixed in advance and run on "
    f"sealed incidents. Every number comes from a published file in [the public repo]({REPO}), with its source one "
    "click away."
)
st.info(
    "Independent project: a simulated client engagement for a fictional hotel group. Members, stays and incidents are "
    "synthetic. No model is called here and nothing is sent anywhere. Only aggregates are shown: the sealed incidents "
    "stay private.",
    icon="ℹ️",
)

with st.sidebar:
    st.header("Your view")
    options = scenarios()
    picked_scenario = st.selectbox("Scenario type", list(options), format_func=lambda key: options[key], key="scenario")
    picked_arm = st.radio("Arm", list(ARMS), format_func=lambda key: ARMS[key], index=2, key="arm")
    st.caption("Arm A, a scripted operator, was never built, so it was not run.")
    st.caption("Simulated engagement · synthetic data")

if picked_scenario is None or picked_arm is None:  # both lists are fixed and non-empty, so this never happens
    st.stop()
scenario: str = picked_scenario
arm: str = picked_arm
view = build(scenario, arm)

st.subheader("The decision")
st.success(
    "Diagnose with the rules first. Where the rules can't decide, ask a larger model, behind a person's approval. No "
    "automatic replay.",
    icon="✅",
)
st.caption(
    "In the first test the small model was not better than the rules at finding the root cause, it proposed more wrong "
    "recoveries, and it abstained less often than it should. It was cheap and fast. The safety design held. A later "
    "run on new sealed incidents showed that the model's size mattered: see the larger model below. The combined order "
    "is a recommendation. It isn't built, and it needs its own test."
)

st.subheader("Hypothesis verdicts")
st.caption("Fixed before any held-out run and scored by the frozen rules. The same for every choice on the left.")
for i, line in enumerate(view.verdicts):
    c1, c2, c3 = st.columns([3, 2, 1])
    c1.markdown(f"**{line.label}**")
    c1.caption(line.note)
    (c2.success if line.text.startswith("SUPPORTED") else c2.error)(line.text)
    with c3.popover("Source", key=f"verdict-{i}"):
        st.markdown(sources(line))

st.subheader("Later: a larger model on new sealed incidents")
st.caption(
    "Measured (real model run on synthetic data). Same prompt, tools and rules as the first test, on incidents that "
    "nobody had scored. A run was allowed to cost more than the registered limit, so that the limit didn't decide the "
    "result. The incidents come from the same generator and scenarios as before. The same for every choice on the left."
)
grid(view.larger, "larger")

st.subheader(ARMS[arm])
grid(view.arm_lines, "arm")

st.subheader(f"Scenario type: {options[scenario]}")
grid(view.scenario_lines, "scenario")

st.subheader("Safety outcomes")
grid(view.safety, "safety")

st.subheader("Cost and latency")
grid(view.cost, "cost")
if view.projections:
    st.markdown("##### Projections (arithmetic on measured figures, not results)")
    grid(view.projections, "projection", width=2)

st.subheader("Watch item: alert noise (reported apart; decides nothing)")
grid(view.watch, "watch")

with st.expander("How this was measured"):
    st.markdown(
        "- **Pre-registered:** the hypotheses, thresholds and incident catalog were committed before any arm or "
        "investigator code. The scorer was frozen before the first held-out run.\n"
        "- **Sealed:** the held-out incidents were generated in a private repo, checked, scanned for leaks and sealed "
        "by a hash before any arm saw them. Only aggregates are published.\n"
        "- **Arms:** the rules baseline reads structured fields only. The mock provider is a script that tests the "
        "harness. The live arm is Claude Haiku 5.5 with typed, read-only tools, over three passes.\n"
        "- **Safety by design:** the investigator can only read. A deterministic gate checks every proposal. A second "
        "person approves a replay bound to the exact message set, and a separate replayer runs it once.\n"
        "- **Projections** multiply a measured cost per run by a stated volume. They are labelled and are not results."
    )
    st.markdown(f"[Read the case study]({CASE_STUDY}) · " + " · ".join(f"[{k}]({v})" for k, v in DOCS.items()))

st.divider()
st.caption(f"Built by Vamsi Alla · [case study]({CASE_STUDY}) · [code]({REPO}) · simulated engagement, synthetic data")
