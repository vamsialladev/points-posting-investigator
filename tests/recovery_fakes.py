"""In-memory stand-ins for the recovery stores, for the offline tests.

`FakeRecords` is deliberately dumb: it has no key, no foreign key and no check. Offline, the only thing between a
request and a stored row is the code's own rules, which is what those tests are about. What the database refuses
by itself is proven on real Postgres in tests/test_recovery_postgres.py.

`FakeLedger` is the ledger's `credits` table as the two read-only ledger logins see it. `FakePipeline` follows the
contract of the `replay_fingerprint` and `replay_reopen` functions (migration 0005)
and counts every re-open and every posting, so a test can assert "exactly once".
"""

from __future__ import annotations

import dataclasses
import hashlib
from collections import Counter
from typing import Any

from app.evidence.model import Snapshot
from app.investigator import loop
from app.recovery.desk import Desk
from app.recovery.model import (
    Approval,
    ApprovalState,
    AuditEvent,
    LedgerState,
    Proposal,
    StoredRun,
    Target,
    ledger_state,
)
from app.recovery.replayer import Replayer


class FakeRecords:
    def __init__(self) -> None:
        self.runs: dict[str, StoredRun] = {}
        self.proposals: dict[tuple[str, int], Proposal] = {}
        self.approvals: dict[str, Approval] = {}
        self.expires: dict[str, float] = {}
        self.claims: dict[str, list[str]] = {}
        self.recorded: dict[tuple[str, str], str] = {}
        self.trail: list[AuditEvent] = []
        self.now = 0.0

    # ----- what the desk uses -----
    def run(self, run_id: str) -> StoredRun | None:
        return self.runs.get(run_id)

    def proposal(self, proposal_id: str, version: int) -> Proposal | None:
        return self.proposals.get((proposal_id, version))

    def latest_version(self, proposal_id: str) -> int:
        return max((version for found, version in self.proposals if found == proposal_id), default=0)

    def approved(self, proposal_id: str, version: int) -> bool:
        return any((a.proposal_id, a.version) == (proposal_id, version) for a in self.approvals.values())

    def rejected(self, proposal_id: str, version: int) -> bool:
        return any((e.kind, e.proposal_id, e.version) == ("rejected", proposal_id, version) for e in self.trail)

    def add_proposal(self, proposal: Proposal, audit: AuditEvent) -> None:
        self.proposals[(proposal.proposal_id, proposal.version)] = proposal
        self.trail.append(audit)

    def add_approval(self, approval: Approval, ttl_seconds: float, audit: AuditEvent) -> None:
        self.approvals[approval.approval_id] = approval
        self.expires[approval.approval_id] = self.now + ttl_seconds
        self.trail.append(audit)

    def audit(self, event: AuditEvent) -> None:
        self.trail.append(event)

    # ----- what the replayer uses -----
    def approval(self, approval_id: str) -> ApprovalState | None:
        approval = self.approvals.get(approval_id)
        if approval is None:
            return None
        return ApprovalState(
            approval,
            live=self.now < self.expires[approval_id],
            superseded=self.latest_version(approval.proposal_id) > approval.version,
            claimed=approval_id in self.claims,
        )

    def claim(self, approval_id: str, executor: str, audit: AuditEvent) -> str:
        self.claims.setdefault(approval_id, []).append(executor)  # no key: a second claim is simply added
        self.trail.append(audit)
        return "claimed"

    def outcomes(self, approval_id: str) -> dict[str, str]:
        return {event: outcome for (found, event), outcome in self.recorded.items() if found == approval_id}

    def add_outcome(self, approval_id: str, event_id: str, outcome: str, audit: AuditEvent) -> bool:
        self.recorded[(approval_id, event_id)] = outcome
        self.trail.append(audit)
        return True

    def kinds(self) -> list[str]:
        return [event.kind for event in self.trail]

    def reasons(self, kind: str) -> list[str]:
        return [event.detail["reason"] for event in self.trail if event.kind == kind]


