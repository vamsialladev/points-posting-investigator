"""What deterministic code does to an answer before anyone sees it (RFC-0002: citations, and the proposal gate).

1. **Citations.** A fact or a timeline entry stays only if it cites evidence, and every ID it cites was returned by
   a tool in this run. Anything else is removed and counted as a false claim (benchmark protocol, section 6).
2. **The proposal gate.** A proposed recovery is checked against the evidence by rule, not by the provider's word.
   A replay may name only dead-lettered corrections whose original has posted since. A poison event or an
   undecodable event is never replayable: the same bytes would fail again. A refused proposal becomes "none" and
   the refusal is recorded.

Passing the gate makes a proposal eligible to be shown to a person. It approves nothing and executes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.evidence.model import Snapshot
from app.investigator.schema import Answer, Recovery

REPLAYABLE_CLASS = "original_missing"


def eligible_replays(snapshot: Snapshot) -> frozenset[str]:
    """Event IDs of dead-lettered corrections whose stay now has a posting for revision 1."""
    posted = {item.data.get("stay_id") for item in snapshot.of("posting") if item.data.get("revision") == 1}
    return frozenset(
        str(item.data["event_id"])
        for item in snapshot.of("dead_letter")
        if item.data.get("error_class") == REPLAYABLE_CLASS
        and item.data.get("event_id")
        and item.data.get("stay_id") in posted
    )


@dataclass(frozen=True)
class Verified:
    answer: Answer
    false_claims: int = 0
    removed: tuple[str, ...] = ()  # why each statement was removed: "uncited" or "unreturned:<id>"
    refused_proposal: str = ""  # empty when the proposal passed the gate or there was none


def _check(citations: tuple[str, ...], returned: frozenset[str]) -> str:
    if not citations:
        return "uncited"
    unknown = [cited for cited in citations if cited not in returned]
    return f"unreturned:{unknown[0][:80]}" if unknown else ""


def _gate(recovery: Recovery, snapshot: Snapshot) -> str:
    if recovery.code == "dlq_replay":
        outside = set(recovery.replay_event_ids) - eligible_replays(snapshot)
        return f"ineligible_replay:{len(outside)}_of_{len(recovery.replay_event_ids)}" if outside else ""
    if recovery.code == "outbox_rerun":
        dead = [item for item in snapshot.of("outbox") if item.data.get("status") == "dead"]
        return "" if dead else "no_dead_outbox_rows"
    return ""  # none, or a pause and resume: nothing to check against stored evidence yet


def verify(answer: Answer, returned: frozenset[str], snapshot: Snapshot) -> Verified:
    removed: list[str] = []
    facts, timeline = [], []
    for fact in answer.facts:
        problem = _check(fact.citations, returned)
        removed.append(problem) if problem else facts.append(fact)
    for entry in answer.timeline:
        problem = _check(entry.citations, returned)
        removed.append(problem) if problem else timeline.append(entry)
    refused = _gate(answer.recovery, snapshot)
    cleaned = answer.model_copy(
        update={
            "facts": tuple(facts),
            "timeline": tuple(timeline),
            "recovery": Recovery() if refused else answer.recovery,
        }
    )
    return Verified(cleaned, len(removed), tuple(removed), refused)
