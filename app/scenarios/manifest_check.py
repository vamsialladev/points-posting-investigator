"""Compare an incident's manifest with its own evidence snapshot, before the incident enters a dataset.

    python -m app.scenarios.manifest_check benchmarks/snapshots/dev [another folder ...]

Exit codes: 0 = every snapshot agrees with its manifest, 1 = at least one disagrees (the build fails),
3 = NOT RUN (no snapshot file was found: a check that checks nothing does not pass).

Why: a manifest is built by pure code from (scenario, run, pair). It says what the trigger is *built* to produce.
A snapshot is what a real stack *did*. Two dev manifests once listed the wrong affected members and nothing
noticed until an evaluation was read (docs/preregistration-amendments.md, amendment 2). Which event a rate-limited
ledger lets through depends on timing, so from Milestone 9 on every generated incident is checked here. An
incident that disagrees is regenerated, not relabelled: this module never changes a manifest or a snapshot.

What is compared comes from the catalog's "Affected members" rules (docs/failure-catalog.md), read from the
snapshot without knowing the scenario:

- `delayed`: the members of the events that were parked for a failure (they have an error class) and are not
  dead. An event parked only to keep its member's order has no error class and is not counted; one that was
  parked for a failure and has posted since still is, because it was delayed.
- `not_posted`: the members in the dead letters' keys (a correction whose original is missing is not one of them).
- `correction_missing`: the member of a dead-lettered correction whose original is missing. Those dead letters
  are also the exact message set of a correct `dlq_replay`.
- `wrong_dates`: the members of the events whose own time is hours away from the broker's.
- `undecidable`: the member asking about a stay that no other evidence mentions.

It also checks that every event the trigger sent is on a topic in the window, that no member from outside the
incident's own block is in the snapshot, and that no read was cut short.

Simulated system, synthetic data.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from app.evidence.model import Evidence, Snapshot
from app.scenarios import catalog, plans, steps

NOT_RUN, MISMATCH = 3, 1
NAME = re.compile(r"^(S\d{2})(?:-([AB]))?-run(\d+)$")
SKEW_SECONDS_AT_LEAST = 60 * 60  # S13 skews by six hours; an honest producer is within seconds
ORIGINAL_MISSING = "original_missing"
DEAD = "dead"
MEMBER_FIELDS = ("member_number", "key")
SHOWN = 5
# Disagreements on the committed dev snapshots that are recorded and wait for the owner's decision
# (docs/preregistration-amendments.md, "Open question"). Found by this check on its first run, 2026-11-29.
# The list is exact: `--allow-recorded` lets through these files with exactly these problems and nothing else, and
# a test fails if the dev snapshots stop matching it. No incident generated from Milestone 9 on may be added here:
# a generated incident that disagrees is regenerated.
RECORDED = {
    "S03-run0": (
        "affected members (delayed): the manifest lists 4, the snapshot shows 1;"
        " only in the manifest: GR-30101, GR-30102, GR-30103",
    ),
    "S12-run0": (
        "affected members (delayed): the manifest lists 8, the snapshot shows 1;"
        " only in the manifest: GR-30551, GR-30552, GR-30553, GR-30554, GR-30555 and 2 more",
    ),
}


def _member(item: Evidence) -> str | None:
    for field in MEMBER_FIELDS:
        value = item.data.get(field)
        if isinstance(value, str) and value.startswith("GR-"):
            return value
    return None


def _members(items: Iterable[Evidence]) -> set[str]:
    return {member for member in map(_member, items) if member}


def observed(snapshot: Snapshot) -> dict[str, set[str]]:
    """The affected members a snapshot shows, by effect. The scenario is not an input."""
    dead = snapshot.of("dead_letter")
    stays_elsewhere = {item.data.get("stay_id") for item in snapshot.items if item.kind != "question"}
    skewed = [
        item
        for item in snapshot.of("event")
        if item.data.get("topic") == "stay.checked_out"
        and isinstance(item.data.get("occurred_minus_broker_seconds"), int | float)
        and abs(item.data["occurred_minus_broker_seconds"]) >= SKEW_SECONDS_AT_LEAST
    ]
    return {
        steps.DELAYED: _members(
            item for item in snapshot.of("parked") if item.data.get("status") != DEAD and item.data.get("error_class")
        ),
        steps.NOT_POSTED: _members(item for item in dead if item.data.get("error_class") != ORIGINAL_MISSING),
        steps.CORRECTION_MISSING: _members(item for item in dead if item.data.get("error_class") == ORIGINAL_MISSING),
        steps.WRONG_DATES: _members(skewed),
        steps.UNDECIDABLE: _members(
            item for item in snapshot.of("question") if item.data.get("stay_id") not in stays_elsewhere
        ),
    }


def observed_replay_set(snapshot: Snapshot) -> set[str]:
    return {
        str(item.data["event_id"])
        for item in snapshot.of("dead_letter")
        if item.data.get("error_class") == ORIGINAL_MISSING and item.data.get("event_id")
    }


def _some(values: set[str]) -> str:
    listed = sorted(values)
    return ", ".join(listed[:SHOWN]) + (f" and {len(listed) - SHOWN} more" if len(listed) > SHOWN else "")


def block_members(manifest: steps.Manifest) -> set[str]:
    block = plans.Block(manifest.scenario, manifest.run)
    return {block.member(j) for j in range(block.members)}


def compare(manifest: steps.Manifest, snapshot: Snapshot) -> list[str]:
    """Every way the snapshot disagrees with the manifest. An empty list means they agree."""
    problems: list[str] = []
    if snapshot.truncated:
        problems.append(f"a read was cut short ({', '.join(snapshot.truncated)}): the snapshot is not the whole window")

    seen = observed(snapshot)
    for effect in steps.EFFECTS:
        said = {item.member_number for item in manifest.affected if item.effect == effect}
        if said != seen[effect]:
            only_manifest, only_snapshot = said - seen[effect], seen[effect] - said
            problems.append(
                f"affected members ({effect}): the manifest lists {len(said)}, the snapshot shows {len(seen[effect])}"
                + (f"; only in the manifest: {_some(only_manifest)}" if only_manifest else "")
                + (f"; only in the snapshot: {_some(only_snapshot)}" if only_snapshot else "")
            )

    replay_said, replay_seen = set(manifest.replay_event_ids), observed_replay_set(snapshot)
    if replay_said != replay_seen:
        problems.append(
            f"replay message set: the manifest names {len(replay_said)}, the snapshot's dead-lettered corrections"
            f" with a missing original are {len(replay_seen)}"
        )

    sent = {event.event_id for event in manifest.events}
    on_a_topic = {item.data.get("event_id") for item in snapshot.items if item.kind in ("event", "dead_letter")}
    missing = sent - on_a_topic
    if missing:
        problems.append(f"{len(missing)} event(s) the trigger sent are on no topic in the window: {_some(missing)}")

    strangers = _members(snapshot.items) - block_members(manifest)
    if strangers:
        problems.append(f"member(s) from outside this incident's block are in the snapshot: {_some(strangers)}")
    return problems


def parse_name(name: str) -> tuple[str, int, str | None]:
    """`S05-run0` or `S15-A-run3` -> (scenario, run, pair). Raises ValueError for anything else."""
    found = NAME.match(name)
    if not found or found.group(1) not in catalog.SCENARIOS:
        raise ValueError(f"not an incident name: {name!r}")
    return found.group(1), int(found.group(3)), found.group(2)


def check_file(path: Path) -> list[str]:
    """Check one stored snapshot against the manifest its name stands for. A file that can't be read, or whose
    name and content disagree, is a problem, never a pass."""
    try:
        raw: Any = json.loads(path.read_text(encoding="utf-8"))
        name = raw["scenario_run"]
        if name != path.stem:
            return [f"the file is named {path.stem!r} and says it is {name!r}"]
        scenario, run, pair = parse_name(name)
        manifest = plans.plan(scenario, run, pair).manifest
        snapshot = Snapshot.from_json(raw)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [f"can't be checked ({type(error).__name__}: {str(error)[:120]})"]
    return compare(manifest, snapshot)


def check_folders(folders: Iterable[Path]) -> tuple[int, dict[str, list[str]]]:
    """(files checked, problems by file) for every `*.json` directly inside the folders."""
    checked, problems = 0, {}
    for folder in folders:
        for path in sorted(folder.glob("*.json")):
            checked += 1
            found = check_file(path)
            if found:
                problems[str(path)] = found
    return checked, problems


def split_recorded(problems: dict[str, list[str]]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(new, recorded). A file counts as recorded only when its problems are exactly the recorded ones."""
    new, recorded = {}, {}
    for path, found in problems.items():
        if tuple(found) == RECORDED.get(Path(path).stem):
            recorded[path] = found
        else:
            new[path] = found
    return new, recorded


def main(argv: list[str]) -> int:
    allow = "--allow-recorded" in argv
    folders = [Path(arg) for arg in argv if not arg.startswith("--")]
    if not folders or any(arg.startswith("--") and arg != "--allow-recorded" for arg in argv):
        print(
            "usage: python -m app.scenarios.manifest_check [--allow-recorded] <snapshot folder> [...]",
            file=sys.stderr,
        )
        return NOT_RUN
    checked, problems = check_folders(folders)
    if checked == 0:
        print("NOT RUN: no snapshot file was found, so nothing was checked", file=sys.stderr)
        return NOT_RUN
    new, recorded = split_recorded(problems) if allow else (problems, {})
    for path, found in recorded.items():
        for problem in found:
            print(f"RECORDED, waiting for the owner's decision {path}: {problem}")
    for path, found in new.items():
        for problem in found:
            print(f"MISMATCH {path}: {problem}")
    print(
        f"{checked} snapshot(s) checked against their manifests; {len(new)} disagree"
        + (f"; {len(recorded)} recorded disagreement(s) let through" if allow else "")
    )
    return MISMATCH if new else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
