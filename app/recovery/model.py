"""What a proposal and an approval are, and the hash that binds one to the other."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

DLQ_REPLAY = "dlq_replay"
BOUND_FIELDS = (
    "event_id",
    "member_number",
    "stay_id",
    "revision",
    "source_topic",
    "source_partition",
    "source_offset",
    "digest",
)


@dataclass(frozen=True)
class Target:
    """One parked event, as the posting database describes it now. `digest` covers its original bytes."""

    event_id: str
    member_number: str
    stay_id: str
    revision: int
    source_topic: str
    source_partition: int
    source_offset: int
    status: str
    error_class: str | None
    original_posted: bool
    already_posted: bool
    digest: str

    def bound(self) -> dict[str, Any]:
        """The part an approval is bound to: which event, where it came from, and its content digest."""
        return {name: getattr(self, name) for name in BOUND_FIELDS}


def message_set(targets: list[Target]) -> tuple[dict[str, Any], ...]:
    return tuple(target.bound() for target in sorted(targets, key=lambda target: target.event_id))


LEDGER_FIELDS = ("idempotency_key", "stay_id", "points", "entry_id")
LedgerState = tuple[dict[str, Any], ...]


def ledger_state(rows: list[dict[str, Any]] | tuple[dict[str, Any], ...]) -> LedgerState:
    """The ledger's credits for a proposal's stays, in one fixed order: what the approval assumes (ADR-0028)."""
    kept = [{name: row[name] for name in LEDGER_FIELDS} for row in rows]
    return tuple(sorted(kept, key=lambda row: str(row["idempotency_key"])))


def ledger_key(message: dict[str, Any]) -> str:
    """The ledger's idempotency key for an event: `stay_id:revision` (RFC-0001)."""
    return f"{message['stay_id']}:{message['revision']}"


def binding_hash(
    proposal_id: str,
    version: int,
    run_id: str,
    action: str,
    root_cause: str,
    messages: tuple[dict[str, Any], ...],
    ledger: LedgerState = (),
) -> str:
    """SHA-256 over the proposal's identity, version, run, action, diagnosis, exact events and ledger state.

    Any change to any of them gives a different hash, so an approval of one can't be used for another."""
    document = {
        "proposal_id": proposal_id,
        "version": version,
        "run_id": run_id,
        "action": action,
        "root_cause": root_cause,
        "events": sorted(([message[name] for name in BOUND_FIELDS] for message in messages), key=lambda row: row[0]),
        "ledger": sorted(([credit[name] for name in LEDGER_FIELDS] for credit in ledger), key=lambda row: str(row[0])),
    }
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


@dataclass(frozen=True)
class StoredRun:
    run_id: str
    answer: dict[str, Any] | None  # the verified answer as stored; None when the run fell back to the rules


@dataclass(frozen=True)
class Proposal:
    proposal_id: str
    version: int
    run_id: str
    action: str
    root_cause: str
    requested_by: str
    message_set: tuple[dict[str, Any], ...]
    binding_hash: str
    ledger_state: LedgerState = ()  # the ledger's credits for these stays when the proposal was written

    @property
    def event_ids(self) -> tuple[str, ...]:
        return tuple(str(message["event_id"]) for message in self.message_set)

    @property
    def stay_ids(self) -> tuple[str, ...]:
        return tuple(sorted({str(message["stay_id"]) for message in self.message_set}))

    def computed_hash(self) -> str:
        return binding_hash(
            self.proposal_id,
            self.version,
            self.run_id,
            self.action,
            self.root_cause,
            self.message_set,
            self.ledger_state,
        )


@dataclass(frozen=True)
class Approval:
    approval_id: str
    proposal_id: str
    version: int
    requested_by: str
    binding_hash: str
    approved_by: str


@dataclass(frozen=True)
class ApprovalState:
    """An approval as the replayer finds it, with what the database's clock and rows say about it."""

    approval: Approval
    live: bool  # not expired
    superseded: bool  # a later version of the proposal exists
    claimed: bool  # an executor took it already


@dataclass(frozen=True)
class AuditEvent:
    kind: str
    run_id: str | None  # None only for `not_found`: the request named nothing that is stored
    actor: str
    proposal_id: str | None = None
    version: int | None = None
    approval_id: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)


NOT_FOUND = "not_found"
MAX_ASKED = 64


def not_found(request: str, asked: str, reference: object, actor: str, version: int | None = None) -> AuditEvent:
    """A request that named a run, proposal or approval that isn't stored. It has no run to refer to, so its run
    reference is null; it is recorded so that somebody trying IDs is visible. The ID that was asked for is kept as
    data, cut to 64 characters."""
    detail: dict[str, Any] = {"request": request, "asked": asked, "id": str(reference)[:MAX_ASKED]}
    if version is not None:
        detail["version"] = version
    return AuditEvent(NOT_FOUND, None, actor, detail=detail)
