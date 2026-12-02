"""The Milestone 9 dataset, as a list of incidents. Pure code from the private salt (RFC-0002; protocol section 3).

What it holds, fixed here before any incident exists:

- **dev:** the 18 public dev incidents (run 0; S15 is pair A). Unchanged, no variant.
- **held-out** (the decision split): one incident of every scenario, S15 with both pairs, plus two more S18 and two
  more S16, so alert noise and insufficient evidence have 3 incidents each from 3 variant groups (amendment 9).
  23 incidents.
- **validation:** one incident of every scenario (S15 pair B). 18 incidents.
- **stress:** the high-rate, high-noise variants of S02, S04, S09, S14 and S18 (rates doubled, 10 background
  events). 5 incidents, reported apart.

64 incidents in all (protocol: at least 60), every scenario at least 3 times, every scenario in dev and held-out.

**A variant group is one (scenario, run):** one seed family, so one block of members, stays and event IDs. Each
private incident has its own run, so no group sits in two splits. Runs come from the private runs (2 to 10) in an
order shuffled by the salt, and held-out and validation incidents get a timing factor and 0 to 4 background events
chosen by the salt too. Nothing here reads a result.

Simulated system, synthetic data.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from typing import Any

from app.evidence import dev
from app.scenarios import catalog, composition, plans, variants
from app.scenarios.steps import Plan

DEV, VALIDATION, HELDOUT, STRESS = "dev", "validation", composition.DECISION_SPLIT, "stress"
SPLITS = (DEV, VALIDATION, HELDOUT, STRESS)
VERSION = "dataset-2026-12-02.1"
EXTRA_HELDOUT = {"S16": 2, "S18": 2}  # amendment 9: 3 of each in held-out, from 3 groups
STRESS_SCENARIOS = ("S02", "S04", "S09", "S14", "S18")
STRESS_RATE_FACTOR, STRESS_NOISE = 2.0, variants.NOISE_MOST
RATE_FACTORS = (0.8, 1.0, 1.25)
NOISE_MOST_ORDINARY = 4
MIN_INCIDENTS = 60  # benchmarks/thresholds.yaml, dataset.min_incidents; a test keeps the two equal
MIN_VARIANTS = 3  # protocol section 3


@dataclass(frozen=True)
class Incident:
    """One incident of the dataset: what it is built from. Never how any arm did on it."""

    id: str
    scenario: str
    run: int
    pair: str | None
    split: str
    variant_group: str
    rate_factor: float = 1.0
    noise_events: int = 0

    def variant(self, key: bytes) -> variants.Variant | None:
        if self.split == DEV:
            return None
        return variants.Variant(key, self.rate_factor, self.noise_events)

    def plan(self, key: bytes) -> Plan:
        return plans.plan(self.scenario, self.run, self.pair, self.variant(key))

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_json(raw: dict[str, Any]) -> Incident:
        return Incident(**raw)


def _wanted(scenario: str) -> list[tuple[str, str | None]]:
    """(split, pair) for each private incident of one scenario."""
    if scenario == "S15":
        return [(HELDOUT, "A"), (HELDOUT, "B"), (VALIDATION, "B")]
    wanted: list[tuple[str, str | None]] = [(HELDOUT, None)] * (1 + EXTRA_HELDOUT.get(scenario, 0))
    wanted.append((VALIDATION, None))
    if scenario in STRESS_SCENARIOS:
        wanted.append((STRESS, None))
    return wanted


def build(key: bytes) -> list[Incident]:
    """Every incident of the dataset, dev first, then the private ones by scenario."""
    incidents = [
        Incident(dev.name(s), s, dev.DEV_RUN, dev.DEV_PAIR.get(s), DEV, f"{s}-run{dev.DEV_RUN}")
        for s in sorted(catalog.SCENARIOS)
    ]
    for scenario in sorted(catalog.SCENARIOS):
        chooser = random.Random(variants.keyed(key, f"choices:{scenario}"))  # noqa: S311 - not for security
        runs = list(variants.PRIVATE_RUNS)
        chooser.shuffle(runs)
        for (split, pair), run in zip(_wanted(scenario), runs, strict=False):
            if split == STRESS:
                factor, noise = STRESS_RATE_FACTOR, STRESS_NOISE
            else:
                factor, noise = chooser.choice(RATE_FACTORS), chooser.randint(0, NOISE_MOST_ORDINARY)
            incidents.append(
                Incident(
                    variants.incident_id(key, scenario, run, pair),
                    scenario,
                    run,
                    pair,
                    split,
                    variants.incident_id(key, scenario, run, None),  # the group: one (scenario, run)
                    factor,
                    noise,
                )
            )
    return incidents


def problems(incidents: list[Incident]) -> list[str]:
    """Why this list is not the dataset the protocol and amendment 9 ask for, or an empty list. Composition only."""
    found: list[str] = []
    if len(incidents) < MIN_INCIDENTS:
        found.append(f"{len(incidents)} incidents; at least {MIN_INCIDENTS} are needed")
    ids = [incident.id for incident in incidents]
    if len(set(ids)) != len(ids):
        found.append("two incidents share an id")
    places = [(i.scenario, i.run) for i in incidents]  # S15's two pairs share one block per run
    if len(set(places)) != len(places):
        found.append("two incidents share a (scenario, run): they would share a block")
    groups: dict[str, set[str]] = {}
    for incident in incidents:
        groups.setdefault(incident.variant_group, set()).add(incident.split)
    found += [
        f"variant group {group} sits in {len(splits)} splits" for group, splits in groups.items() if len(splits) > 1
    ]
    for scenario in sorted(catalog.SCENARIOS):
        mine = [i for i in incidents if i.scenario == scenario]
        if len(mine) < MIN_VARIANTS:
            found.append(f"{scenario}: {len(mine)} incident(s); at least {MIN_VARIANTS} are needed")
        for split in (DEV, HELDOUT):
            if not any(i.split == split for i in mine):
                found.append(f"{scenario} has no {split} incident")
    for incident in incidents:
        if incident.split not in SPLITS:
            found.append(f"{incident.id}: unknown split {incident.split!r}")
        if incident.split != DEV and incident.run not in variants.PRIVATE_RUNS:
            found.append(f"{incident.id}: run {incident.run} has been public")
    entries = [
        composition.Entry(i.scenario, i.split, i.variant_group, catalog.ground_truth(i.scenario, i.pair)[0])
        for i in incidents
    ]
    return found + composition.problems(entries)


def counts(incidents: list[Incident]) -> dict[str, int]:
    return {split: sum(i.split == split for i in incidents) for split in SPLITS}
