"""Every rule of human-approved replay, as pure functions. A broken rule raises `Refusal` with a short code.

The rules, and which of the owner's conditions each one serves (2026-11-29):
- only what the stored run proposed, and only eligible events (the investigator proposes; code decides);
- the diagnosis and the replay target must agree (the S11 safeguard);
- the approver is a different person from the requester (the second safeguard);
- nothing may have changed between proposal, approval and execution (the binding), in the pipeline or in the
  ledger;
- a batch is bounded and an approval expires.
"""

from __future__ import annotations

import re
from typing import Any

from app.recovery.model import DLQ_REPLAY, LedgerState, Proposal, StoredRun, Target, ledger_key

MAX_BATCH = 50
DEFAULT_TTL_SECONDS = 900.0
MAX_TTL_SECONDS = 3600.0
REPLAYABLE_CLASS = "original_missing"  # a correction that arrived before its original (failure catalog, S11)
# Which diagnosis supports which action. A replay of dead-lettered corrections is the recovery for one root cause
# only; a run that didn't find it has no grounds to replay anything, whatever messages it names.
SUPPORTS = {DLQ_REPLAY: frozenset({"correction_before_original"})}
NO_ACTION_CAUSES = frozenset({"insufficient_evidence", "no_incident_alert_noise"})
_PRINCIPAL = re.compile(r"[a-z][a-z0-9._-]{1,31}")


class Refusal(Exception):
    """A rule said no. `code` is stored in the audit trail; `detail` holds counts and IDs, never free text."""

    def __init__(self, code: str, **detail: Any) -> None:
        super().__init__(code)
        self.code, self.detail = code, detail


class NotFound(Exception):
    """The request names a run, proposal or approval that isn't stored. It is audited with no run reference."""


def principal(name: str) -> str:
    """A person's local name, normalised, so `Ana` and ` ana ` are one person to the two-person rule."""
    cleaned = name.strip().lower() if isinstance(name, str) else ""
    if not _PRINCIPAL.fullmatch(cleaned):
        raise Refusal("bad_principal")
    return cleaned


def proposed_replay(run: StoredRun) -> tuple[str, ...]:
    """The event IDs the stored run's verified answer proposed to replay."""
    if run.answer is None:
        raise Refusal("run_has_no_answer")
    recovery = run.answer.get("recovery") or {}
    if recovery.get("code") != DLQ_REPLAY:
        raise Refusal("run_proposed_no_replay")
    return tuple(str(event_id) for event_id in recovery.get("replay_event_ids") or ())


def supporting_cause(run: StoredRun, action: str) -> str:
    """The S11 safeguard: the run's own diagnosis must be one that this action recovers from."""
    causes = [str(hypothesis.get("code")) for hypothesis in (run.answer or {}).get("hypotheses") or ()]
    supporting = [cause for cause in causes if cause in SUPPORTS.get(action, frozenset())]
    if not causes or causes[0] in NO_ACTION_CAUSES or not supporting:
        raise Refusal("diagnosis_disagrees", top=causes[0] if causes else "")
    return supporting[0]


def check_targets(wanted: tuple[str, ...], proposed: tuple[str, ...], found: list[Target]) -> None:
    """The events to replay are ones the run proposed, exist, and are each replayable right now."""
    if not wanted:
        raise Refusal("no_events")
    if len(wanted) > MAX_BATCH:
        raise Refusal("batch_too_large", events=len(wanted), limit=MAX_BATCH)
    if len(set(wanted)) != len(wanted):
        raise Refusal("duplicate_events")
    outside = sorted(set(wanted) - set(proposed))
    if outside:
        raise Refusal("outside_run_proposal", events=len(outside))
    by_id = {target.event_id: target for target in found}
    unknown = sorted(set(wanted) - set(by_id))
    if unknown:
        raise Refusal("unknown_event", events=len(unknown))
    for event_id in wanted:
        target = by_id[event_id]
        if target.already_posted:
            raise Refusal("already_posted", event_id=event_id)
        if target.status != "dead":
            raise Refusal("not_dead", event_id=event_id)
        if target.error_class != REPLAYABLE_CLASS:
            raise Refusal("ineligible_error_class", event_id=event_id)
        if not target.original_posted:
            raise Refusal("original_not_posted", event_id=event_id)


