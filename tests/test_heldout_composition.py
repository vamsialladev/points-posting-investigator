"""Amendment 9: the held-out split must hold enough alert-noise and insufficient-evidence incidents. Offline.

The held-out split does not exist yet (Milestone 9 builds it). These tests prove the rule on made-up composition
lists and on the 18 dev manifests. They read composition only: no result, answer or score.
"""

from __future__ import annotations

import dataclasses

from app.evidence import dev
from app.scenarios import catalog, composition, plans

NOISE, ABSTAIN = "no_incident_alert_noise", "insufficient_evidence"


def entry(scenario: str, split: str, group: str) -> composition.Entry:
    causes, _ = catalog.ground_truth(scenario)
    return composition.Entry(scenario, split, group, causes)


def enough() -> list[composition.Entry]:
    return [
        *(entry("S18", "heldout", f"S18-g{n}") for n in range(3)),
        *(entry("S16", "heldout", f"S16-g{n}") for n in range(3)),
        entry("S05", "heldout", "S05-g0"),
        entry("S18", "dev", "S18-g9"),
    ]


def test_the_entry_has_no_field_for_an_outcome():
    assert [field.name for field in dataclasses.fields(composition.Entry)] == [
        "scenario",
        "split",
        "variant_group",
        "root_causes",
    ]


def test_only_s18_and_s16_carry_the_two_codes_in_the_catalog():
    carrying = {s: catalog.ground_truth(s)[0] for s in catalog.SCENARIOS if s != "S15"}
    assert [s for s, causes in carrying.items() if NOISE in causes] == ["S18"]
    assert [s for s, causes in carrying.items() if ABSTAIN in causes] == ["S16"]
    for pair in catalog.S15_PAIRS:
        assert not {NOISE, ABSTAIN} & set(catalog.ground_truth("S15", pair)[0])


def test_the_dev_manifests_hold_one_of_each_which_is_why_dev_cannot_measure_overcorrection():
    entries = [
        composition.Entry(s, "dev", f"{s}-dev", plans.plan(s, dev.DEV_RUN, dev.DEV_PAIR.get(s)).manifest.root_causes)
        for s in sorted(catalog.SCENARIOS)
    ]
    assert composition.counts(entries, "dev") == {NOISE: (1, 1), ABSTAIN: (1, 1)}
    assert composition.problems(entries) == ["no held-out incident was given: nothing was checked"]


def test_three_of_each_from_three_groups_pass():
    assert composition.problems(enough()) == []
    assert composition.counts(enough()) == {NOISE: (3, 3), ABSTAIN: (3, 3)}


def test_too_few_incidents_fail():
    short = [e for e in enough() if e.variant_group != "S18-g2"]
    assert composition.problems(short) == [
        f"{NOISE}: 2 incident(s) from 2 variant group(s) in held-out; at least 3 from 3 different groups are needed"
    ]


def test_three_variants_of_one_seed_family_are_not_three_cases():
    one_family = [dataclasses.replace(e, variant_group="S16-g0") if e.scenario == "S16" else e for e in enough()]
    assert composition.problems(one_family) == [
        f"{ABSTAIN}: 3 incident(s) from 1 variant group(s) in held-out; at least 3 from 3 different groups are needed"
    ]


def test_stress_and_validation_incidents_do_not_count():
    moved = [dataclasses.replace(e, split="stress") if e.variant_group == "S18-g0" else e for e in enough()]
    moved += [entry("S18", "validation", "S18-g7"), entry("S18", "stress", "S18-g8")]
    assert composition.counts(moved)[NOISE] == (2, 2)
    assert composition.problems(moved)
