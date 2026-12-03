"""The private store of the Milestone 9 dataset (ADR-0025, condition 1), and what is done to it before any model call.

The store is a folder **outside this public repository** (the owner's private repo `points-posting-heldout`):

    salt.txt                     hex; never printed, never copied into this repository
    incidents.json               every incident: id, scenario, run, pair, split, variant group, timing, noise
    manifests/<id>.json          each private incident's plan: its ground truth, events and steps
    snapshots/<id>.json          its evidence, taken on a real stack (`app.dataset.generate`)

Four steps, in this order, none of which calls a model:

1. `write`: the incident list and manifests, from the salt. Composition is checked first (protocol section 3,
   amendment 9).
2. `check`: every private incident has a snapshot, and every snapshot agrees with its manifest
   (`manifest_check.compare`). A disagreeing incident is generated again, never relabelled.
3. `leakscan`: no private incident's id, member number, stay or event ID is in a tracked file of this repository
   (ADR-0025's limit: the public guard can't see an unmarked file).
4. `seal`: the SHA-256 of the whole private set goes into `benchmarks/heldout.seal.json` here: a hash, a count, a
   date and a note, nothing else (`tests/test_heldout_guard.py`).

Output names incidents by their opaque id only, and counts. Simulated system, synthetic data.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.dataset import build
from app.evidence.model import Snapshot
from app.scenarios import manifest_check, plans, variants
from app.scenarios.run import plan_json

ROOT = Path(__file__).resolve().parents[2]
SEAL = ROOT / "benchmarks" / "heldout.seal.json"
NOT_RUN, MISMATCH = 3, 1


class StoreError(ValueError):
    pass


def outside_this_repo(store: Path, root: Path = ROOT) -> Path:
    """The store, resolved. Refused when it is inside the public repository."""
    resolved = store.resolve()
    if resolved == root or root in resolved.parents:
        raise StoreError("the private store must be outside this public repository")
    return resolved


def key(store: Path) -> bytes:
    path = store / "salt.txt"
    if not path.is_file():
        raise StoreError("the store has no salt.txt")
    return variants.key_from_salt(path.read_text(encoding="utf-8"))


def _dump(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def manifest_document(incident: build.Incident, salt_key: bytes) -> dict[str, Any]:
    document = json.loads(json.dumps(plan_json(incident.plan(salt_key)), default=str))
    return {"incident": incident.to_json(), **document}


def write(store: Path) -> dict[str, int]:
    """Write `incidents.json` and the manifests. Refuses to change an existing different list."""
    salt_key = key(store)
    incidents = build.build(salt_key)
    found = build.problems(incidents)
    if found:
        raise StoreError("the dataset is not what the protocol asks for: " + "; ".join(found))
    listing = _dump({"version": build.VERSION, "incidents": [i.to_json() for i in incidents]})
    path = store / "incidents.json"
    if path.exists() and path.read_text(encoding="utf-8") != listing:
        raise StoreError("incidents.json exists and differs: the dataset is not rebuilt over itself")
    path.write_text(listing, encoding="utf-8", newline="\n")
    folder = store / "manifests"
    folder.mkdir(exist_ok=True)
    for incident in private(incidents):
        (folder / f"{incident.id}.json").write_text(
            _dump(manifest_document(incident, salt_key)), encoding="utf-8", newline="\n"
        )
    return build.counts(incidents)


def incidents(store: Path) -> list[build.Incident]:
    raw = json.loads((store / "incidents.json").read_text(encoding="utf-8"))
    return [build.Incident.from_json(item) for item in raw["incidents"]]


def private(listed: list[build.Incident]) -> list[build.Incident]:
    return [incident for incident in listed if incident.split != build.DEV]


def block_members(incident: build.Incident, salt_key: bytes) -> set[str]:
    block = plans.Block(incident.scenario, incident.run, variant=incident.variant(salt_key))
    return {block.member(j) for j in range(block.members)}


def check(store: Path) -> tuple[int, dict[str, list[str]]]:
    """(snapshots checked, problems by incident id). A missing snapshot or a changed manifest is a problem."""
    salt_key = key(store)
    listed = incidents(store)
    problems: dict[str, list[str]] = {}
    found = build.problems(listed)
    if found:
        problems["dataset"] = found
    if listed != build.build(salt_key):
        problems.setdefault("dataset", []).append("incidents.json is not what this salt builds")
    checked = 0
    for incident in private(listed):
        mine: list[str] = []
        stored = store / "manifests" / f"{incident.id}.json"
        if not stored.is_file() or json.loads(stored.read_text("utf-8")) != manifest_document(incident, salt_key):
            mine.append("the stored manifest is missing or differs from the plan")
        path = store / "snapshots" / f"{incident.id}.json"
        if not path.is_file():
            mine.append("no snapshot")
        else:
            checked += 1
            raw = json.loads(path.read_text(encoding="utf-8"))
            if raw.get("scenario_run") != incident.id:
                mine.append(f"the snapshot says it is {str(raw.get('scenario_run'))[:20]!r}")
            snapshot = Snapshot.from_json(raw)
            manifest = incident.plan(salt_key).manifest
            mine += manifest_check.compare(manifest, snapshot, block_members(incident, salt_key))
        if mine:
            problems[incident.id] = mine
    return checked, problems


def secrets_of(store: Path) -> dict[str, set[str]]:
    """What would give a private incident away if it were in the public tree."""
    salt_key = key(store)
    found: dict[str, set[str]] = {"incident ids": set(), "members": set(), "stays": set(), "event ids": set()}
    for incident in private(incidents(store)):
        manifest = incident.plan(salt_key).manifest
        found["incident ids"] |= {incident.id, incident.variant_group}
        found["event ids"] |= {event.event_id for event in manifest.events}
        found["stays"] |= {event.stay_id for event in manifest.events} | {
            a.stay_id for a in manifest.affected if a.stay_id
        }
        found["members"] |= {event.member_number for event in manifest.events}
        found["members"] |= {affected.member_number for affected in manifest.affected}
    found["salt"] = {(store / "salt.txt").read_text(encoding="utf-8").strip()}
    return found


def tracked(tree: Path) -> list[str]:
    command = ["git", "ls-files", "-z"]  # git from PATH, as the guard in tests/test_heldout_guard.py runs it
    listed = subprocess.run(command, cwd=tree, capture_output=True, check=True).stdout  # noqa: S603
    return [name for name in listed.decode("utf-8").split("\0") if name]


def leakscan(store: Path, tree: Path) -> tuple[int, dict[str, list[str]]]:
    """(files scanned, what was found by file). Counts and kinds only: never the value that was found."""
    secrets = secrets_of(store)
    scanned, found = 0, {}
    for name in tracked(tree):
        path = tree / name
        if not path.is_file():
            continue
        scanned += 1
        text = path.read_bytes().decode("utf-8", errors="replace")
        hits = [f"{kind}: {sum(value in text for value in values)}" for kind, values in secrets.items()
                if any(value in text for value in values)]  # fmt: skip
        if hits:
            found[name] = hits
    return scanned, found


def bundle(store: Path) -> bytes:
    """The bytes the seal hashes: the private incidents, their manifests and their snapshots' hashes."""
    listed = private(incidents(store))
    document = {
        "version": build.VERSION,
        "incidents": [incident.to_json() for incident in listed],
        "manifests": {i.id: json.loads((store / "manifests" / f"{i.id}.json").read_text("utf-8")) for i in listed},
        "snapshots": {
            i.id: hashlib.sha256((store / "snapshots" / f"{i.id}.json").read_bytes()).hexdigest() for i in listed
        },
    }
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode("utf-8")


def seal(store: Path, *, today: str | None = None) -> dict[str, Any]:
    """The seal for this store. Refused unless the store checks clean."""
    checked, problems = check(store)
    if problems or not checked:
        raise StoreError(f"the store does not check clean ({len(problems)} problem(s), {checked} checked): no seal")
    listed = private(incidents(store))
    counted = build.counts(listed)
    return {
        "algorithm": "sha256",
        "sha256": hashlib.sha256(bundle(store)).hexdigest(),
        "sealed_at": today or datetime.now(UTC).date().isoformat(),
        "incidents": counted[build.HELDOUT],
        "note": (
            f"{len(listed)} private incidents sealed ({counted[build.VALIDATION]} validation,"
            f" {counted[build.HELDOUT]} decision split, {counted[build.STRESS]} stress); dataset {build.VERSION}."
            " The hash covers incidents.json's private entries, every manifest and every snapshot's SHA-256."
        ),
    }
