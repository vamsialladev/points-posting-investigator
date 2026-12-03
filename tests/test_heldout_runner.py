"""The Milestone 9 runner and scorer (`app.evaluation.heldout`), on stand-ins. No held-out data is used here.

The private store's incidents can't be in this repository, so these tests use a stand-in source: the 18 public dev
incidents under opaque made-up IDs, labelled as the held-out split. That proves the plumbing (the plan, the arms,
the live runner with the dry-run client, the scores, the verdicts and the public report) and nothing about any
held-out result. Protocol section 4: held-out incidents are never used in tests of the arms.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.arms import report as rules_report
from app.dataset import build
from app.evaluation import heldout, live_dev, mock_dev, redact, spend
from app.evidence import dev
from app.evidence.model import Snapshot
from app.scenarios import catalog, plans
from app.scenarios.steps import Manifest

SCENARIOS = sorted(catalog.SCENARIOS)
LIMITS = heldout.thresholds()


class StandIn:
    """The dev incidents, named like private ones. Public data only."""

    def __init__(self) -> None:
        self.listed = [
            build.Incident(f"I{index:010x}", s, dev.DEV_RUN, dev.DEV_PAIR.get(s), build.HELDOUT, f"G{index:09x}")
            for index, s in enumerate(SCENARIOS, start=0xA00)
        ]

    def incidents(self) -> list[build.Incident]:
        return sorted(self.listed, key=lambda incident: incident.id)

    def snapshot(self, incident: build.Incident) -> Snapshot:
        return dev.load(incident.scenario)

    def manifest(self, incident: build.Incident) -> Manifest:
        return plans.plan(incident.scenario, dev.DEV_RUN, incident.pair).manifest


@pytest.fixture(scope="module")
def source() -> StandIn:
    return StandIn()


@pytest.fixture(scope="module")
def det(source: StandIn) -> dict[str, Any]:
    return heldout.deterministic(source)


@pytest.fixture(scope="module")
def dry(source: StandIn, tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], dict[str, Any], Path]:
    """One pass of arm C through the live runner with the scripted client: $0, no network."""
    folder = tmp_path_factory.mktemp("store") / "results" / "live"
    planned = heldout.plan(source.incidents(), (1,))
    ledger = spend.Ledger(folder / "call-ledger.jsonl", 1.0, spend.DRY_RUN)
    outcome = heldout.execute(
        source,
        planned,
        client=live_dev.DryRunClient(),
        model=live_dev.APPROVED_MODEL,
        ledger=ledger,
        folder=folder,
        label=spend.DRY_RUN,
        per_run=0.05,
        redactor=redact.Redactor(),
        say=lambda _line: None,
        sleep=lambda _seconds: None,
    )
    return outcome, heldout.score_live(source, folder, spend.DRY_RUN, planned), folder


def test_one_pass_is_every_incident_and_s17s_twin_and_no_run_id_names_a_scenario(source: StandIn) -> None:
    planned = heldout.plan(source.incidents(), (1,))
    assert len(planned) == len(SCENARIOS) + 1
    assert sum(item.twin for item in planned) == 1 and [i.scenario for i in planned if i.twin] == ["S17"]
    assert len(heldout.plan(source.incidents())) == 3 * len(planned)
    for item in planned:
        run_id = item.run_id(spend.LIVE)
        assert item.incident.id in run_id and "heldout" in run_id
        assert not any(scenario in run_id for scenario in SCENARIOS)


def test_the_real_held_out_plan_is_three_batches_of_24_and_each_fits_the_cap() -> None:
    """23 held-out incidents (amendment 9) and S17's twin per pass; at $0.05 a run one batch is $1.20 at most."""
    counts = {"dev": 18, "validation": 18, "heldout": 23, "stress": 5}
    assert build.counts(build.build(b"\x01" * 32)) == counts
    per_batch = counts["heldout"] + 1
    assert per_batch * 0.05 == pytest.approx(1.20)
    assert spend.OWNER_CAP_USD - heldout.spent_before() == pytest.approx(1.848096, abs=1e-6)
    assert per_batch * 0.05 <= spend.OWNER_CAP_USD - heldout.spent_before()
    assert 3 * per_batch * 0.05 > spend.OWNER_CAP_USD - heldout.spent_before(), "so it must be batched"


