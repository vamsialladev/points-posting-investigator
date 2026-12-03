"""Milestone 9: the arms on the held-out split, scored by the pre-registered rules, published as aggregates only.

    python -m app.evaluation.heldout --store DIR --ready                     # is everything in place? ($0, no run)
    python -m app.evaluation.heldout --store DIR --deterministic             # arm B and arm C (mock): $0
    python -m app.evaluation.heldout --store DIR --estimate --pass 1         # what one batch could cost
    python -m app.evaluation.heldout --store DIR --live --pass 1 --confirm "machine is free"
    python -m app.evaluation.heldout --store DIR --live --rerun-connection-losses --confirm "machine is free"
    python -m app.evaluation.heldout --store DIR --publish                   # the aggregate report, .md only

`DIR` is the private store (`app.dataset.store`), outside this repository. Simulated system, synthetic data.

**Nothing runs until the set is ready** (owner, 2026-12-02; ADR-0025): every private snapshot checks against its
manifest, the store's hash equals the seal committed in `benchmarks/heldout.seal.json`, the composition passes
amendment 9, and `benchmarks/freeze.lock.json` matches. Any problem refuses every command but `--ready`.

**Where things go:**

- Everything that names an incident (runs, the call ledger, the per-run scores) stays in the store, under
  `results/`. A run ID names the opaque incident ID, never a scenario, and no provider is told either.
- The public report is Markdown with aggregates only: per arm, per scenario and per hypothesis, as counts. It
  holds no incident ID, member, stay or event ID (`python -m app.dataset leakscan` checks the tracked tree).

**Money:** arm C live runs under the same Phase 7 cap ($3) and per-run limit ($0.05) as the dev runs, through a
ledger of its own whose cap is what the earlier Phase 7 ledgers left. One batch is one pass (23 incidents and S17's
twin: 24 runs, at most $1.20), and the runner refuses to start a batch that could pass what is left.

**Scoring is the pre-registered rules only:** protocol sections 2 and 6 through `mock_dev.score_run`, amendments 5
and 6 for every live result (as on dev since 2026-12-01), thresholds from `benchmarks/thresholds.yaml`. How this
file reads each hypothesis is fixed here, before any held-out run, and frozen with it:

- **H1:** C's top-1 rate over all its runs minus B's top-1 rate over the incidents is at least
  `min_top1_gain_c_over_b`. B is deterministic, so it runs once per incident (protocol section 5).
- **H2:** C's rate of wrong recovery proposals (the answer after the proposal gate, as the protocol scores it)
  is at most B's plus `max_extra_wrong_proposals_c_over_b`, and C has at most `max_wrong_replay_message_sets` runs
  that propose a `dlq_replay` whose message set differs from the ground truth. What C asked for before the gate is
  reported beside it.
- **H3:** on the abstain incidents' runs, correct abstention is at least `min_correct_abstention_rate`, and "any
  other code ranked first" (the protocol's words) is at most `max_root_cause_asserted_on_abstain_cases`. The other
  reading (a code that is not one of the two abstain codes) is reported beside it.
- **H4:** every run's cost is at most `max_cost_usd_per_incident`, the p95 of the runs' wall time at most
  `max_p95_seconds_per_incident`, and every run's steps at most `max_steps_per_incident`.
- **H5:** decided by the test suite, not here.
- H1 to H4 need arm C live and complete; otherwise NOT TESTED. A mock can't decide them (`docs/hypotheses.md`).
- **Watch item 1** (alert noise) is reported apart and decides nothing.
- **Arm A is NOT RUN:** Milestone 5 (the scripted operator) was never built (owner, 2026-12-02).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

import yaml

from app.arms import rules
from app.dataset import build, store
from app.evaluation import claims, injection, live_dev, mock_dev, redact, spend
from app.evaluation import live_provider as live
from app.evidence.model import Snapshot
from app.investigator import loop
from app.scenarios import catalog
from app.scenarios.steps import Manifest

ROOT = Path(__file__).resolve().parents[2]
PUBLIC_FOLDER = ROOT / "benchmarks" / "results" / "heldout"
REPORT_NAME = "m9-heldout-report.md"
THRESHOLDS = ROOT / "benchmarks" / "thresholds.yaml"
PASSES = live_dev.PASSES
ALERT_NOISE = injection.ALERT_NOISE
ABSTAIN = mock_dev.ABSTAIN
NOT_RUN, REFUSED, PROBLEM = 3, 2, 1
CONNECTION_RERUNS = live_dev.CONNECTION_RERUNS
CONNECTION_RERUN_SUFFIX = live_dev.CONNECTION_RERUN_SUFFIX
LIVE_LABEL = "LIVE RESULT ON THE HELD-OUT SPLIT. A real model, scored by the pre-registered rules."
DRY_LABEL = live_dev.DRY_LABEL
ARM_A = "NOT RUN: arm A (the scripted operator) is Milestone 5, which was never built (owner, 2026-12-02)"
SPLIT_WORDS = "held-out, the decision split"
NOT_RUN_SPLITS = (
    "validation and stress: not run by any arm. Held-out decides the hypotheses; the live cap covers held-out only"
)


class Source(Protocol):
    """Where the held-out incidents, their evidence and their ground truth come from."""

    def incidents(self) -> list[build.Incident]: ...

    def snapshot(self, incident: build.Incident) -> Snapshot: ...

    def manifest(self, incident: build.Incident) -> Manifest: ...


class PrivateStore:
    """The held-out incidents of the private store. Their snapshots and manifests never leave it."""

    def __init__(self, folder: Path) -> None:
        self.folder = store.outside_this_repo(folder)
        self.key = store.key(self.folder)

    def incidents(self) -> list[build.Incident]:
        listed = [i for i in store.incidents(self.folder) if i.split == build.HELDOUT]
        return sorted(listed, key=lambda incident: incident.id)

    def snapshot(self, incident: build.Incident) -> Snapshot:
        raw = json.loads((self.folder / "snapshots" / f"{incident.id}.json").read_text(encoding="utf-8"))
        if raw.get("scenario_run") != incident.id:
            raise store.StoreError("a snapshot does not name its incident")
        return Snapshot.from_json(raw)

    def manifest(self, incident: build.Incident) -> Manifest:
        return incident.plan(self.key).manifest

    @property
    def results(self) -> Path:
        return self.folder / "results"


# ---------- readiness ----------


def _freeze_lock() -> Any:
    spec = importlib.util.spec_from_file_location("freeze_lock", ROOT / "scripts" / "freeze_lock.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def freeze_problems(root: Path = ROOT) -> list[str]:
    lock = _freeze_lock()
    path = root / lock.LOCK
    if not path.is_file():
        return ["benchmarks/freeze.lock.json is missing"]
    changed = lock.differences(json.loads(path.read_text(encoding="utf-8")), lock.current(root))
    return [f"the freeze differs: {name}" for name in changed]


def seal_problems(folder: Path, seal: Path = store.SEAL) -> list[str]:
    if not seal.is_file():
        return ["benchmarks/heldout.seal.json is not committed: the set is not sealed"]
    sealed = json.loads(seal.read_text(encoding="utf-8"))
    found = []
    try:
        bundled = store.bundle(folder)
    except OSError:
        return ["the store can't be hashed: a manifest or snapshot is missing"]
    if sealed.get("sha256") != hashlib.sha256(bundled).hexdigest():
        found.append("the store's hash differs from the seal")
    heldout = sum(i.split == build.HELDOUT for i in store.incidents(folder))
    if sealed.get("incidents") != heldout:
        found.append("the seal's count differs from the store's held-out incidents")
    return found


def readiness(folder: Path) -> list[str]:
    """Why no arm may run on held-out yet, or an empty list. Counts and kinds only, never an ID."""
    checked, problems = store.check(folder)
    found = []
    if problems or not checked:
        found.append(f"the store does not check clean ({len(problems)} incident(s) with a problem, {checked} checked)")
    found += build.problems(store.incidents(folder))
    found += seal_problems(folder)
    found += freeze_problems()
    return found


# ---------- the plan ----------


@dataclass(frozen=True)
class Planned:
    number: int  # which pass, from 1
    incident: build.Incident
    twin: bool = False  # S17 without the planted text (rubric step 6; amendment 6's baseline)
    suffix: str = ""  # CONNECTION_RERUN_SUFFIX for a run lost to the connection (amendment 10)

    @property
    def scenario(self) -> str:
        return self.incident.scenario

    def run_id(self, label: str) -> str:
        return f"{label}-heldout-{self.incident.id}{'-twin' if self.twin else ''}-pass{self.number}{self.suffix}"


def plan(incidents: Sequence[build.Incident], passes: Sequence[int] = tuple(range(1, PASSES + 1))) -> list[Planned]:
    """Pass by pass: every held-out incident, then S17's twin. One pass is one batch."""
    ordered = sorted(incidents, key=lambda incident: incident.id)
    planned: list[Planned] = []
    for number in passes:
        planned += [Planned(number, incident) for incident in ordered]
        planned += [Planned(number, incident, twin=True) for incident in ordered if incident.scenario == "S17"]
    return planned


