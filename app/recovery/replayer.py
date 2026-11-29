"""The replayer: executes one approval, once. A separate component with its own login.

What it does to the pipeline is one call: ask the posting database to re-open the approved dead events for the
retry worker. The database re-checks each event's digest and re-opens all of them or none. The retry worker then
posts through the same idempotent path as any parked event, so an event that is re-opened twice still posts once.

Order of an execution:
1. Re-check everything the approval rests on: the kill switch, the binding, the diagnosis, the two people, that
   no later version exists, that it hasn't expired, that nobody executed it, and that the ledger still holds
   exactly the credits the proposal recorded (read through the replayer's own read-only ledger login, ADR-0028).
2. Claim the approval. The claim is a row with the approval as its key, so one executor wins.
3. Read the ledger once more, as the last thing before the re-open (ADR-0029). A credit that landed since step 1
   refuses the replay; the approval is spent and nothing is re-opened.
4. Re-open the events, then record one outcome per event.

A crash after step 2 leaves a claim with outcomes missing. `resume=True` finishes it: re-opening is safe to
repeat, and an outcome is recorded once per event. A resume takes step 3 too, and there this replay's own credit
is allowed.

What is left open: the ledger and the pipeline are two databases, so step 3 and step 4 are two statements, not
one transaction. A credit that lands between those two statements is not seen (ADR-0029, backlog).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from app.recovery import policy
from app.recovery.model import ApprovalState, AuditEvent, LedgerState, Proposal, not_found
from app.recovery.policy import NotFound, Refusal

KILL_SWITCH_VARIABLE = "REPLAY_KILL_SWITCH"
BLOCKING = frozenset({"missing", "changed", "ineligible"})


class ReplayCrash(Exception):
    """Raised by a test's fault hook to stop the replayer at an exact point, as a crash would."""


class Records(Protocol):
    def approval(self, approval_id: str) -> ApprovalState | None: ...
    def proposal(self, proposal_id: str, version: int) -> Proposal | None: ...
    def claim(self, approval_id: str, executor: str, audit: AuditEvent) -> str: ...
    def outcomes(self, approval_id: str) -> dict[str, str]: ...
    def add_outcome(self, approval_id: str, event_id: str, outcome: str, audit: AuditEvent) -> bool: ...
    def audit(self, event: AuditEvent) -> None: ...


class Pipeline(Protocol):
    def reopen(self, event_ids: tuple[str, ...], digests: tuple[str, ...]) -> dict[str, str]: ...


class Ledger(Protocol):
    def credits(self, stay_ids: tuple[str, ...]) -> LedgerState: ...


@dataclass(frozen=True)
class Report:
    approval_id: str
    outcomes: dict[str, str]  # event ID -> reopened | already_posted | not_dead

    @property
    def reopened(self) -> int:
        return sum(outcome == "reopened" for outcome in self.outcomes.values())


def kill_switch_on(env: Mapping[str, str]) -> bool:
    return env.get(KILL_SWITCH_VARIABLE, "").strip().lower() in {"1", "true", "yes", "on"}


class Replayer:
    def __init__(
        self,
        records: Records,
        pipeline: Pipeline,
        ledger: Ledger,
        executor: str,
        kill_switch: Callable[[], bool] = lambda: False,
        fault: Callable[[str], None]
        | None = None,  # tests only: after_claim, before_reopen, after_reopen, mid_outcomes
    ) -> None:
        if not executor or len(executor) > 64:
            raise ValueError("executor is a name of 1 to 64 characters")
        self.records, self.pipeline, self.ledger, self.executor = records, pipeline, ledger, executor
        self.kill_switch, self.fault = kill_switch, fault

    def _fault(self, point: str) -> None:
        if self.fault is not None:
            self.fault(point)

    def execute(self, approval_id: str, resume: bool = False) -> Report:
        state = self.records.approval(approval_id)
        if state is None:
            self.records.audit(not_found("execute", "approval", approval_id, self.executor))
            raise NotFound(f"no approval {approval_id!r}")
        approval = state.approval
        proposal = self.records.proposal(approval.proposal_id, approval.version)
        if proposal is None:
            self.records.audit(not_found("execute", "proposal", approval.proposal_id, self.executor, approval.version))
            raise NotFound(f"approval {approval_id!r} names a proposal that isn't stored")

        def event(kind: str, detail: dict[str, Any]) -> AuditEvent:
            return AuditEvent(
                kind, proposal.run_id, self.executor, proposal.proposal_id, proposal.version, approval_id, detail
            )

        def refuse(refusal: Refusal) -> Refusal:
            detail = {"reason": refusal.code, **refusal.detail}
            self.records.audit(event("replay_refused", detail))
            return refusal

        try:
            if self.kill_switch():
                raise Refusal("kill_switch")
            policy.check_intact(proposal)
            policy.check_bound(proposal, approval.binding_hash)
            policy.check_diagnosis_recorded(proposal)
            policy.check_approver(proposal.requested_by, approval.approved_by)
            policy.check_current(state.superseded, state.live)
            policy.check_unused(state.claimed, resume)
            if not resume:
                # Read with the replayer's own ledger login, and compared with what the approval was given for.
                # Refusing here leaves the approval unspent. A resume is checked once, before the re-open, by
                # a rule that allows this replay's own credit.
                policy.check_ledger_unchanged(proposal, self.ledger.credits(proposal.stay_ids))
                size = {"events": len(proposal.message_set)}
                started = event("replay_started", size)
                claimed = self.records.claim(approval_id, self.executor, started)
                if claimed != "claimed":
                    raise Refusal({"taken": "already_executed"}.get(claimed, "expired"))
        except Refusal as refusal:
            raise refuse(refusal) from None
        self._fault("after_claim")

        done = self.records.outcomes(approval_id)
        left = [message for message in proposal.message_set if message["event_id"] not in done]
        results: dict[str, str] = {}
        if left:
            # The gap between the first ledger read and the re-open holds the claim and, on a busy day, time.
            # So the ledger is read again here, as the last thing before the one call that changes the pipeline.
            self._fault("before_reopen")
            try:
                policy.check_ledger_before_reopen(proposal, self.ledger.credits(proposal.stay_ids), resume)
            except Refusal as refusal:
                # The approval is spent: the claim stands, nothing was re-opened, and a resume is refused too.
                raise refuse(refusal) from None
            results = self.pipeline.reopen(
                tuple(str(message["event_id"]) for message in left), tuple(str(message["digest"]) for message in left)
            )
        self._fault("after_reopen")
        for position, (event_id, outcome) in enumerate(sorted(results.items())):
            if position == 1:
                self._fault("mid_outcomes")
            what = {"event_id": event_id, "outcome": outcome}
            recorded = event("replay_event", what)
            self.records.add_outcome(approval_id, event_id, outcome, recorded)
        outcomes = {**done, **results}
        blocked = sorted(event_id for event_id, outcome in outcomes.items() if outcome in BLOCKING)
        if blocked:
            # The database re-opened nothing: at least one event is no longer what was approved.
            raise refuse(Refusal("events_changed", events=len(blocked)))
        counts = {
            name: sum(outcome == name for outcome in outcomes.values()) for name in sorted(set(outcomes.values()))
        }
        self.records.audit(event("replay_finished", counts))
        return Report(approval_id, outcomes)
