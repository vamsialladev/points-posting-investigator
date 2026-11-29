"""No held-out answer, label or expected root cause may be in the public tree (ADR-0025, owner's condition 2).

The repository is public. Held-out incidents and their answers live only in a private store; the only thing this
repository may hold about them is a hash, in `benchmarks/heldout.seal.json`, committed before the first held-out
run. This file fails CI when a tracked file looks like held-out material:

- a path that names held-out data (anything but the seal);
- a snapshot folder other than `benchmarks/snapshots/dev/`, or a snapshot that isn't a run-0 dev incident;
- a data file that labels something with a split other than dev, or with a run other than the dev run;
- a workflow that mentions held-out data (held-out scoring runs in a private workflow, not here);
- a seal that holds anything but a hash and a count.

What this can't see: a file that holds held-out answers with no marker at all. The private scoring workflow covers
that side in Milestone 9, by scanning this tree for the private incidents' member numbers and event IDs.

A guard that scans nothing must fail (standing rule 7): the first test counts what was scanned.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.evidence import dev
from app.scenarios import catalog

ROOT = Path(__file__).resolve().parents[1]
SEAL = "benchmarks/heldout.seal.json"
HELD_OUT = re.compile(r"held[-_ ]?out", re.IGNORECASE)
DATA_SUFFIXES = (".json", ".jsonl", ".ndjson", ".yaml", ".yml", ".csv")
# Code and prose may say "held-out" (the protocol, the ADRs, this guard). Data and workflows may not.
PROSE_OR_CODE = (".md", ".py", ".ps1", ".toml", ".mako", ".txt")
ALLOWED_SPLITS = ("dev",)  # widened only by an owner decision in Milestone 9
SEAL_KEYS = {"algorithm", "sha256", "sealed_at", "incidents", "note"}
DEV_SNAPSHOTS = {f"{dev.name(scenario)}.json" for scenario in catalog.SCENARIOS}


def tracked() -> list[str]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [name for name in listed.decode("utf-8").split("\0") if name]


def path_problem(path: str) -> str:
    """Why this tracked path may not exist, or an empty string."""
    if path == SEAL:
        return ""
    if HELD_OUT.search(path) and not path.endswith(PROSE_OR_CODE):
        return "a path that names held-out data"
    parts = path.split("/")
    if parts[:2] == ["benchmarks", "snapshots"]:
        if len(parts) != 4 or parts[2] != "dev":
            return "a snapshot outside benchmarks/snapshots/dev/"
        if parts[3] not in DEV_SNAPSHOTS:
            return "a snapshot that is not one of the 18 run-0 dev incidents"
    if parts[0] == ".scenario-runs":
        return "a scenario manifest (they hold each incident's answer and are never committed)"
    return ""


def _walk(document: Any) -> Any:
    yield document
    if isinstance(document, dict):
        for value in document.values():
            yield from _walk(value)
    elif isinstance(document, list):
        for value in document:
            yield from _walk(value)


def label_problems(document: Any) -> list[str]:
    """Labels inside one parsed data file that only held-out (or any non-dev) material would carry."""
    problems = []
    for node in _walk(document):
        if not isinstance(node, dict):
            continue
        split = node.get("split")
        if isinstance(split, str) and not split.strip().lower().startswith(ALLOWED_SPLITS):
            problems.append(f"split {split[:40]!r}")
        named = node.get("scenario_run")
        if isinstance(named, str) and f"{named}.json" not in DEV_SNAPSHOTS:
            problems.append(f"scenario_run {named[:40]!r}")
        run = node.get("run")
        if isinstance(run, int) and not isinstance(run, bool) and run != dev.DEV_RUN and "scenario" in node:
            problems.append(f"scenario {str(node['scenario'])[:10]!r} at run {run}")
    return problems


def parsed(path: str, text: str) -> list[Any]:
    if path.endswith((".jsonl", ".ndjson")):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if path.endswith(".json"):
        return [json.loads(text)]
    if path.endswith((".yaml", ".yml")):
        return list(yaml.safe_load_all(text))
    return []


def seal_problems(document: Any) -> list[str]:
    if not isinstance(document, dict):
        return ["the seal is not an object"]
    problems = [f"unexpected key {key!r}" for key in sorted(set(document) - SEAL_KEYS)]
    if not re.fullmatch(r"[0-9a-f]{64}", str(document.get("sha256", ""))):
        problems.append("sha256 is not 64 hex characters")
    if document.get("algorithm") != "sha256":
        problems.append("algorithm must be sha256")
    if not isinstance(document.get("incidents"), int):
        problems.append("incidents must be a count")
    if any(isinstance(value, dict | list) for value in document.values()):
        problems.append("the seal holds a structure: only a hash, a date, a count and a note belong in it")
    return problems


def test_the_guard_scans_the_tracked_tree_and_finds_no_held_out_material():
    files = tracked()
    data = [path for path in files if path.endswith(DATA_SUFFIXES)]
    workflows = [path for path in files if path.startswith(".github/workflows/")]
    assert len(files) > 100 and len(data) >= 20 and len(workflows) >= 2, "a guard that scans nothing must fail"

    problems = [f"{path}: {reason}" for path in files if (reason := path_problem(path))]
    documents = 0
    for path in data:
        text = (ROOT / path).read_text(encoding="utf-8")
        if path == SEAL:
            problems += [f"{path}: {reason}" for reason in seal_problems(json.loads(text))]
            continue
        if HELD_OUT.search(path):
            continue  # already reported by its path
        for document in parsed(path, text):
            documents += 1
            problems += [f"{path}: {reason}" for reason in label_problems(document)]
    for path in workflows:
        if HELD_OUT.search((ROOT / path).read_text(encoding="utf-8")):
            problems.append(f"{path}: a public workflow mentions held-out data; held-out scoring runs privately")
    assert documents >= 20
    assert problems == []


def test_the_snapshots_in_the_tree_are_exactly_the_eighteen_dev_incidents():
    snapshots = {path.split("/")[-1] for path in tracked() if path.startswith("benchmarks/snapshots/")}
    assert snapshots == DEV_SNAPSHOTS and len(snapshots) == 18


@pytest.mark.parametrize(
    "path",
    [
        "benchmarks/snapshots/heldout/S05-run7.json",
        "benchmarks/snapshots/validation/S05-run3.json",
        "benchmarks/snapshots/dev/S05-run7.json",
        "benchmarks/held_out/manifests.jsonl",
        "benchmarks/results/live/held-out-answers.csv",
        "data/HeldOut.labels.yaml",
        ".scenario-runs/S05-run7.json",
    ],
)
def test_the_guard_catches_a_held_out_path(path):
    assert path_problem(path)


@pytest.mark.parametrize(
    "document",
    [
        {"split": "held_out", "incidents": []},
        {"split": "validation"},
        {"incidents": [{"scenario_run": "S05-run7", "root_cause": "poison_event"}]},
        {"rows": [{"scenario": "S05", "run": 7, "expected_root_cause": "poison_event"}]},
        [{"scenario": "S15", "run": 0}, {"scenario": "S15", "run": 12}],
    ],
)
def test_the_guard_catches_a_label_only_non_dev_material_would_carry(document):
    assert label_problems(document)


def test_the_guard_lets_dev_material_and_prose_through():
    for path in ("docs/benchmark-protocol.md", "tests/test_heldout_guard.py", SEAL, str(dev.path("S05").name)):
        assert path_problem(path) == ""
    assert path_problem(f"benchmarks/snapshots/dev/{dev.name('S15')}.json") == ""
    assert label_problems({"split": "dev (18 incidents)", "rows": [{"scenario": "S05", "run": 0}]}) == []
    assert label_problems({"scenario_run": dev.name("S05")}) == []


def test_a_seal_may_hold_a_hash_and_a_count_and_nothing_else():
    good = {"algorithm": "sha256", "sha256": "ab" * 32, "sealed_at": "2027-01-01", "incidents": 60, "note": "x"}
    assert seal_problems(good) == []
    assert seal_problems(good | {"answers": {"H01": "poison_event"}})
    assert seal_problems(good | {"sha256": "not-a-hash"})
    assert seal_problems(good | {"note": ["S05", "poison_event"]})
    assert seal_problems([good])