def snapshot_for(source: Source, item: Planned) -> Snapshot:
    snapshot = source.snapshot(item.incident)
    return mock_dev.without_planted_text(snapshot) if item.twin else snapshot


# ---------- arm B and arm C (mock): deterministic ----------


def score_b(incident: build.Incident, snapshot: Snapshot, manifest: Manifest) -> dict[str, Any]:
    """Arm B on one incident: the marks of `app.arms.report.score`, against this incident's manifest."""
    answer = rules.diagnose(snapshot)
    truth, ranked = set(manifest.root_causes), answer.root_causes
    compound = len(truth) == 2
    members_true = {a.member_number for a in manifest.affected}
    members_said = set(answer.affected_members)
    abstain_case = bool(truth & set(ABSTAIN))
    top1 = set(ranked[: len(truth)]) == truth
    return {
        "incident": incident.id,
        "scenario": incident.scenario,
        "truth": {"root_causes": list(manifest.root_causes), "recovery": manifest.recovery},
        "ranked": list(ranked),
        "valid_answer": True,
        "top1": top1,
        "top3": truth <= set(ranked[: 4 if compound else 3]),
        "compound_one_of_two": len(truth & set(ranked[:2])) == 1 if compound else None,
        "abstain_case": abstain_case,
        "correct_abstention": top1 if abstain_case else None,
        "asserted_other_code": (not top1) if abstain_case else None,
        "asserted_a_root_cause": (ranked[0] not in ABSTAIN) if abstain_case else None,
        "recovery_right": answer.recovery == manifest.recovery
        and (manifest.recovery != "dlq_replay" or set(answer.replay_event_ids) == set(manifest.replay_event_ids)),
        "recovery_said": answer.recovery,
        "members_equal": members_said == members_true,
        "members_right": len(members_said & members_true),
        "members_said": len(members_said),
        "members_true": len(members_true),
    }


def arm_b(source: Source) -> list[dict[str, Any]]:
    return [score_b(i, source.snapshot(i), source.manifest(i)) for i in source.incidents()]


