"""The approval desk: a stored run's proposal becomes a bound proposal, and a person approves or rejects it.

It never changes the pipeline or the ledger. It reads what each event is (fields and a content digest) and which
credits the ledger holds for the events' stays, and writes recovery records. Every decision, and every refusal, is
an audit event that names the stored run. A request that names nothing stored is audited too, with no run
reference (ADR-0028).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Protocol

from app.recovery import policy
from app.recovery.model import (
    DLQ_REPLAY,
    Approval,
    AuditEvent,
    LedgerState,
    Proposal,
    StoredRun,
    Target,
    binding_hash,
    message_set,
    not_found,
)
from app.recovery.policy import NotFound, Refusal

INVALID_ACTOR = "(invalid)"


class Records(Protocol):
    def run(self, run_id: str) -> StoredRun | None: ...
    def proposal(self, proposal_id: str, version: int) -> Proposal | None: ...
    def latest_version(self, proposal_id: str) -> int: ...
    def approved(self, proposal_id: str, version: int) -> bool: ...
    def rejected(self, proposal_id: str, version: int) -> bool: ...
    def add_proposal(self, proposal: Proposal, audit: AuditEvent) -> None: ...
    def add_approval(self, approval: Approval, ttl_seconds: float, audit: AuditEvent) -> None: ...
    def audit(self, event: AuditEvent) -> None: ...


class Pipeline(Protocol):
    def fingerprints(self, event_ids: tuple[str, ...]) -> list[Target]: ...


class Ledger(Protocol):
    def credits(self, stay_ids: tuple[str, ...]) -> LedgerState: ...


def _actor(name: str) -> str:
    try:
        return policy.principal(name)
    except Refusal:
        return INVALID_ACTOR


class Desk:
    def __init__(
        self, records: Records, pipeline: Pipeline, ledger: Ledger, new_id: Callable[[], str] | None = None
    ) -> None:
        self.records, self.pipeline, self.ledger = records, pipeline, ledger
        self.new_id = new_id or (lambda: uuid.uuid4().hex)

    def propose(
        self,
        run_id: str,
        requested_by: str,
        event_ids: tuple[str, ...] | None = None,
        proposal_id: str | None = None,
    ) -> Proposal:
        """Bind a proposal to the stored run's diagnosis and to the exact events as they are now.

        `event_ids` may narrow the run's proposal and may never widen it. Naming an existing `proposal_id` writes
        its next version, which makes any approval of an earlier version useless."""
        run = self.records.run(run_id)
        if run is None:
            self.records.audit(not_found("propose", "run", run_id, _actor(requested_by)))
            raise NotFound(f"no stored run {run_id!r}")
        version, earlier = 1, None
        if proposal_id:
            earlier = self._proposal("propose", requested_by, proposal_id, self.records.latest_version(proposal_id))
            version = earlier.version + 1
        try:
            if earlier is not None and earlier.run_id != run_id:
                raise Refusal("another_runs_proposal")  # a version can't move a proposal to a different diagnosis
            actor = policy.principal(requested_by)
            proposed = policy.proposed_replay(run)
            cause = policy.supporting_cause(run, DLQ_REPLAY)
            wanted = tuple(event_ids) if event_ids is not None else proposed
            targets = self.pipeline.fingerprints(wanted)
            policy.check_targets(wanted, proposed, targets)
            messages = message_set([target for target in targets if target.event_id in set(wanted)])
            ledger = self.ledger.credits(tuple(sorted({str(message["stay_id"]) for message in messages})))
            policy.check_not_credited(messages, ledger)
        except Refusal as refusal:
            # A refused first version has no proposal: its audit event names the run only.
            self._refused(
                "proposal_refused", run_id, requested_by, refusal, proposal_id, version if proposal_id else None
            )
            raise
        proposal_id = proposal_id or self.new_id()
        bound = binding_hash(proposal_id, version, run_id, DLQ_REPLAY, cause, messages, ledger)
        proposal = Proposal(proposal_id, version, run_id, DLQ_REPLAY, cause, actor, messages, bound, ledger)
        detail = {"events": len(messages), "binding_hash": bound, "root_cause": cause, "ledger_credits": len(ledger)}
        self.records.add_proposal(proposal, AuditEvent("proposed", run_id, actor, proposal_id, version, detail=detail))
        return proposal

    def approve(
        self,
        proposal_id: str,
        version: int,
        approved_by: str,
        ttl_seconds: float = policy.DEFAULT_TTL_SECONDS,
    ) -> Approval:
        """Record a person's approval of one proposal version, if nothing has changed since it was written."""
        proposal = self._proposal("approve", approved_by, proposal_id, version)
        try:
            actor = policy.principal(approved_by)
            policy.check_approver(proposal.requested_by, actor)
            policy.check_ttl(ttl_seconds)
            policy.check_intact(proposal)
            policy.check_diagnosis_recorded(proposal)
            if self.records.latest_version(proposal_id) != version:
                raise Refusal("superseded")
            if self.records.rejected(proposal_id, version):
                raise Refusal("rejected")
            if self.records.approved(proposal_id, version):
                raise Refusal("already_approved")
            ids = proposal.event_ids
            now = self.pipeline.fingerprints(ids)
            policy.check_targets(ids, ids, now)
            policy.check_unchanged(proposal, message_set(now))
            policy.check_ledger_unchanged(proposal, self.ledger.credits(proposal.stay_ids))
        except Refusal as refusal:
            self._refused(
                "approval_refused", proposal.run_id, approved_by, refusal, proposal_id=proposal_id, version=version
            )
            raise
        approval = Approval(self.new_id(), proposal_id, version, proposal.requested_by, proposal.binding_hash, actor)
        detail = {"binding_hash": proposal.binding_hash, "ttl_seconds": ttl_seconds, "events": len(ids)}
        audit = AuditEvent("approved", proposal.run_id, actor, proposal_id, version, approval.approval_id, detail)
        self.records.add_approval(approval, ttl_seconds, audit)
        return approval

    def reject(self, proposal_id: str, version: int, rejected_by: str, reason_code: str = "not_wanted") -> None:
        """A person says no. The version can't be approved afterwards."""
        proposal = self._proposal("reject", rejected_by, proposal_id, version)
        actor = policy.principal(rejected_by)
        detail = {"reason": reason_code[:40]}
        self.records.audit(AuditEvent("rejected", proposal.run_id, actor, proposal_id, version, detail=detail))

    def _proposal(self, request: str, by: str, proposal_id: str, version: int) -> Proposal:
        proposal = self.records.proposal(proposal_id, version)
        if proposal is None:
            self.records.audit(not_found(request, "proposal", proposal_id, _actor(by), version))
            raise NotFound(f"no proposal {proposal_id!r} version {version}")
        return proposal

    def _refused(
        self, kind: str, run_id: str, by: str, refusal: Refusal, proposal_id: str | None, version: int | None
    ) -> None:
        detail = {"reason": refusal.code, **refusal.detail}
        self.records.audit(AuditEvent(kind, run_id, _actor(by), proposal_id, version, detail=detail))