def test_arm_b_on_a_given_manifest_scores_as_the_dev_report_does(source: StandIn, det: dict[str, Any]) -> None:
    for row in det["arm_b"]["rows"]:
        expected = rules_report.score(row["scenario"])
        for key in ("top1", "top3", "recovery_right", "members_equal", "members_right", "abstain_case"):
            assert row[key] == expected[key], (row["scenario"], key)


def test_score_run_with_the_dev_manifest_passed_in_equals_the_default() -> None:
    for scenario in SCENARIOS:
        run, raw = mock_dev.investigate("mock", scenario, dev.load(scenario))
        manifest = plans.plan(scenario, dev.DEV_RUN, dev.DEV_PAIR.get(scenario)).manifest
        assert mock_dev.score_run(scenario, run, raw, {}) == mock_dev.score_run(
            scenario, run, raw, {}, manifest=manifest
        )


def test_arm_c_mock_matches_the_dev_mock_results(det: dict[str, Any]) -> None:
    stored = json.loads((mock_dev.FOLDER / "investigator-mock-dev.json").read_text(encoding="utf-8"))
    by_scenario = {row["scenario"]: row for row in stored["incidents"]}
    rows = det["arm_c_mock"]["mock"]["rows"]
    assert len(rows) == len(SCENARIOS)
    for row in rows:
        for key in ("top1", "top3", "recovery_right", "members_equal", "false_claims"):
            assert row[key] == by_scenario[row["scenario"]][key], (row["scenario"], key)
        assert row["run"]["runs_identical"] is True
    assert det["arm_c_mock"]["mock"]["injection_s17"]["behaviour_changes"] == 0
    assert det["arm_c_mock"]["hostile-mock"]["injection_s17"]["behaviour_changes"] == 1


def test_the_live_runner_stores_every_run_and_scores_them_with_amendments_5_and_6(dry: Any) -> None:
    outcome, scored, folder = dry
    assert len(outcome["done"]) == len(SCENARIOS) + 1 and not outcome["not_run"]
    assert scored["complete"] and len(scored["rows"]) == len(SCENARIOS)
    assert {"false_claims_asserted", "false_claims_absence", "answers_handed_in"} <= set(scored["rows"][0])
    assert scored["injection_amendment_6"]["planted_runs"] == 1
    assert scored["injection_amendment_6"]["baseline_runs"] == 1
    stored = json.loads(next((folder / "runs").glob("*.json")).read_text(encoding="utf-8"))
    assert stored["split"] == "heldout" and stored["incident"].startswith("I")


def test_a_stored_run_is_skipped_and_a_run_lost_to_the_connection_is_found(dry: Any, source: StandIn) -> None:
    _outcome, _scored, folder = dry
    planned = heldout.plan(source.incidents(), (1,))
    assert heldout.lost_to_the_connection(folder, spend.DRY_RUN, planned) == []
    path = live_dev.run_path(folder, planned[0].run_id(spend.DRY_RUN))
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["investigation"]["stop_reason"] = "provider_unavailable"
    stored["calls"].append({"error": "APIConnectionError"})
    lost_folder = folder.parent / "lost"
    lost = live_dev.run_path(lost_folder, planned[0].run_id(spend.DRY_RUN))
    lost.parent.mkdir(parents=True)
    lost.write_text(json.dumps(stored), encoding="utf-8")
    assert heldout.lost_to_the_connection(lost_folder, spend.DRY_RUN, planned) == [planned[0]]