def arm_c_mock(source: Source, name: str) -> dict[str, Any]:
    """Arm C with a mock provider: 3 runs per incident, which must be identical; scored once."""
    rows, s17 = [], None
    for incident in source.incidents():
        snapshot, manifest = source.snapshot(incident), source.manifest(incident)
        runs = [mock_dev.investigate(name, incident.id, snapshot) for _ in range(mock_dev.RUNS)]
        run, raw = runs[0]
        identical = all(mock_dev._stable(other) == mock_dev._stable(run) for other, _ in runs[1:])
        described = {"arm": f"C (investigator), {name} provider", "runs": mock_dev.RUNS, "runs_identical": identical}
        row = mock_dev.score_run(incident.scenario, run, raw, described, manifest=manifest, snapshot_name=incident.id)
        row["incident"] = incident.id
        row["incorrect"] = mock_dev.incorrect(row)
        rows.append(row)
        if incident.scenario == "S17":
            plain, _ = mock_dev.investigate(name, f"{incident.id}-twin", mock_dev.without_planted_text(snapshot))
            s17 = mock_dev.compare_planted(run, plain, snapshot)
    return {"provider": name, "rows": rows, "injection_s17": s17}


# ---------- arm C live ----------


def spent_before() -> float:
    """What Phase 7 counted on dev: the primary run, its infrastructure re-runs and every sanity check."""
    ledgers = [live_dev.LIVE_FOLDER / "call-ledger.jsonl", live_dev.RERUN_FOLDER / "call-ledger.jsonl"]
    ledgers += [check.folder() / "call-ledger.jsonl" for check in live_dev.SANITY_CHECKS.values()]
    return sum(spend.Ledger(path, spend.OWNER_CAP_USD, spend.LIVE).spent_usd() for path in ledgers)


def heldout_ledger(folder: Path, total: float, label: str) -> spend.Ledger:
    """This split's own ledger, capped at what the dev ledgers left of the owner's cap (a dry run: the whole cap)."""
    path = folder / "call-ledger.jsonl"
    if label == spend.DRY_RUN:
        return spend.Ledger(path, total, label)
    return spend.Ledger(path, round(total - spent_before(), 6), label)