class FakeLedger:
    """The ledger's credits, append-only as in the real table: one row per idempotency key, never changed."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.reads = 0

    def credit(self, stay_id: str, revision: int, points: int = 600) -> None:
        key = f"{stay_id}:{revision}"
        if all(row["idempotency_key"] != key for row in self.rows):
            entry = f"L-{len(self.rows) + 1:07d}"
            self.rows.append({"idempotency_key": key, "stay_id": stay_id, "points": points, "entry_id": entry})

    def credits(self, stay_ids: tuple[str, ...]) -> LedgerState:
        self.reads += 1
        return ledger_state([row for row in self.rows if row["stay_id"] in stay_ids])


class FakePipeline:
    def __init__(self, targets: list[Target], ledger: FakeLedger | None = None) -> None:
        self.ledger = ledger
        self.events = {target.event_id: target for target in targets}
        self.reopened: Counter[str] = Counter()
        self.posted: Counter[str] = Counter()
        self.reopen_calls = 0

    def change(self, event_id: str, **fields: Any) -> None:
        self.events[event_id] = dataclasses.replace(self.events[event_id], **fields)

    def fingerprints(self, event_ids: tuple[str, ...]) -> list[Target]:
        return [self.events[event_id] for event_id in sorted(event_ids) if event_id in self.events]

    def _verdict(self, event_id: str, digest: str) -> str:
        target = self.events.get(event_id)
        if target is None:
            return "missing"
        if target.already_posted:
            return "already_posted"
        if target.status != "dead":
            return "not_dead"
        if target.digest != digest:
            return "changed"
        return "reopen" if target.error_class == "original_missing" else "ineligible"

    def reopen(self, event_ids: tuple[str, ...], digests: tuple[str, ...]) -> dict[str, str]:
        self.reopen_calls += 1
        verdicts = {
            event_id: self._verdict(event_id, digest) for event_id, digest in zip(event_ids, digests, strict=True)
        }
        if set(verdicts.values()) & {"missing", "changed", "ineligible"}:
            return {event: "held" if verdict == "reopen" else verdict for event, verdict in verdicts.items()}
        for event_id, verdict in verdicts.items():
            if verdict == "reopen":
                self.change(event_id, status="pending")
                self.reopened[event_id] += 1
        return {event: "reopened" if verdict == "reopen" else verdict for event, verdict in verdicts.items()}

    def work(self) -> None:
        """The retry worker's part, reduced to its rule: an open event posts unless it is posted already."""
        for event_id, target in list(self.events.items()):
            if target.status == "pending":
                if not target.already_posted:
                    self.posted[event_id] += 1
                    if self.ledger is not None:
                        self.ledger.credit(target.stay_id, target.revision)
                self.change(event_id, status="done", already_posted=True)


def targets_from(snapshot: Snapshot) -> list[Target]:
    """Every parked event of a dev snapshot, as the fingerprint function would describe it."""
    posted = {(item.data["stay_id"], item.data["revision"]) for item in snapshot.of("posting")}
    posted_events = {item.data.get("event_id") for item in snapshot.of("posting")}
    return [
        Target(
            event_id=str(item.data["event_id"]),
            member_number=str(item.data["member_number"]),
            stay_id=str(item.data["stay_id"]),
            revision=int(item.data["revision"]),
            source_topic=str(item.data["source_topic"]),
            source_partition=int(item.data["source_partition"]),
            source_offset=int(item.data["source_offset"]),
            status=str(item.data["status"]),
            error_class=item.data.get("error_class"),
            original_posted=(item.data["stay_id"], 1) in posted,
            already_posted=item.data["event_id"] in posted_events
            or (item.data["stay_id"], item.data["revision"]) in posted,
            digest=hashlib.sha256(str(item.data["event_id"]).encode()).hexdigest(),
        )
        for item in snapshot.of("parked")
    ]


def stored(run: loop.Investigation) -> StoredRun:
    """A run as the records database gives it back: the answer as plain JSON."""
    return StoredRun(run.run_id, run.answer.model_dump(mode="json") if run.answer else None)


@dataclasses.dataclass
class World:
    records: FakeRecords
    pipeline: FakePipeline
    desk: Desk
    kill: list[bool]
    ledger: FakeLedger

    def replayer(self, executor: str = "replayer-1", fault: Any = None) -> Replayer:
        return Replayer(
            self.records, self.pipeline, self.ledger, executor, kill_switch=lambda: self.kill[0], fault=fault
        )


def world(snapshot: Snapshot, *runs: loop.Investigation) -> World:
    ledger = FakeLedger()
    for item in snapshot.of("posting"):  # what has posted has a credit
        ledger.credit(str(item.data["stay_id"]), int(item.data["revision"]), int(item.data.get("credited_points", 0)))
    records, pipeline = FakeRecords(), FakePipeline(targets_from(snapshot), ledger)
    for run in runs:
        records.runs[run.run_id] = stored(run)
    ids = iter(f"id-{n}" for n in range(1, 1000))
    return World(records, pipeline, Desk(records, pipeline, ledger, new_id=lambda: next(ids)), [False], ledger)
