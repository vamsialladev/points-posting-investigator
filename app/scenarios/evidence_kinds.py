"""The evidence kinds each scenario's catalog entry lists (pre-M9 amendment 1, meaning unchanged).

The list is `docs/failure-catalog.evidence-kinds.yaml`, beside the frozen catalog. This module only reads it.
No score uses it yet: the first scorer to do so is a later commit (docs/preregistration-amendments.md).
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

import yaml

from app.scenarios import catalog

PATH = Path(__file__).resolve().parents[2] / "docs" / "failure-catalog.evidence-kinds.yaml"


@cache
def load() -> dict[str, Any]:
    document: dict[str, Any] = yaml.safe_load(PATH.read_text(encoding="utf-8"))
    return document


def listed(scenario: str, pair: str | None = None) -> frozenset[str]:
    """The kinds the entry's Evidence line names, as present or as absent. S15 is the union of its pair's parts;
    S17 is S05's."""
    entry = load()["scenarios"][scenario]
    if "same_as" in entry:
        return listed(entry["same_as"])
    if "union_of" in entry:
        if pair not in catalog.PAIRS:
            raise ValueError(f"{scenario} needs a pair: one of {catalog.PAIRS}")
        return frozenset().union(*(listed(part) for part in entry["union_of"][pair]))
    return frozenset(item["kind"] for part in ("present", "absent") for item in entry.get(part, ()))
