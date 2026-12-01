"""Amendment 9 (2026-12-01, before M9): the least the held-out split must hold to measure overcorrection.

Amendment 7 tells the investigator to avoid `no_incident_alert_noise` unless the evidence shows nothing went wrong.
That can overcorrect: the model may stop calling real alert noise noise, or stop saying "not enough evidence".
Among the 18 dev incidents only S18 is real alert noise and only S16 is `insufficient_evidence`, so dev can't
measure it. The protocol (docs/benchmark-protocol.md, section 3) asks for "at least 3 variants" of every scenario
and puts "every scenario in dev and in held-out", but fixes no count per split: a held-out split with one alert-noise
incident would meet it.

The rule, fixed before M9 builds the dataset and before the freeze:

- The held-out split holds at least **3 incidents whose ground truth is `no_incident_alert_noise`** and at least
  **3 whose ground truth is `insufficient_evidence`**.
- Those 3 come from **3 different variant groups** (seed families). Three variants of one seed family are not three
  independent cases.
- Only the held-out split counts. Stress incidents are reported apart and do not count toward it.

**Composition only, never outcomes.** The check reads what a manifest says an incident is (its scenario, its
split, its variant group and its ground-truth codes). It has no field for a result, an answer or a score, and it
imports nothing that produces one. Held-out manifests stay private (ADR-0025): the check runs where they are, and
only its pass or fail and the counts are published.

A check that is given no held-out incident fails: it has checked nothing.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

RULE_VERSION = "heldout-composition-2026-12-01.1"
DECISION_SPLIT = "heldout"  # benchmarks/thresholds.yaml, decision_split
MINIMUM = {"no_incident_alert_noise": 3, "insufficient_evidence": 3}


@dataclass(frozen=True)
class Entry:
    """What a manifest says one incident is. Nothing about how any arm did on it."""

    scenario: str
    split: str
    variant_group: str
    root_causes: tuple[str, ...]


def counts(entries: Iterable[Entry], split: str = DECISION_SPLIT) -> dict[str, tuple[int, int]]:
    """For each code in MINIMUM: (incidents in the split with that code as ground truth, distinct variant groups)."""
    incidents: dict[str, int] = defaultdict(int)
    groups: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        if entry.split != split:
            continue
        for code in MINIMUM:
            if code in entry.root_causes:
                incidents[code] += 1
                groups[code].add(entry.variant_group)
    return {code: (incidents[code], len(groups[code])) for code in MINIMUM}


def problems(entries: Iterable[Entry]) -> list[str]:
    """Why the held-out split can't measure overcorrection, or an empty list."""
    listed = list(entries)
    if not any(entry.split == DECISION_SPLIT for entry in listed):
        return ["no held-out incident was given: nothing was checked"]
    found = []
    for code, (incidents, groups) in counts(listed).items():
        least = MINIMUM[code]
        if incidents < least or groups < least:
            found.append(
                f"{code}: {incidents} incident(s) from {groups} variant group(s) in held-out;"
                f" at least {least} from {least} different groups are needed"
            )
    return found