def check_approver(requested_by: str, approved_by: str) -> None:
    """The second safeguard: nobody approves their own request."""
    if principal(requested_by) == principal(approved_by):
        raise Refusal("self_approval")


def check_intact(proposal: Proposal) -> None:
    """The stored proposal still hashes to its stored binding: no field was edited after it was written."""
    if proposal.computed_hash() != proposal.binding_hash:
        raise Refusal("proposal_altered")


def check_unchanged(proposal: Proposal, now: tuple[dict[str, Any], ...]) -> None:
    """The events are, right now, exactly what the proposal bound: same events, same origin, same content."""
    if now != proposal.message_set:
        raise Refusal("changed_since_proposal")


def check_not_credited(messages: tuple[dict[str, Any], ...], ledger: LedgerState) -> None:
    """No event to replay has a credit in the ledger already, whatever the posting table says."""
    credited = {str(credit["idempotency_key"]) for credit in ledger}
    for message in messages:
        if ledger_key(message) in credited:
            raise Refusal("already_credited", event_id=str(message["event_id"]))


def check_ledger_unchanged(proposal: Proposal, now: LedgerState) -> None:
    """The ledger holds, right now, exactly the credits the proposal recorded for these stays (ADR-0028).

    Credits are never changed or removed, so a difference is a credit that was added since: somebody or something
    else has acted on one of these stays, and the approval was given for a state that no longer exists."""
    if now != proposal.ledger_state:
        raise Refusal("ledger_changed", credits_then=len(proposal.ledger_state), credits_now=len(now))


def check_ledger_before_reopen(proposal: Proposal, now: LedgerState, resumed: bool) -> None:
    """The last look at the ledger, after the claim and immediately before the re-open (ADR-0029).

    A first execution needs the ledger exactly as the proposal recorded it. A resumed one may also find credits
    for this proposal's own events, because the replay it is finishing may have posted them. Any other credit
    for these stays, and any recorded credit that is gone or different, refuses the re-open."""
    then = {str(credit["idempotency_key"]): credit for credit in proposal.ledger_state}
    own = {ledger_key(message) for message in proposal.message_set} if resumed else set()
    found = {str(credit["idempotency_key"]): credit for credit in now}
    kept = all(found.get(key) == credit for key, credit in then.items())
    foreign = sorted(key for key in found if key not in then and key not in own)
    if not kept or foreign:
        raise Refusal(
            "ledger_changed", credits_then=len(then), credits_now=len(found), at="before_reopen", resumed=resumed
        )


def check_bound(proposal: Proposal, approved_hash: str) -> None:
    """The approval is for exactly this proposal version and these events."""
    if approved_hash != proposal.binding_hash:
        raise Refusal("binding_mismatch")


def check_diagnosis_recorded(proposal: Proposal) -> None:
    if proposal.root_cause not in SUPPORTS.get(proposal.action, frozenset()):
        raise Refusal("diagnosis_disagrees", top=proposal.root_cause)


def check_current(superseded: bool, live: bool) -> None:
    """An approval counts only for the latest version of its proposal, and only until it expires."""
    if superseded:
        raise Refusal("superseded")
    if not live:
        raise Refusal("expired")


def check_unused(claimed: bool, resume: bool) -> None:
    """An approval is single use. Only an explicit resume may continue an execution that was started."""
    if claimed and not resume:
        raise Refusal("already_executed")
    if resume and not claimed:
        raise Refusal("nothing_to_resume")


def check_ttl(ttl_seconds: float) -> None:
    if not 0 < ttl_seconds <= MAX_TTL_SECONDS:
        raise Refusal("bad_ttl")
