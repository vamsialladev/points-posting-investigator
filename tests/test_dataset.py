"""The Milestone 9 dataset: private variants, the incident list and the private store. Offline, with a made-up salt.

No real salt, store, snapshot or result is read here: the store tests build a store in a temporary folder.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import replace

import pytest

from app.dataset import build, generate, store
from app.dataset.__main__ import main
from app.scenarios import catalog, composition, plans, variants
from app.scenarios.steps import SendEvents, WaitFor
from tests.test_heldout_guard import seal_problems

SALT = "ab" * 32
OTHER_SALT = "cd" * 32
KEY = variants.key_from_salt(SALT)


def every_public_plan():
    for scenario in sorted(catalog.SCENARIOS):
        for pair in catalog.PAIRS if scenario == "S15" else (None,):
            yield plans.plan(scenario, 0, pair)


# ---------- variants ----------


def test_the_private_runs_are_the_ones_never_made_public():
    assert tuple(range(2, 11)) == variants.PRIVATE_RUNS
    assert max(variants.PUBLIC_RUNS) == plans.MAX_RUN


def test_the_block_move_is_a_bijection_on_the_private_slots_only():
    private = [run * 18 + i for run in variants.PRIVATE_RUNS for i in range(18)]
    moved = [variants.moved_slot(KEY, slot, 18) for slot in private]
    assert sorted(moved) == private and moved != private
    for public in (0, 17, 18, 11 * 18, 12 * 18 + 17):
        with pytest.raises(ValueError, match="public run"):
            variants.moved_slot(KEY, public, 18)


def test_a_variant_needs_a_long_salt_and_keeps_its_key_out_of_its_repr():
    with pytest.raises(ValueError):
        variants.key_from_salt("ab" * 8)
    shown = repr(variants.Variant(KEY, 1.25, 3))
    assert KEY.hex() not in shown and "key" not in shown
    with pytest.raises(ValueError):
        variants.Variant(KEY, 9.0)
    with pytest.raises(ValueError):
        variants.Variant(KEY, 1.0, variants.NOISE_MOST + 1)


def test_no_scenario_uses_the_stays_and_members_kept_for_background_noise():
    for built in every_public_plan():
        block = plans.Block(built.manifest.scenario, 0)
        spare_stays = {block.stay(i) for i in range(variants.NOISE_FIRST_STAY, plans.STAYS_PER_RUN)}
        spare_members = {block.member(j) for j in range(variants.NOISE_FIRST_MEMBER, plans.MEMBERS_PER_RUN)}
        used = built.manifest.events
        assert not {event.stay_id for event in used} & spare_stays
        assert not {event.member_number for event in used} & spare_members
        assert not {a.member_number for a in built.manifest.affected} & spare_members


def test_a_public_run_refuses_a_variant_and_no_variant_leaves_the_plan_as_it_was():
    with pytest.raises(ValueError, match="public"):
        plans.plan("S05", 0, None, variants.Variant(KEY))
    assert plans.plan("S05", 3) == plans.plan("S05", 3, None, None)


@pytest.mark.parametrize("scenario,pair", [(s, "B" if s == "S15" else None) for s in sorted(catalog.SCENARIOS)])
def test_a_variant_keeps_the_ground_truth_and_moves_and_keys_everything_else(scenario, pair):
    public = plans.plan(scenario, 4, pair).manifest
    variant = variants.Variant(KEY, 1.25, 3)
    private = plans.plan(scenario, 4, pair, variant)
    manifest = private.manifest
    assert (manifest.root_causes, manifest.recovery) == (public.root_causes, public.recovery)
    assert [a.effect for a in manifest.affected] == [a.effect for a in public.affected]
    assert len(manifest.replay_event_ids) == len(public.replay_event_ids)
    noise, rest = manifest.events[:3], manifest.events[3:]
    assert len(rest) == len(public.events)
    assert not {e.event_id for e in manifest.events} & {e.event_id for e in public.events}
    assert not {e.member_number for e in manifest.events} & {e.member_number for e in public.events}
    assert {e.event_id for e in noise}.isdisjoint(set(manifest.replay_event_ids))
    assert not {e.member_number for e in noise} & {a.member_number for a in manifest.affected}
    # The prelude posts the noise before the fault; every other send keeps its order at 1.25 times the rate.
    assert private.trigger[0] == SendEvents(noise, rate=variants.NOISE_RATE)
    assert isinstance(private.trigger[1], WaitFor) and private.trigger[1].condition == "posted"
    old_rates = [step.rate for step in plans.plan(scenario, 4, pair).trigger if isinstance(step, SendEvents)]
    new_rates = [step.rate for step in private.trigger[2:] if isinstance(step, SendEvents)]
    assert new_rates == [round(rate * 1.25, 3) for rate in old_rates]
    public_reset = plans.plan(scenario, 4, pair).reset
    assert [type(step) for step in private.reset] == [type(step) for step in public_reset]  # same steps, keyed IDs


def test_the_event_ids_depend_on_the_salt():
    one = plans.plan("S11", 5, None, variants.Variant(KEY)).manifest
    two = plans.plan("S11", 5, None, variants.Variant(variants.key_from_salt(OTHER_SALT))).manifest
    assert one.replay_event_ids != two.replay_event_ids


# ---------- the incident list ----------


def test_the_dataset_is_what_the_protocol_and_amendment_9_ask_for():
    incidents = build.build(KEY)
    assert build.problems(incidents) == []
    assert build.counts(incidents) == {"dev": 18, "validation": 18, "heldout": 23, "stress": 5}
    assert len(incidents) == 64 >= build.MIN_INCIDENTS
    entries = [composition.Entry(i.scenario, i.split, i.variant_group, catalog.ground_truth(i.scenario, i.pair)[0])
               for i in incidents]  # fmt: skip
    assert composition.counts(entries) == {"no_incident_alert_noise": (3, 3), "insufficient_evidence": (3, 3)}


def test_the_minimum_matches_the_registered_threshold():
    import yaml

    thresholds = yaml.safe_load((store.ROOT / "benchmarks" / "thresholds.yaml").read_text(encoding="utf-8"))
    assert thresholds["dataset"]["min_incidents"] == build.MIN_INCIDENTS


def test_the_dataset_is_fixed_by_the_salt_and_changes_with_it():
    assert build.build(KEY) == build.build(KEY)
    other = build.build(variants.key_from_salt(OTHER_SALT))
    assert [i.id for i in other][18:] != [i.id for i in build.build(KEY)][18:]


def test_private_incident_ids_say_nothing_and_their_blocks_never_overlap():
    private = store.private(build.build(KEY))
    assert all(re.fullmatch(r"I[0-9a-f]{10}", i.id) for i in private)
    members: set[str] = set()
    event_ids: set[str] = set()
    for incident in private:
        mine = store.block_members(incident, KEY)
        assert not mine & members
        members |= mine
        events = {e.event_id for e in incident.plan(KEY).manifest.events}
        assert not events & event_ids
        event_ids |= events
    public = {
        plans.Block(scenario, run).member(j)
        for scenario in catalog.SCENARIOS
        for run in variants.PUBLIC_RUNS
        for j in range(plans.MEMBERS_PER_RUN)
    }
    assert not public & members


def test_the_stress_split_is_the_high_rate_and_high_noise_variants():
    stress = [i for i in build.build(KEY) if i.split == build.STRESS]
    assert sorted(i.scenario for i in stress) == sorted(build.STRESS_SCENARIOS)
    assert {(i.rate_factor, i.noise_events) for i in stress} == {(2.0, variants.NOISE_MOST)}
    ordinary = [i for i in store.private(build.build(KEY)) if i.split != build.STRESS]
    assert all(i.rate_factor in build.RATE_FACTORS and i.noise_events <= 4 for i in ordinary)


@pytest.mark.parametrize(
    "change,expected",
    [
        (lambda xs: xs[:-30], "incidents; at least 60"),
        (lambda xs: [replace(x, run=1) if x.split == "heldout" and x.scenario == "S05" else x for x in xs], "public"),
        (lambda xs: [x for x in xs if not (x.scenario == "S07" and x.split == "heldout")], "S07 has no heldout"),
        (lambda xs: [replace(x, variant_group="g") if x.scenario == "S18" else x for x in xs], "variant group g"),
    ],
)
def test_the_dataset_check_catches_a_short_or_mixed_list(change, expected):
    assert any(expected in problem for problem in build.problems(change(build.build(KEY))))


# ---------- the store ----------


@pytest.fixture
def private_store(tmp_path):
    folder = tmp_path / "points-posting-heldout"
    folder.mkdir()
    (folder / "salt.txt").write_text(SALT + "\n", encoding="utf-8")
    store.write(folder)
    return folder


def test_the_store_must_be_outside_this_repository(tmp_path):
    with pytest.raises(store.StoreError):
        store.outside_this_repo(store.ROOT / "heldout")
    assert store.outside_this_repo(tmp_path) == tmp_path.resolve()


def test_write_lists_every_incident_and_one_manifest_per_private_incident(private_store):
    listed = store.incidents(private_store)
    assert listed == build.build(KEY)
    assert len(list((private_store / "manifests").glob("*.json"))) == 46
    store.write(private_store)  # the same list again is fine
    (private_store / "salt.txt").write_text(OTHER_SALT, encoding="utf-8")
    with pytest.raises(store.StoreError, match="differs"):
        store.write(private_store)


def test_check_finds_every_missing_snapshot_and_a_changed_manifest(private_store):
    checked, problems = store.check(private_store)
    assert checked == 0 and len(problems) == 46
    assert all(found == ["no snapshot"] for found in problems.values())
    first = sorted((private_store / "manifests").glob("*.json"))[0]
    document = json.loads(first.read_text("utf-8"))
    document["manifest"]["root_causes"] = ["changed by hand"]
    first.write_text(json.dumps(document), encoding="utf-8")
    assert "the stored manifest is missing or differs from the plan" in store.check(private_store)[1][first.stem]


def test_a_snapshot_with_a_stranger_or_a_wrong_name_is_a_problem(private_store):
    incident = next(i for i in store.private(store.incidents(private_store)) if i.scenario == "S02")
    (private_store / "snapshots").mkdir()
    snapshot = {"scenario_run": "S02-run0", "taken_at": "2026-12-02T00:00:00+00:00",
                "since": "2026-12-02T00:00:00+00:00", "items": [], "truncated": []}  # fmt: skip
    (private_store / "snapshots" / f"{incident.id}.json").write_text(json.dumps(snapshot), encoding="utf-8")
    found = store.check(private_store)[1][incident.id]
    assert any("says it is" in problem for problem in found)
    assert any("on no topic" in problem for problem in found)


def test_no_seal_unless_the_store_checks_clean(private_store, monkeypatch):
    with pytest.raises(store.StoreError, match="does not check clean"):
        store.seal(private_store)
    (private_store / "snapshots").mkdir()
    for incident in store.private(store.incidents(private_store)):
        (private_store / "snapshots" / f"{incident.id}.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(store, "check", lambda folder: (46, {}))
    sealed = store.seal(private_store, today="2026-12-02")
    assert seal_problems(sealed) == [] and sealed["incidents"] == 23
    assert "S0" not in sealed["note"] and "held" not in sealed["note"].lower()
    again = store.seal(private_store, today="2026-12-02")
    assert again == sealed
    (private_store / "snapshots" / f"{incident.id}.json").write_text("{ }", encoding="utf-8")
    assert store.seal(private_store, today="2026-12-02")["sha256"] != sealed["sha256"]


def test_leakscan_finds_a_private_member_in_a_tracked_file_and_says_only_the_kind(private_store, tmp_path):
    tree = tmp_path / "tree"
    tree.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=tree, check=True)
    (tree / "clean.md").write_text("GR-30001 is a dev member\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tree, check=True)
    scanned, found = store.leakscan(private_store, tree)
    assert scanned == 1 and found == {}
    member = sorted(store.secrets_of(private_store)["members"])[0]
    (tree / "leak.txt").write_text(f"note: {member}\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tree, check=True)
    scanned, found = store.leakscan(private_store, tree)
    assert scanned == 2 and found == {"leak.txt": ["members: 1"]}
    assert member not in json.dumps(found)


def test_the_cli_refuses_a_store_inside_the_repo_and_checks_nothing_as_not_run(capsys, tmp_path):
    assert main(["check", "--store", str(store.ROOT / "benchmarks")]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "salt.txt").write_text(SALT, encoding="utf-8")
    assert main(["check", "--store", str(empty)]) == 2  # no incidents.json: refused, never a pass


# ---------- generation ----------


def test_the_shards_cover_every_private_incident_once():
    listed = build.build(KEY)
    shards = [generate.shard(listed, n, 3) for n in (1, 2, 3)]
    ids = [i.id for each in shards for i in each]
    assert sorted(ids) == sorted(i.id for i in store.private(listed))
    with pytest.raises(ValueError):
        generate.shard(listed, 4, 3)
