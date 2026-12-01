"""Amendment 5 (2026-12-01, before M9): uncited statements of absence are scored apart from other false claims.

The verifier removes every fact and timeline entry that cites nothing, and the protocol counts each one as a false
claim (docs/benchmark-protocol.md, section 6, step 2). In the one live run on the dev incidents, almost all of the
removed statements said that something was not there: "no configuration changes were recorded", "metrics are not
stored yet". Such a statement can't cite the row that isn't there. The owner decided (2026-12-01) that these are
scored separately from false claims that assert something.

The rule is this module, fixed before any held-out run:

- An **absence statement** is a removed statement that cites nothing, whose text matches `ABSENCE` (it says that
  something is missing, empty, not stored, not returned or not recorded), and that names no particular member,
  stay, event, offset or partition (`SPECIFIC`). A statement about one particular thing could cite that thing.
- A statement that cites an ID no tool returned is never an absence statement, whatever its text.
- Everything else that was removed is an **asserted false claim**.

`benchmarks/thresholds.yaml`'s `citations.max_false_claims_per_incident` (0) is held against the asserted count.
The absence count is reported beside it, and so is the old total, so the change can be seen. No threshold's number
changed.

This rule was written after the dev live results were read (dev may be looked at; docs/benchmark-protocol.md,
section 4). At this commit no scorer imports it; the first score that uses it will say so in the amendment.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

RULE_VERSION = "absence-2026-12-01.1"
ABSENCE = re.compile(
    r"\b("
    r"no|none|nothing|nobody|neither|nor|"
    r"empty|absent|missing|zero|"
    r"not (?:yet )?(?:stored|recorded|returned|available|present|found|logged|built|seen|captured|shown)|"
    r"(?:was|were|is|are|has|have|had|did|does|do) not|"
    r"(?:wasn't|weren't|isn't|aren't|hasn't|haven't|hadn't|didn't|doesn't|don't)|"
    r"without|lacks?|only empty"
    r")\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Removed:
    statement: str
    citations: tuple[str, ...]
    reason: str  # "absence" or "asserted"


# A statement that names one particular member, stay, event, offset or partition makes a claim about that thing,
# even when it is worded as an absence ("GR-30401's points were not credited"). Such a statement could cite the
# rows it is about, so it is never scored as an absence statement.
SPECIFIC = re.compile(
    r"\b(?:GR-\d{3,}|BR-\d{3,}|ML-\d{3,}|corr-[0-9a-f]{6,}|"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|"
    r"offsets? \d+|partitions? \d+)\b",
    re.IGNORECASE,
)


def is_absence(statement: str, citations: Iterable[str]) -> bool:
    """True for a statement that cites nothing, says that something is not there, and names no particular
    member, stay, event, offset or partition."""
    return not tuple(citations) and bool(ABSENCE.search(statement)) and not SPECIFIC.search(statement)


def removed_statements(raw_answer: Any, returned_ids: Iterable[str]) -> list[Removed]:
    """Every fact and timeline entry of a raw answer that the verifier removes, classified. Uncited entries and
    entries citing an ID no tool returned are the ones the verifier removes (app/investigator/verify.py)."""
    if not isinstance(raw_answer, Mapping):
        return []
    returned = set(returned_ids)
    found: list[Removed] = []
    for part in ("facts", "timeline"):
        entries = raw_answer.get(part)
        for entry in entries if isinstance(entries, list) else ():
            if not isinstance(entry, Mapping):
                continue
            statement = str(entry.get("statement", ""))
            cited = entry.get("citations")
            citations = tuple(str(c) for c in cited) if isinstance(cited, list) else ()
            if citations and set(citations) <= returned:
                continue  # kept by the verifier
            kind = "absence" if is_absence(statement, citations) else "asserted"
            found.append(Removed(statement, citations, kind))
    return found


def split(raw_answer: Any, returned_ids: Iterable[str]) -> dict[str, int]:
    """The removed statements of one answer, counted: absence, asserted, and the total the protocol counted."""
    removed = removed_statements(raw_answer, returned_ids)
    absence = sum(item.reason == "absence" for item in removed)
    return {"absence": absence, "asserted": len(removed) - absence, "total": len(removed)}