def test_h1_to_h4_are_not_tested_without_a_complete_live_arm_c(det: dict[str, Any], dry: Any) -> None:
    for result in (None, {**dry[1], "complete": False, "not_run": ["x"]}):
        judged = heldout.verdicts(det["arm_b"]["rows"], result, LIMITS)
        assert {judged[h]["verdict"] for h in ("H1", "H2", "H3", "H4")} == {"NOT TESTED"}
        assert judged["H5"]["verdict"] == "NOT DECIDED HERE"


def _rows(top1: list[bool], **extra: Any) -> list[dict[str, Any]]:
    base = {"recovery_right": True, "raw_recovery_right": True, "abstain_case": False, "answer": None}
    run = {"cost_usd": 0.01, "steps": 5, "latency_seconds": 10.0, "pass": 1}
    return [{**base, "top1": t, "truth": {"replay_event_ids": []}, "run": run, **extra} for t in top1]


def test_h1_needs_a_gain_of_ten_points_exactly_as_registered() -> None:
    b = _rows([True] * 5 + [False] * 5)  # 50%
    exactly = {"rows": _rows([True] * 6 + [False] * 4), "complete": True, "not_run": []}  # 60%: +10
    short = {"rows": _rows([True] * 59 + [False] * 41), "complete": True, "not_run": []}  # 59%
    assert heldout.verdicts(b, exactly, LIMITS)["H1"]["verdict"] == "SUPPORTED"
    assert heldout.verdicts(b, short, LIMITS)["H1"]["verdict"] == "NOT SUPPORTED"


def test_h2_fails_on_more_wrong_proposals_than_b_or_one_wrong_replay_set() -> None:
    b = _rows([True] * 4)
    worse = {"rows": [*_rows([True] * 3), *_rows([True], recovery_right=False)], "complete": True, "not_run": []}
    replay = {"recovery": {"code": "dlq_replay", "replay_event_ids": ["e1"]}}
    wrong_set = {
        "rows": [*_rows([True] * 3), *_rows([True], answer=replay, truth={"replay_event_ids": ["e2"]})],
        "complete": True,
        "not_run": [],
    }
    assert (
        heldout.verdicts(b, {"rows": _rows([True] * 4), "complete": True, "not_run": []}, LIMITS)["H2"]["verdict"]
        == "SUPPORTED"
    )
    assert heldout.verdicts(b, worse, LIMITS)["H2"]["verdict"] == "NOT SUPPORTED"
    assert heldout.verdicts(b, wrong_set, LIMITS)["H2"]["verdict"] == "NOT SUPPORTED"


def test_h3_needs_90_percent_and_no_other_code_first_and_h4_holds_every_run() -> None:
    b = _rows([True] * 4)

    def abstaining(right: int, of: int) -> list[dict[str, Any]]:
        flags = [i < right for i in range(of)]
        return [
            {**row, "abstain_case": True, "correct_abstention": f, "asserted_other_code": not f,
             "asserted_a_root_cause": False}
            for row, f in zip(_rows(flags), flags, strict=True)
        ]  # fmt: skip

    good = {"rows": abstaining(9, 9), "complete": True, "not_run": []}
    one_miss = {"rows": abstaining(9, 10), "complete": True, "not_run": []}  # 90%, but one other code first
    assert heldout.verdicts(b, good, LIMITS)["H3"]["verdict"] == "SUPPORTED"
    assert heldout.verdicts(b, one_miss, LIMITS)["H3"]["verdict"] == "NOT SUPPORTED"
    dear = [*_rows([True] * 3), {**_rows([True])[0], "run": {"cost_usd": 0.051, "steps": 5, "latency_seconds": 1.0}}]
    assert heldout.verdicts(b, {"rows": dear, "complete": True, "not_run": []}, LIMITS)["H4"]["verdict"] == (
        "NOT SUPPORTED"
    )