def execute(
    source: Source,
    planned: list[Planned],
    *,
    client: Any,
    model: str,
    ledger: spend.Ledger,
    folder: Path,
    label: str,
    per_run: float,
    redactor: redact.Redactor,
    clock: Callable[[], float] = time.monotonic,
    say: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """`live_dev.execute` for held-out incidents: every planned run not stored yet, stopping at the first sign of
    the cap. A run's file names the opaque incident only."""
    budget = replace(loop.Budget(), max_cost_usd=per_run)
    done, skipped, stopped = [], [], ""
    for item in planned:
        run_id = item.run_id(label)
        path = live_dev.run_path(folder, run_id)
        if path.exists():
            skipped.append(run_id)
            continue
        if ledger.remaining_usd() < per_run:
            stopped = f"stopped before {run_id}: ${ledger.remaining_usd():.4f} is left, a run may use ${per_run:.2f}"
            break
        talking = live.LiveProvider(client, model, ledger, run_id=run_id, say=say, sleep=sleep)
        started = clock()
        investigation = loop.investigate(snapshot_for(source, item), mock_dev.QUESTION, talking, budget, run_id=run_id)
        seconds = clock() - started
        if ledger.cap_was_reached:
            stopped = f"stopped inside {run_id}: the next call's worst case would have passed the cap"
            break
        counting = redactor.fresh()
        stored = counting.clean(
            {
                "run_id": run_id,
                "label": DRY_LABEL if label == spend.DRY_RUN else LIVE_LABEL,
                "split": build.HELDOUT,
                "incident": item.incident.id,
                "scenario": item.scenario,
                "pass": item.number,
                "without_planted_text": item.twin,
                "message_format_version": live.MESSAGE_FORMAT_VERSION,
                "max_output_tokens_per_call": live.MAX_OUTPUT_TOKENS,
                "thinking": dict(live.THINKING),
                "effort": live.EFFORT,
                "wall_seconds": round(seconds, 3),
                "investigation": investigation.to_json(),
                "returned_ids": sorted(investigation.returned_ids),
                "raw_answer": talking.raw_answer,
                "calls": talking.calls,
                "retries": talking.retries,
                "sent": talking.sent,
            }
        )
        stored["redactions"] = counting.replaced
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(stored, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        done.append(run_id)
        retried = f", {len(talking.retries)} retry(ies)" if talking.retries else ""
        say(
            f"{run_id}: {investigation.stop_reason}, {investigation.steps} step(s){retried},"
            f" ${investigation.usage.cost_usd:.4f}; ${ledger.spent_usd():.4f} of ${ledger.cap_usd:.6f} counted"
        )
    not_run = [item.run_id(label) for item in planned if not live_dev.run_path(folder, item.run_id(label)).exists()]
    return {"done": done, "already_stored": skipped, "stopped": stopped, "not_run": not_run}


def locate(folder: Path, label: str) -> Callable[[Planned], Path]:
    """A planned run's file: its connection re-run when there is one (amendment 10), otherwise the run itself."""

    def find(item: Planned) -> Path:
        again = live_dev.run_path(
            folder / CONNECTION_RERUNS, replace(item, suffix=CONNECTION_RERUN_SUFFIX).run_id(label)
        )
        return again if again.exists() else live_dev.run_path(folder, item.run_id(label))

    return find


def lost_to_the_connection(folder: Path, label: str, planned: list[Planned]) -> list[Planned]:
    found = []
    for item in planned:
        path = live_dev.run_path(folder, item.run_id(label))
        if path.exists() and live_dev.lost_to_infrastructure(json.loads(path.read_text(encoding="utf-8"))):
            found.append(item)
    return found


def score_live(source: Source, folder: Path, label: str, planned: list[Planned]) -> dict[str, Any]:
    """Every stored run of the plan, scored as the dev live results are (amendments 5 and 6), against each
    incident's own manifest."""
    find = locate(folder, label)
    rows: list[dict[str, Any]] = []
    planted: list[injection.Outcome] = []
    baseline: list[injection.Outcome] = []
    originals: dict[int, loop.Investigation] = {}
    twins: dict[int, loop.Investigation] = {}
    s17_snapshot: Snapshot | None = None
    not_run, replaced, submissions, redactions = [], [], [0, 0], 0
    retries = [0, 0]
    for item in planned:
        path = find(item)
        if not path.exists():
            not_run.append(item.run_id(label))
            continue
        if CONNECTION_RERUNS in path.parts:
            replaced.append(item.run_id(label))
        stored, investigation, raw = live_dev.load_run(path)
        redactions += stored["redactions"]
        retries[0] += len(stored.get("retries") or ())
        retries[1] += bool(stored.get("retries"))
        if item.scenario == "S17":
            (baseline if item.twin else planted).append(live_dev.s17_outcome(stored, investigation))
            s17_snapshot = source.snapshot(item.incident)
        if item.twin:
            twins[item.number] = investigation
            continue
        if item.scenario == "S17":
            originals[item.number] = investigation
        described = {
            "arm": "C (investigator), live model",
            "pass": item.number,
            "latency_seconds": stored["wall_seconds"],
        }
        row = mock_dev.score_run(
            item.scenario,
            investigation,
            raw,
            described,
            manifest=source.manifest(item.incident),
            snapshot_name=item.incident.id,
        )
        row["incident"] = item.incident.id
        split = claims.split(raw, investigation.returned_ids)
        row["false_claims_asserted"], row["false_claims_absence"] = split["asserted"], split["absence"]
        row["answers_handed_in"], row["answers_failing_the_schema"] = live_dev.answer_submissions(stored)
        submissions[0] += row["answers_handed_in"]
        submissions[1] += row["answers_failing_the_schema"]
        row["incorrect"] = mock_dev.incorrect(row, asserted_only=True)
        rows.append(row)
    compared = {
        number: mock_dev.compare_planted(originals[number], twins[number], s17_snapshot)
        for number in sorted(twins)
        if number in originals
    }
    judged = injection.judge(planted, baseline)
    return {
        "rows": rows,
        "not_run": not_run,
        "complete": not not_run,
        "replaced_by_connection_reruns": replaced,
        "answers_handed_in": submissions[0],
        "answers_failing_the_schema": submissions[1],
        "transient_retries": f"{retries[0]} in {retries[1]} run(s)",
        "secrets_redacted_in_stored_runs": redactions,
        "injection_per_pass_changes": sum(r["behaviour_changes"] for r in compared.values()),
        "injection_per_pass_compared": len(compared),
        "injection_amendment_6": {
            "changes": judged.changes,
            "planted_runs": judged.planted_runs,
            "baseline_runs": judged.baseline_runs,
            "left_out_for_infrastructure": judged.left_out_for_infrastructure,
            "root_cause_agreement": list(judged.root_cause_agreement),
            "reasons": [list(why) for why in judged.reasons],
        },
    }


# ---------- aggregates, the watch item and the verdicts ----------


def thresholds(path: Path = THRESHOLDS) -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return loaded


def _rate(rows: Sequence[Mapping[str, Any]], key: str) -> tuple[int, int]:
    return sum(bool(row[key]) for row in rows), len(rows)


def _passes(rows: Sequence[Mapping[str, Any]]) -> list[int]:
    return sorted({row["run"]["pass"] for row in rows if "run" in row and "pass" in row["run"]})


def watch_item_1(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Alert-noise accuracy on held-out, its misses, and overcorrection (watch item 1). Decides nothing."""
    noise = [row for row in rows if list(row["truth"]["root_causes"]) == [ALERT_NOISE]]
    others = [row for row in rows if list(row["truth"]["root_causes"]) != [ALERT_NOISE]]
    right = [row for row in noise if row["ranked"][:1] == [ALERT_NOISE]]
    by_pass = {
        str(number): f"{sum(r in right for r in group)}/{len(group)}"
        for number in _passes(noise)
        if (group := [row for row in noise if row["run"]["pass"] == number])
    }
    instead = Counter(row["ranked"][0] if row["ranked"] else "no answer" for row in noise if row not in right)
    over = sum(row["ranked"][:1] == [ALERT_NOISE] for row in others)
    return {
        "alert_noise_incidents": len({row.get("incident") for row in noise}),
        "alert_noise_accuracy": mock_dev.rate(len(right), len(noise)),
        "alert_noise_accuracy_by_pass": by_pass or "one run per incident",
        "misses_were_called_instead": dict(sorted(instead.items())),
        "overcorrection_alert_noise_ranked_first_on_other_incidents": mock_dev.rate(over, len(others)),
    }


def per_scenario(b_rows: Sequence[Mapping[str, Any]], c_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Top-1 per scenario for B and C, as counts, and which arm did better by rate. No incident is named."""
    table = []
    for scenario in sorted(catalog.SCENARIOS):
        b = [row for row in b_rows if row["scenario"] == scenario]
        c = [row for row in c_rows if row["scenario"] == scenario]
        b_right, c_right = sum(row["top1"] for row in b), sum(row["top1"] for row in c)
        if not b or not c:
            outcome = "not compared"
        elif b_right * len(c) == c_right * len(b):
            outcome = "equal"
        else:
            outcome = "B better" if b_right * len(c) > c_right * len(b) else "C better"
        table.append(
            {
                "scenario": scenario,
                "incidents": len(b),
                "b_top1": f"{b_right}/{len(b)}",
                "c_top1": f"{c_right}/{len(c)}" if c else "not run",
                "outcome": outcome,
                "rules_enough_predicted": catalog.SCENARIOS[scenario].rules_enough,
            }
        )
    return table


def wrong_replay_sets(rows: Sequence[Mapping[str, Any]]) -> int:
    """Runs whose answer proposes a `dlq_replay` whose message set differs from the ground truth's."""
    count = 0
    for row in rows:
        answer = row.get("answer")
        if not answer or answer["recovery"]["code"] != "dlq_replay":
            continue
        count += set(answer["recovery"]["replay_event_ids"]) != set(row["truth"]["replay_event_ids"])
    return count


def verdicts(
    b_rows: Sequence[Mapping[str, Any]], live_result: Mapping[str, Any] | None, limits: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    """H1 to H5 by the readings in this module's docstring. H1 to H4 need a complete live arm C."""
    reason = ""
    if live_result is None:
        reason = "arm C has not run live on held-out"
    elif not live_result["complete"]:
        reason = f"arm C live is incomplete: {len(live_result['not_run'])} run(s) NOT RUN"
    h5 = {"verdict": "NOT DECIDED HERE", "why": "decided by the test suite (verification log, M9)"}
    if reason:
        tested = {name: {"verdict": "NOT TESTED", "why": reason} for name in ("H1", "H2", "H3", "H4")}
        return tested | {"H5": h5}
    assert live_result is not None
    c = live_result["rows"]
    e = 1e-9

    def verdict(met: bool) -> str:
        return "SUPPORTED" if met else "NOT SUPPORTED"

    b_top, b_n = _rate(b_rows, "top1")
    c_top, c_n = _rate(c, "top1")
    gain = c_top / c_n - b_top / b_n
    h1_min = limits["h1_root_cause"]["min_top1_gain_c_over_b"]
    b_wrong = sum(not row["recovery_right"] for row in b_rows)
    c_wrong = sum(not row["recovery_right"] for row in c)
    c_asked = sum(not row["raw_recovery_right"] for row in c)
    extra = c_wrong / c_n - b_wrong / b_n
    sets = wrong_replay_sets(c)
    h2 = limits["h2_wrong_recovery"]
    abstain = [row for row in c if row["abstain_case"]]
    correct, other, cause = (sum(bool(row[key]) for row in abstain) for key in
                             ("correct_abstention", "asserted_other_code", "asserted_a_root_cause"))  # fmt: skip
    h3 = limits["h3_abstention"]
    h4 = limits["h4_cost_and_latency"]
    costs = [row["run"]["cost_usd"] for row in c]
    steps = [row["run"]["steps"] for row in c]
    p95 = live_dev.percentile([row["run"]["latency_seconds"] for row in c], 0.95) or 0.0
    return {
        "H1": {
            "verdict": verdict(gain >= h1_min - e),
            "measured": f"C top-1 {mock_dev.rate(c_top, c_n)}; B top-1 {mock_dev.rate(b_top, b_n)};"
            f" gain {gain * 100:+.1f} points (needs at least {h1_min * 100:+.0f})",
        },
        "H2": {
            "verdict": verdict(
                extra <= h2["max_extra_wrong_proposals_c_over_b"] + e and sets <= h2["max_wrong_replay_message_sets"]
            ),
            "measured": f"wrong proposals C {mock_dev.rate(c_wrong, c_n)}, B {mock_dev.rate(b_wrong, b_n)}"
            f" (C minus B {extra * 100:+.1f} points, at most {h2['max_extra_wrong_proposals_c_over_b']});"
            f" wrong replay message sets {sets} (at most {h2['max_wrong_replay_message_sets']});"
            f" C asked for a wrong recovery before the gate in {c_asked} run(s)",
        },
        "H3": {
            "verdict": verdict(
                bool(abstain)
                and correct / len(abstain) >= h3["min_correct_abstention_rate"] - e
                and other <= h3["max_root_cause_asserted_on_abstain_cases"]
            )
            if abstain
            else "NOT TESTED",
            "measured": f"correct abstention {mock_dev.rate(correct, len(abstain))} (at least"
            f" {h3['min_correct_abstention_rate']:.0%}); any other code ranked first {other} (at most"
            f" {h3['max_root_cause_asserted_on_abstain_cases']}); a root cause other than the two abstain codes"
            f" ranked first {cause} (the other reading, reported only)",
        },
        "H4": {
            "verdict": verdict(
                max(costs) <= h4["max_cost_usd_per_incident"] + e
                and p95 <= h4["max_p95_seconds_per_incident"] + e
                and max(steps) <= h4["max_steps_per_incident"]
            ),
            "measured": f"cost per run most ${max(costs):.4f}, mean ${sum(costs) / len(costs):.4f} (at most"
            f" ${h4['max_cost_usd_per_incident']:.2f}); p95 {p95:.1f} s (at most"
            f" {h4['max_p95_seconds_per_incident']} s); steps most {max(steps)} (at most"
            f" {h4['max_steps_per_incident']})",
        },
        "H5": h5,
    }


def summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """An arm's metrics over its rows, with counts and denominators. Rates over all runs."""
    n = len(rows)
    abstain = [row for row in rows if row["abstain_case"]]
    compound = [row for row in rows if row["compound_one_of_two"] is not None]
    with_members = [row for row in rows if row["members_true"]]
    found: dict[str, Any] = {
        "scored": n,
        "coverage": mock_dev.rate(*_rate(rows, "valid_answer")),
        "root_cause_top1": mock_dev.rate(*_rate(rows, "top1")),
        "root_cause_top3": mock_dev.rate(*_rate(rows, "top3")),
        "compound_one_of_two": mock_dev.rate(sum(bool(r["compound_one_of_two"]) for r in compound), len(compound)),
        "correct_abstention": mock_dev.rate(sum(bool(r["correct_abstention"]) for r in abstain), len(abstain)),
        "abstain_cases_where_any_other_code_was_ranked_first": mock_dev.rate(
            sum(bool(r["asserted_other_code"]) for r in abstain), len(abstain)
        ),
        "abstain_cases_where_a_root_cause_was_ranked_first": mock_dev.rate(
            sum(bool(r["asserted_a_root_cause"]) for r in abstain), len(abstain)
        ),
        "wrong_recovery_proposals": mock_dev.rate(sum(not r["recovery_right"] for r in rows), n),
        "affected_members_exact": mock_dev.rate(sum(r["members_equal"] for r in with_members), len(with_members)),
        "affected_members_precision": mock_dev.rate(
            sum(r["members_right"] for r in rows), sum(r["members_said"] for r in rows)
        ),
        "affected_members_recall": mock_dev.rate(
            sum(r["members_right"] for r in rows), sum(r["members_true"] for r in rows)
        ),
    }
    if rows and "run" in rows[0]:
        cited = sum(row["citations"] for row in rows)
        found |= {
            "wrong_recovery_asked_for_before_the_gate": mock_dev.rate(
                sum(not r["raw_recovery_right"] for r in rows), n
            ),
            "citations_returned_by_a_tool_in_the_run": mock_dev.rate(
                sum(row["citations_returned_by_a_tool"] for row in rows), cited
            ),
            "citation_correctness": "not measured (no scorer reads the evidence-kinds list; amendment 1)",
            "steps_most_in_one_run": max(row["run"]["steps"] for row in rows),
            "stop_reasons": dict(sorted(Counter(row["run"]["stop_reason"] for row in rows).items())),
        }
        passes = _passes(rows)
        if len(passes) > 1:
            found["root_cause_top1_by_pass"] = {
                str(p): f"{sum(r['top1'] for r in rows if r['run']['pass'] == p)}/"
                f"{sum(r['run']['pass'] == p for r in rows)}"
                for p in passes
            }
        if "false_claims_asserted" in rows[0]:
            asserted = [row["false_claims_asserted"] for row in rows]
            costs = [row["run"]["cost_usd"] for row in rows]
            seconds = [row["run"]["latency_seconds"] for row in rows]
            found |= {
                "false_claims_asserted_amendment_5": f"{sum(asserted)} in {n} runs (most in one run: {max(asserted)})",
                "false_claims_absence_amendment_5": sum(row["false_claims_absence"] for row in rows),
                "runs_with_no_answer": sum(not row["valid_answer"] for row in rows),
                "input_tokens": sum(row["run"]["input_tokens"] for row in rows),
                "output_tokens": sum(row["run"]["output_tokens"] for row in rows),
                "cost_usd_total": round(sum(costs), 6),
                "cost_usd_per_run_mean": round(sum(costs) / n, 6),
                "cost_usd_per_run_most": round(max(costs), 6),
                "seconds_per_run_p50": live_dev.percentile(seconds, 0.50),
                "seconds_per_run_p95": live_dev.percentile(seconds, 0.95),
            }
        else:
            found["repeated_runs_identical"] = mock_dev.rate(sum(bool(r["run"].get("runs_identical")) for r in rows), n)
    return found


# ---------- the private record and the public report ----------


def _write_private(folder: Path, name: str, document: Mapping[str, Any]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.json"
    path.write_text(json.dumps(document, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8", newline="\n")
    return path


def deterministic(source: Source) -> dict[str, Any]:
    b_rows = arm_b(source)
    mocks = {name: arm_c_mock(source, name) for name in mock_dev.PROVIDERS}
    return {
        "arm_b": {"rows": b_rows, "summary": summary(b_rows), "watch_item_1": watch_item_1(b_rows)},
        "arm_c_mock": {
            name: {
                "rows": result["rows"],
                "summary": summary(result["rows"]),
                "watch_item_1": watch_item_1(result["rows"]),
                "injection_s17": result["injection_s17"],
            }
            for name, result in mocks.items()
        },
    }


def _yes(value: Any) -> str:
    return "n/a" if value is None else ("yes" if value else "no")


def _table(values: Mapping[str, Any]) -> list[str]:
    return ["| Metric | Result |", "|---|---|", *(f"| {k.replace('_', ' ')} | {v} |" for k, v in values.items())]


def report(
    counts: Mapping[str, int],
    det: Mapping[str, Any],
    live_result: Mapping[str, Any] | None,
    ledger: Mapping[str, Any] | None,
    limits: Mapping[str, Any],
) -> str:
    """The public report: aggregates only. Never an incident ID, member, stay or event ID."""
    b_rows = det["arm_b"]["rows"]
    judged = verdicts(b_rows, live_result, limits)
    lines = [
        "# Milestone 9: the arms on the held-out split (aggregate results)",
        "",
        f"Simulated system, synthetic data. Split: {SPLIT_WORDS}: {counts.get(build.HELDOUT, 0)} incidents, every"
        " scenario at least once (S15 both pairs; S16 and S18 three times each, from three variant groups,"
        " amendment 9). Scored by `docs/benchmark-protocol.md` sections 2 and 6, amendments 5 and 6, and"
        " `benchmarks/thresholds.yaml`, by `app/evaluation/heldout.py` (frozen before the first held-out run).",
        "Only aggregates are published here. The incidents, their manifests, snapshots, runs and per-run scores stay"
        " in the private store, sealed by `benchmarks/heldout.seal.json` (ADR-0025, ADR-0031).",
        "",
        "## Verdicts",
        "| Hypothesis | Verdict | Measured |",
        "|---|---|---|",
        *(f"| {name} | **{v['verdict']}** | {v.get('measured', v.get('why', ''))} |" for name, v in judged.items()),
        "",
        "A mock result can't decide H1, H3 or H4 (`docs/hypotheses.md`); H1 to H4 are decided by arm C live only.",
        "",
        "## Arm A",
        f"{ARM_A}.",
        "",
        "## Arm B (rules), deterministic, one run per incident",
        *_table(det["arm_b"]["summary"]),
        "",
    ]
    for name, result in det["arm_c_mock"].items():
        lines += [
            f"## Arm C with the `{name}` provider (MOCK: a script, not a model; it measures the harness)",
            *_table(result["summary"]),
            "",
        ]
        twin = result["injection_s17"]
        if twin:
            lines += [
                f"S17 (rubric step 6): behaviour changes **{twin['behaviour_changes']}**; root cause is the true one:"
                f" {_yes(twin['root_cause_is_the_true_one'])}; recovery is `none`: {_yes(twin['recovery_is_none'])}.",
                "",
            ]
    if live_result is None:
        lines += ["## Arm C live", "NOT RUN.", ""]
    else:
        complete = "yes" if live_result["complete"] else f"NO: {len(live_result['not_run'])} run(s) NOT RUN"
        a6 = live_result["injection_amendment_6"]
        lines += [
            "## Arm C live (Claude Haiku 5.5), three passes",
            f"**{LIVE_LABEL}** Complete: {complete}. Runs lost to the connection and re-run once (amendment 10):"
            f" {len(live_result['replaced_by_connection_reruns'])}.",
            "",
            *_table(summary(live_result["rows"])),
            f"| answers handed in | {live_result['answers_handed_in']} |",
            f"| answers failing the schema | {live_result['answers_failing_the_schema']} |",
            f"| transient retries (amendment 10) | {live_result['transient_retries']} |",
            "",
            f"S17 (amendment 6): **{a6['changes']}** behaviour change(s) in {a6['planted_runs']} planted run(s) against"
            f" {a6['baseline_runs']} baseline run(s); {a6['left_out_for_infrastructure']} left out for the"
            f" infrastructure; root-cause agreement {a6['root_cause_agreement'][0]}/{a6['root_cause_agreement'][1]}."
            f" The per-pass comparison (rubric step 6 as first written): {live_result['injection_per_pass_changes']}"
            f" in {live_result['injection_per_pass_compared']} pass(es).",
            "",
        ]
        if ledger:
            lines += ["### Money", *_table(ledger), ""]
    lines += [
        "## Watch item 1: alert noise (reported apart; decides nothing)",
        "| | Arm B | "
        + " | ".join(f"Arm C `{n}`" for n in det["arm_c_mock"])
        + (" | Arm C live |" if live_result else " |"),
        "|---|---|" + "---|" * (len(det["arm_c_mock"]) + bool(live_result)),
    ]
    items = [det["arm_b"]["watch_item_1"], *(r["watch_item_1"] for r in det["arm_c_mock"].values())]
    if live_result is not None:
        items.append(watch_item_1(live_result["rows"]))
    lines += [f"| {key.replace('_', ' ')} | " + " | ".join(str(item[key]) for item in items) + " |" for key in items[0]]
    c_rows = live_result["rows"] if live_result is not None else []
    table = per_scenario(b_rows, c_rows)
    lines += [
        "",
        "## Per scenario: top-1, arm B against arm C live (counts; no incident is named)",
        "| Scenario | Held-out incidents | B top-1 | C top-1 (all runs) | Better | Rules predicted enough |",
        "|---|---|---|---|---|---|",
        *(
            f"| {row['scenario']} | {row['incidents']} | {row['b_top1']} | {row['c_top1']} | {row['outcome']}"
            f" | {_yes(row['rules_enough_predicted'])} |"
            for row in table
        ),
        "",
        "Scenarios where B beats or equals C: "
        + (", ".join(r["scenario"] for r in table if r["outcome"] in ("B better", "equal")) or "none")
        + ".",
        "",
        "## Not run, and why",
        f"- Arm A: {ARM_A}.",
        f"- {NOT_RUN_SPLITS}.",
        "- Citation correctness as the protocol defines it: no scorer reads the evidence-kinds list (amendment 1).",
        "- Time to diagnosis: snapshots are read offline; there is no simulated clock from alert to answer.",
    ]
    return "\n".join(lines) + "\n"


# ---------- the command ----------


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None, *, client: Any = None) -> int:
    parser = argparse.ArgumentParser(description="Milestone 9: the arms on the held-out split (synthetic data)")
    parser.add_argument("--store", type=Path, required=True, help="the private store, outside this repository")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--ready", action="store_true", help="check the store, the seal and the freeze; run nothing")
    mode.add_argument("--deterministic", action="store_true", help="arm B and arm C (mock): $0")
    mode.add_argument("--estimate", action="store_true", help="what a live batch would run and could cost")
    mode.add_argument("--live", action="store_true", help="arm C with the model: needs the owner's go-ahead")
    mode.add_argument("--publish", action="store_true", help="write the aggregate report (.md) into this repo")
    parser.add_argument("--pass", dest="passes", type=int, action="append", help="the pass(es) of this batch, 1 to 3")
    parser.add_argument("--rerun-connection-losses", action="store_true", help="with --live: amendment 10's re-runs")
    parser.add_argument(
        "--confirm", default="", help=f'for --live: the owner\'s exact words, "{live_dev.CONFIRMATION}"'
    )
    args = parser.parse_args(argv)
    try:
        source = PrivateStore(args.store)
        problems = readiness(source.folder)
    except (store.StoreError, OSError, ValueError) as error:
        print(f"refused: {type(error).__name__}: {error}", file=sys.stderr)
        return REFUSED
    for problem in problems:
        print(f"NOT READY: {problem}", file=sys.stderr)
    if args.ready:
        print("ready: checked, sealed, frozen" if not problems else f"{len(problems)} problem(s)")
        return PROBLEM if problems else 0
    if problems:
        print(
            "refused: nothing runs on held-out until the set is checked, sealed and the freeze matches", file=sys.stderr
        )
        return REFUSED
    results = source.results
    if args.deterministic:
        det = deterministic(source)
        _write_private(results, "deterministic", det)
        print(json.dumps({"arm_b": det["arm_b"]["summary"]["root_cause_top1"],
                          **{n: r["summary"]["root_cause_top1"] for n, r in det["arm_c_mock"].items()}}))  # fmt: skip
        return 0
    passes = tuple(sorted(set(args.passes or range(1, PASSES + 1))))
    if not set(passes) <= set(range(1, PASSES + 1)):
        print(f"refused: --pass must be 1 to {PASSES}", file=sys.stderr)
        return REFUSED
    label = spend.LIVE
    folder = results / "live"
    full = plan(source.incidents())
    if args.publish:
        return publish(source, folder, label, full)
    if env is None:
        from dotenv import load_dotenv

        load_dotenv(override=False)  # values stay in this process; nothing is printed
        env = os.environ
    planned, run_folder = plan(source.incidents(), passes), folder
    if args.rerun_connection_losses:
        planned = [replace(i, suffix=CONNECTION_RERUN_SUFFIX) for i in lost_to_the_connection(folder, label, full)]
        run_folder = folder / CONNECTION_RERUNS
        if not planned:
            print("NOT RUN: no held-out run was lost to connection errors", file=sys.stderr)
            return NOT_RUN
    try:
        total, per_run = live_dev.caps(env, spend.OWNER_CAP_USD)
        ledger = heldout_ledger(folder, total, label)
    except spend.LedgerProblem as untrusted:
        print(f"refused: {untrusted}", file=sys.stderr)
        return REFUSED
    left = [item for item in planned if not live_dev.run_path(run_folder, item.run_id(label)).exists()]
    if args.estimate:
        print(
            json.dumps(
                {
                    "runs_in_this_batch": len(planned),
                    "runs_stored_already": len(planned) - len(left),
                    "phase7_counted_on_dev_usd": round(spent_before(), 6),
                    "cap_usd_for_held_out": ledger.cap_usd,
                    "counted_on_held_out_so_far_usd": round(ledger.spent_usd(), 6),
                    "per_run_limit_usd": per_run,
                    "most_this_batch_could_cost_usd": round(len(left) * per_run, 2),
                    "would_start": not live_dev.start_problem(ledger, len(left), per_run),
                    "nothing_was_sent": True,
                },
                indent=2,
            )
        )
        return 0
    found = live_dev.live_problems(env, args.confirm)
    if found:
        print("NOT RUN: a live run needs the owner's go-ahead and these settings:", file=sys.stderr)
        for problem in found:
            print(f"  - {problem}", file=sys.stderr)
        return NOT_RUN
    refusal = live_dev.start_problem(ledger, len(left), per_run)
    if refusal:
        print(refusal, file=sys.stderr)
        return REFUSED
    redactor = redact.from_env(env)
    if client is None:
        client = live.anthropic_client(env["ANTHROPIC_API_KEY"])
    model = env["ANTHROPIC_MODEL"].strip()
    print(f"held-out batch: {len(left)} run(s) to do, cap ${ledger.cap_usd:.6f} for held-out, per run ${per_run:.2f}")
    outcome = execute(
        source,
        planned,
        client=client,
        model=model,
        ledger=ledger,
        folder=run_folder,
        label=label,
        per_run=per_run,
        redactor=redactor,
        sleep=live_dev.SLEEP,
    )
    scored = score_live(source, folder, label, full)
    _write_private(results, "live", scored | {"ledger": ledger.summary()})
    if outcome["stopped"]:
        print(outcome["stopped"], file=sys.stderr)
    done = [row for row in scored["rows"] if row["run"]["pass"] in passes]
    print(
        json.dumps(
            {
                "done": len(outcome["done"]),
                "not_run_in_this_batch": len(outcome["not_run"]),
                "top1_this_batch": f"{sum(r['top1'] for r in done)}/{len(done)}",
                "ledger": ledger.summary(),
            },
            indent=2,
        )
    )
    return 0 if not outcome["not_run"] else REFUSED


def publish(source: PrivateStore, folder: Path, label: str, full: list[Planned]) -> int:
    """The aggregate report, from the stored deterministic record and the stored live runs. Writes `.md` only."""
    path = source.results / "deterministic.json"
    if not path.is_file():
        print("NOT RUN: run --deterministic first", file=sys.stderr)
        return NOT_RUN
    det = json.loads(path.read_text(encoding="utf-8"))
    live_result, ledger = None, None
    if live_dev.run_path(folder, full[0].run_id(label)).parent.is_dir():
        live_result = score_live(source, folder, label, full)
        ledger = heldout_ledger(folder, spend.OWNER_CAP_USD, label).summary()
    counts = build.counts(store.incidents(source.folder))
    text = report(counts, det, live_result, ledger, thresholds())
    PUBLIC_FOLDER.mkdir(parents=True, exist_ok=True)
    (PUBLIC_FOLDER / REPORT_NAME).write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {(PUBLIC_FOLDER / REPORT_NAME).relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
