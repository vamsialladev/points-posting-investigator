"""Every incident's manifest is compared with its own snapshot before it enters a dataset. Offline.

The check exists because two dev manifests once listed the wrong affected members and nothing noticed
(docs/preregistration-amendments.md, amendment 2). These tests plant each kind of disagreement in a copy of a
real dev snapshot and prove the check sees it, and that a check which checked nothing does not pass.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from app.evidence import dev
from app.evidence.model import Evidence, Snapshot
from app.scenarios import catalog, manifest_check, plans, steps

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = sorted(catalog.SCENARIOS)


def manifest(scenario: str) -> steps.Manifest:
    return plans.plan(scenario, dev.DEV_RUN, dev.DEV_PAIR.get(scenario)).manifest


def without(snapshot: Snapshot, drop) -> Snapshot:
    return replace(snapshot, items=tuple(item for item in snapshot.items if not drop(item)))


# ---------- the committed dev snapshots ----------


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_a_dev_manifest_agrees_with_its_snapshot(scenario):
    assert manifest_check.compare(manifest(scenario), dev.load(scenario)) == []


def test_all_18_dev_incidents_agree_and_nothing_can_be_let_through(capsys):
    """Amendment 4. S03 and S12 disagreed (4 and 8 delayed members listed, 1 parked event in each snapshot) and
    were let through by name for a day. Their triggers now wait for every event and both snapshots were captured
    again. The exception list and its flag are gone: this test fails if either comes back."""
    assert len(SCENARIOS) == 18
    assert manifest_check.main([str(dev.FOLDER)]) == 0
    said = capsys.readouterr().out
    assert "18 snapshot(s) checked against their manifests; 0 disagree" in said and "MISMATCH" not in said
    assert not hasattr(manifest_check, "RECORDED") and not hasattr(manifest_check, "split_recorded")
    assert manifest_check.main(["--allow-recorded", str(dev.FOLDER)]) == manifest_check.NOT_RUN, "no such flag"
    for scenario, members in (("S03", 4), ("S12", 8)):
        seen = manifest_check.observed(dev.load(scenario))[steps.DELAYED]
        assert len(seen) == members == len(manifest(scenario).affected)


# ---------- planted disagreements ----------


def test_a_delayed_member_missing_from_the_snapshot_is_a_mismatch():
    """The S04 bug's shape: the manifest lists a member whose event was never parked."""
    snapshot = dev.load("S04")
    parked = snapshot.of("parked")[0]
    problems = manifest_check.compare(manifest("S04"), without(snapshot, lambda item: item.id == parked.id))
    assert (
        len(problems) == 1 and "affected members (delayed): the manifest lists 11, the snapshot shows 10" in problems[0]
    )
    assert parked.data["member_number"] in problems[0]


def test_a_delayed_member_missing_from_the_manifest_is_a_mismatch():
    """The S15 pair A bug's shape: parked events whose members the manifest left out."""
    truth = manifest("S15")
    kept = tuple(item for item in truth.affected)[:-3]
    problems = manifest_check.compare(replace(truth, affected=kept), dev.load("S15"))
    assert len(problems) == 1 and "the manifest lists 18, the snapshot shows 21; only in the snapshot" in problems[0]


def test_a_wrong_replay_set_and_a_wrong_correction_member_are_mismatches():
    truth = manifest("S11")
    assert manifest_check.compare(replace(truth, replay_event_ids=()), dev.load("S11")) == [
        "replay message set: the manifest names 0, the snapshot's dead-lettered corrections"
        " with a missing original are 1"
    ]
    problems = manifest_check.compare(truth, without(dev.load("S11"), lambda item: item.kind == "dead_letter"))
    assert any("correction_missing" in p for p in problems) and any("replay message set" in p for p in problems)


def test_not_posted_wrong_dates_and_undecidable_are_each_checked():
    poison = manifest("S05")
    assert any("not_posted" in p for p in manifest_check.compare(replace(poison, affected=()), dev.load("S05"))), (
        "a dead letter's member that the manifest doesn't list"
    )
    skew = manifest("S13")
    assert any(
        "wrong_dates" in p for p in manifest_check.compare(replace(skew, affected=skew.affected[1:]), dev.load("S13"))
    )
    asked = manifest("S16")
    assert any("undecidable" in p for p in manifest_check.compare(replace(asked, affected=()), dev.load("S16")))


def test_a_parked_event_with_no_error_class_is_not_a_delay_and_a_dead_one_is_not_either():
    """S05's second event for the poison stay's member waits only to keep the member's order."""
    seen = manifest_check.observed(dev.load("S05"))
    assert seen[steps.DELAYED] == set() and len(seen[steps.NOT_POSTED]) == 1


def test_an_event_that_never_reached_a_topic_a_stranger_and_a_cut_read_are_mismatches():
    snapshot = dev.load("S02")
    truth = manifest("S02")
    sent = truth.events[0].event_id
    gone = without(snapshot, lambda item: item.data.get("event_id") == sent and item.kind in ("event", "dead_letter"))
    assert any("on no topic in the window" in p for p in manifest_check.compare(truth, gone))

    stranger = Evidence("posting:stranger", "posting", snapshot.taken_at, {"member_number": "GR-99999", "stay_id": "X"})
    crowded = replace(snapshot, items=(*snapshot.items, stranger))
    assert any("outside this incident's block" in p and "GR-99999" in p for p in manifest_check.compare(truth, crowded))

    cut = replace(snapshot, truncated=("log",))
    assert any("a read was cut short (log)" in p for p in manifest_check.compare(truth, cut))