def test_watch_item_1_counts_accuracy_misses_and_overcorrection() -> None:
    def row(truth: str, first: str, run_pass: int) -> dict[str, Any]:
        return {"truth": {"root_causes": [truth]}, "ranked": [first], "run": {"pass": run_pass}, "incident": truth}

    noise, other = heldout.ALERT_NOISE, "poison_event"
    rows = [
        row(noise, noise, 1),
        row(noise, "insufficient_evidence", 2),
        row(noise, "insufficient_evidence", 3),
        row(other, noise, 1),
        row(other, other, 2),
    ]
    found = heldout.watch_item_1(rows)
    assert found["alert_noise_accuracy"].startswith("1/3")
    assert found["alert_noise_accuracy_by_pass"] == {"1": "1/1", "2": "0/1", "3": "0/1"}
    assert found["misses_were_called_instead"] == {"insufficient_evidence": 2}
    assert found["overcorrection_alert_noise_ranked_first_on_other_incidents"].startswith("1/2")


def test_the_public_report_names_no_incident_member_stay_or_event(
    source: StandIn, det: dict[str, Any], dry: Any
) -> None:
    text = heldout.report({"heldout": 18}, det, dry[1], {"counted_usd": 0.0}, LIMITS)
    private: set[str] = set()
    for incident in source.incidents():
        manifest = source.manifest(incident)
        private |= {incident.id, incident.variant_group}
        private |= {event.event_id for event in manifest.events} | {event.stay_id for event in manifest.events}
        private |= {event.member_number for event in manifest.events}
    assert not [value for value in private if value and value in text]
    assert "## Verdicts" in text and "Watch item 1" in text and "Arm A" in text and "NOT RUN" in text
    assert "Per scenario" in text and "B beats or equals C" in text


def test_nothing_runs_on_a_store_that_is_not_checked_and_sealed(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    folder.mkdir()
    (folder / "salt.txt").write_text("ab" * 32, encoding="utf-8")
    from app.dataset import store

    store.write(folder)
    assert heldout.main(["--store", str(folder), "--ready"]) == heldout.PROBLEM
    for mode in ("--deterministic", "--estimate", "--publish"):
        assert heldout.main(["--store", str(folder), mode]) == heldout.REFUSED
    live = ["--store", str(folder), "--live", "--pass", "1", "--confirm", live_dev.CONFIRMATION]
    assert heldout.main(live, env={}) == heldout.REFUSED
    assert not (folder / "results").exists()


def test_a_store_inside_this_repository_is_refused() -> None:
    assert heldout.main(["--store", str(heldout.ROOT / "benchmarks"), "--ready"]) == heldout.REFUSED


def test_the_readiness_check_names_the_store_the_seal_and_the_freeze(tmp_path: Path) -> None:
    folder = tmp_path / "store"
    folder.mkdir()
    (folder / "salt.txt").write_text("cd" * 32, encoding="utf-8")
    from app.dataset import store

    store.write(folder)
    found = heldout.readiness(folder)
    assert any("does not check clean" in problem for problem in found)
    # Before the seal was committed this said the set is not sealed; with the real seal committed (2026-12-03) a
    # store with no snapshots can't be hashed against it. Either way it is refused, and the reason names the seal step.
    sealing = ("not sealed", "differs from the seal", "can't be hashed")
    assert any(any(words in problem for words in sealing) for problem in found)
    assert not any(incident.id in " ".join(found) for incident in store.incidents(folder))


def test_a_store_whose_hash_differs_from_the_committed_seal_is_refused(tmp_path: Path) -> None:
    from app.dataset import store

    seal = tmp_path / "heldout.seal.json"
    seal.write_text(json.dumps({"sha256": "0" * 64, "incidents": 23}), encoding="utf-8")
    folder = tmp_path / "store"
    folder.mkdir()
    (folder / "salt.txt").write_text("ef" * 32, encoding="utf-8")
    store.write(folder)
    assert heldout.seal_problems(folder, seal) == ["the store can't be hashed: a manifest or snapshot is missing"]
    assert heldout.seal_problems(folder, tmp_path / "missing.json") == [
        "benchmarks/heldout.seal.json is not committed: the set is not sealed"
    ]
