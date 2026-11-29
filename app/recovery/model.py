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


def binding_hash(
    proposal_id: str, version: int, run_id: str, action: str, root_cause: str, messages: tuple[dict[str, Any], ...]
) -> str:
    """SHA-256 over the proposal's identity, version, run, action, diagnosis and exact events.

    Any change to any of them gives a different hash, so an approval of one can't be used for another."""
    document = {
        "proposal_id": proposal_id,
        "version": version,
        "run_id": run_id,
        "action": action,
        "root_cause": root_cause,
        "events": sorted(([message[name] for name in BOUND_FIELDS] for message in messages), key=lambda row: row[0]),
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

    @property
    def event_ids(self) -> tuple[str, ...]:
        return tuple(str(message["event_id"]) for message in self.message_set)

    def computed_hash(self) -> str:
        return binding_hash(self.proposal_id, self.version, self.run_id, self.action, self.root_cause, self.message_set)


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
    run_id: str
    actor: str
    proposal_id: str | None = None
    version: int | None = None
    approval_id: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)
