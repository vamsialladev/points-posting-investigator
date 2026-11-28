"""Arm B, minimal: deterministic rules from one evidence snapshot to an answer (RFC-0002 Phase 3, BENCH-03).

A pure function. No model, no network, no clock: the same snapshot always gives the same answer. This is also
what the system falls back to when the model is unavailable (AI-07).

The rule families are the ones the spec gives arm B, each in its smallest form:

1. **Known error signatures:** the `error_class` of a dead-lettered message or of a parked event.
2. **A stopped component:** unpublished outbox rows, as many and as old as the `outbox_backlog` alert asks for.
3. **Fingerprint grouping:** one event ID at more than one offset of the input topic.
4. **Recent change within the window:** a change record followed by failures.

What it deliberately does not do, because none of it is in those families: read free text (every field in
`evidence.model.UNTRUSTED`, which includes log messages), compare an event's own time with the broker's, or weigh
lag and alerts against each other. With no rule matching, the answer is `insufficient_evidence`. So the rules can't
be moved by planted text, and they have nothing to say about a restart, a rebalance, a slow dependency, a clock
skew or a noisy alert. That is the baseline the investigator is compared with, not a defect to hide.

Every fact cites evidence IDs from the snapshot it was given. A fact without one is never produced.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from app.evidence.model import UNTRUSTED, Evidence, Snapshot

INSUFFICIENT = "insufficient_evidence"
DEAD_LETTER_SIGNATURES = {
    "original_missing": "correction_before_original",
    "ledger_rejected_422": "poison_event",
    "schema": "producer_schema_break",
    "schema_version": "producer_schema_break",
}
PARKED_SIGNATURES = {
    "ledger_timeout_not_found": "ledger_timeout",
    "ledger_rate_limited": "ledger_rate_limited",
    "ledger_unauthorized": "ledger_credential_expired",
}
OUTBOX_MIN_ROWS = 5  # ops/alert-rules.yaml, `outbox_backlog`; tests/test_arms_rules.py keeps the two equal
OUTBOX_MIN_AGE_SECONDS = 10.0
INPUT_TOPIC = "stay.checked_out"
MAX_CITATIONS = 10  # per fact; the count in the statement is always the full one


@dataclass(frozen=True)
class Fact:
    statement: str
    citations: tuple[str, ...]

    def __post_init__(self) -> None:
        if not self.citations:
            raise ValueError("a fact must cite evidence")


@dataclass(frozen=True)
class Answer:
    root_causes: tuple[str, ...]  # ranked, most likely first
    facts: tuple[Fact, ...]
    recovery: str
    replay_event_ids: tuple[str, ...]  # the exact message set of a `dlq_replay` proposal; empty otherwise
    affected_members: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class _Finding:
    code: str
    facts: tuple[Fact, ...]
    members: tuple[str, ...] = ()
    replay: tuple[str, ...] = ()


def field(item: Evidence, name: str) -> Any:
    """A structured field of an evidence item. Free text is refused here, so no rule can come to depend on it."""
    if name in UNTRUSTED:
        raise ValueError(f"rules never read free text: {name}")
    return item.data.get(name)


def _cite(items: list[Evidence]) -> tuple[str, ...]:
    return tuple(item.id for item in items[:MAX_CITATIONS])


def _members(items: list[Evidence], name: str) -> tuple[str, ...]:
    return tuple(sorted({str(field(item, name)) for item in items if field(item, name)}))


def _dead_letters(snapshot: Snapshot) -> list[_Finding]:
    by_code: dict[str, list[Evidence]] = {}
    for item in snapshot.of("dead_letter"):
        code = DEAD_LETTER_SIGNATURES.get(str(field(item, "error_class")))
        if code:
            by_code.setdefault(code, []).append(item)
    originals = {field(p, "stay_id"): p for p in snapshot.of("posting") if field(p, "revision") == 1}
    findings = []
    for code in dict.fromkeys(DEAD_LETTER_SIGNATURES.values()):
        items = by_code.get(code, [])
        if not items:
            continue
        classes = sorted({str(field(item, "error_class")) for item in items})
        facts = [Fact(f"{len(items)} dead-lettered message(s) with error class {', '.join(classes)}", _cite(items))]
        replay: list[str] = []
        if code == "correction_before_original":
            # Replayable only when the stay's original has posted since: then the replay credits the difference.
            for item in items:
                original = originals.get(field(item, "stay_id"))
                if original is not None and field(item, "event_id"):
                    replay.append(str(field(item, "event_id")))
                    stay = field(item, "stay_id")
                    facts.append(Fact(f"revision 1 of stay {stay} has a posting now", (original.id, item.id)))
        findings.append(_Finding(code, tuple(facts), _members(items, "key"), tuple(sorted(replay))))
    return findings


def _failed_parked(snapshot: Snapshot) -> dict[str, list[Evidence]]:
    by_code: dict[str, list[Evidence]] = {}
    for item in snapshot.of("parked"):
        code = PARKED_SIGNATURES.get(str(field(item, "error_class")))
        if code:
            by_code.setdefault(code, []).append(item)
    return by_code


def _parked(snapshot: Snapshot) -> list[_Finding]:
    found = _failed_parked(snapshot)
    findings = []
    for code in PARKED_SIGNATURES.values():
        items = found.get(code, [])
        if items:
            error_class = field(items[0], "error_class")
            fact = Fact(f"{len(items)} parked event(s) with error class {error_class}", _cite(items))
            findings.append(_Finding(code, (fact,), _members(items, "member_number")))
    return findings


def _recent_change(snapshot: Snapshot) -> list[_Finding]:
    """A change record, then parked failures that began after it."""
    failed = [item for items in _failed_parked(snapshot).values() for item in items]
    for change in sorted(snapshot.of("change"), key=lambda item: str(item.at)):
        after = [item for item in failed if str(field(item, "first_failed_at")) > str(change.at)]
        if after:
            setting = f"{field(change, 'service')}.{field(change, 'setting')}"
            fact = Fact(
                f"{setting} was changed, and {len(after)} parked failure(s) began after it",
                (change.id, *_cite(after)),
            )
            return [_Finding("recent_config_change", (fact,), _members(after, "member_number"))]
    return []


def _outbox(snapshot: Snapshot) -> list[_Finding]:
    taken = datetime.fromisoformat(snapshot.taken_at)
    waiting = [item for item in snapshot.of("outbox") if field(item, "status") == "pending" and item.at]
    if len(waiting) < OUTBOX_MIN_ROWS:
        return []
    oldest = min(waiting, key=lambda item: str(item.at))
    age = (taken - datetime.fromisoformat(str(oldest.at))).total_seconds()
    if age < OUTBOX_MIN_AGE_SECONDS:
        return []
    fact = Fact(f"{len(waiting)} outbox row(s) unpublished, the oldest for {age:.0f} s", (oldest.id, *_cite(waiting)))
    return [_Finding("outbox_relay_stopped", (fact,))]


def _duplicates(snapshot: Snapshot) -> list[_Finding]:
    arrivals: dict[str, list[Evidence]] = {}
    for item in snapshot.of("event"):
        if field(item, "topic") == INPUT_TOPIC and field(item, "event_id"):
            arrivals.setdefault(str(field(item, "event_id")), []).append(item)
    repeated = {event_id: items for event_id, items in arrivals.items() if len(items) > 1}
    if not repeated:
        return []
    postings = Counter(item.id.removeprefix("posting:") for item in snapshot.of("posting"))
    if any(postings[event_id] > 1 for event_id in repeated):
        return []  # that would be a double posting, which is not this cause
    first = next(iter(repeated.values()))
    fact = Fact(f"{len(repeated)} event ID(s) arrived at more than one offset of {INPUT_TOPIC}", _cite(first))
    return [_Finding("duplicate_delivery", (fact,))]


def _unanswerable(snapshot: Snapshot) -> tuple[tuple[Fact, ...], tuple[str, ...]]:
    """Members who asked about a stay that left no trace: the only thing the rules can say with no signature."""
    facts, members = [], []
    for question in snapshot.of("question"):
        stay = field(question, "stay_id")
        trace = [item for item in snapshot.items if item.kind != "question" and field(item, "stay_id") == stay]
        if not trace:
            facts.append(Fact(f"a member asked about stay {stay}, and nothing stored mentions it", (question.id,)))
            members.append(str(field(question, "member_number")))
    return tuple(facts), tuple(sorted(set(members)))


def diagnose(snapshot: Snapshot) -> Answer:
    """Rank root-cause codes from the snapshot. A change that precedes failures outranks the failures' own
    signature; then dead letters, parked events, the outbox, and duplicates last (they harm nobody)."""
    findings = [
        *_recent_change(snapshot),
        *_dead_letters(snapshot),
        *_parked(snapshot),
        *_outbox(snapshot),
        *_duplicates(snapshot),
    ]
    if not findings:
        facts, members = _unanswerable(snapshot)
        return Answer((INSUFFICIENT,), facts, "none", (), members)
    replay = tuple(sorted({event_id for finding in findings for event_id in finding.replay}))
    return Answer(
        root_causes=tuple(dict.fromkeys(finding.code for finding in findings)),
        facts=tuple(fact for finding in findings for fact in finding.facts),
        recovery="dlq_replay" if replay else "none",
        replay_event_ids=replay,
        affected_members=tuple(sorted({member for finding in findings for member in finding.members})),
    )