# ---------- files and the command ----------


def copy_of(scenario: str, folder: Path, name: str | None = None, change=None) -> Path:
    raw = json.loads(dev.path(scenario).read_text(encoding="utf-8"))
    if change:
        change(raw)
    path = folder / f"{name or dev.name(scenario)}.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


def test_a_folder_of_agreeing_snapshots_passes_and_one_planted_mismatch_fails_the_build(tmp_path, capsys):
    for scenario in ("S01", "S05", "S11"):
        copy_of(scenario, tmp_path)
    assert manifest_check.main([str(tmp_path)]) == 0
    assert "3 snapshot(s) checked against their manifests; 0 disagree" in capsys.readouterr().out

    def drop_a_parked_event(raw):
        victim = next(item for item in raw["items"] if item["kind"] == "parked")
        raw["items"].remove(victim)

    copy_of("S04", tmp_path, change=drop_a_parked_event)
    assert manifest_check.main([str(tmp_path)]) == manifest_check.MISMATCH
    assert "MISMATCH" in capsys.readouterr().out


def test_the_two_incidents_that_once_had_an_exception_fail_like_any_other(tmp_path, capsys):
    def keep_one_parked_event(raw):
        parked = [item for item in raw["items"] if item["kind"] == "parked"]
        raw["items"] = [item for item in raw["items"] if item not in parked[1:]]

    copy_of("S03", tmp_path, change=keep_one_parked_event)  # the shape of the old S03 snapshot
    assert manifest_check.main([str(tmp_path)]) == manifest_check.MISMATCH
    assert "the manifest lists 4, the snapshot shows 1" in capsys.readouterr().out


def test_a_check_that_checked_nothing_is_not_run_never_a_pass(tmp_path, capsys):
    assert manifest_check.main([str(tmp_path)]) == manifest_check.NOT_RUN
    assert manifest_check.main([str(tmp_path / "missing")]) == manifest_check.NOT_RUN
    assert manifest_check.main([]) == manifest_check.NOT_RUN
    assert manifest_check.main(["--unknown-flag", str(dev.FOLDER)]) == manifest_check.NOT_RUN
    assert "NOT RUN" in capsys.readouterr().err


def test_a_file_that_cannot_be_checked_is_a_problem(tmp_path):
    renamed = copy_of("S05", tmp_path, name="S06-run0")
    assert manifest_check.check_file(renamed) == ["the file is named 'S06-run0' and says it is 'S05-run0'"]
    broken = tmp_path / "S01-run0.json"
    broken.write_text("{not json", encoding="utf-8")
    assert manifest_check.check_file(broken)[0].startswith("can't be checked")
    odd = tmp_path / "notes.json"
    odd.write_text(json.dumps({"scenario_run": "notes", "items": []}), encoding="utf-8")
    assert "not an incident name" in manifest_check.check_file(odd)[0]


def test_incident_names_parse_for_every_run_and_pair():
    assert manifest_check.parse_name("S05-run0") == ("S05", 0, None)
    assert manifest_check.parse_name("S15-B-run7") == ("S15", 7, "B")
    for bad in ("S99-run0", "S05", "S05-run", "s05-run0", "S05-run0.json"):
        with pytest.raises(ValueError):
            manifest_check.parse_name(bad)


def test_a_later_run_of_a_scenario_is_checked_against_its_own_manifest(tmp_path):
    """Milestone 9 generates other runs. A run-0 snapshot renamed to run 1 must not pass as run 1: its members
    are from another block."""

    def rename(raw):
        raw["scenario_run"] = "S05-run1"

    path = copy_of("S05", tmp_path, name="S05-run1", change=rename)
    problems = manifest_check.check_file(path)
    assert any("outside this incident's block" in p for p in problems)
    assert any("on no topic in the window" in p for p in problems)


# ---------- the build ----------


def test_ci_runs_the_check_on_the_committed_snapshots_and_on_the_ones_a_real_stack_just_made():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    commands = [step.get("run", "") for job in workflow["jobs"].values() for step in job["steps"]]
    committed = [c for c in commands if "app.scenarios.manifest_check" in c and "benchmarks/snapshots/dev" in c]
    generated = [c for c in commands if "app.scenarios.manifest_check" in c and ".scenario-runs/evidence" in c]
    assert len(committed) == 1 and len(generated) == 1
    batch = yaml.safe_load((ROOT / ".github" / "workflows" / "scenario-batch.yml").read_text(encoding="utf-8"))
    in_batch = [
        step
        for job in batch["jobs"].values()
        for step in job["steps"]
        if "app.scenarios.manifest_check" in step.get("run", "")
    ]
    assert len(in_batch) == 1 and not in_batch[0].get("continue-on-error"), "the batch fails on a mismatch too"
    for command in (*committed, *generated, in_batch[0]["run"]):
        assert "--" not in command.split("manifest_check", 1)[1], "no flag, so no exception"
