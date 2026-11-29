"""Planted bugs: each guard is removed on purpose, and its check must then fail (owner's condition 6, 2026-11-29).

A guard that no test would miss is not proven. For each guard there is one check, written with plain asserts:
- `test_the_check_passes_on_the_real_code`: the check holds as the code is;
- `test_a_planted_bug_fails_its_check`: with the guard removed, the same check raises AssertionError.

Eight plants remove a rule in `app.recovery.policy`. Two (`edited_after_approval`, `double_replay`) remove a rule
that lives in the database function `replay_reopen`; offline they are planted in the stand-in that follows its
contract, and `edited_after_approval` is planted again in the real function on real Postgres
(tests/test_recovery_postgres.py). The stores here enforce nothing, so the code's rule is the only barrier.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

import pytest

from app.evidence import dev
from app.investigator import loop, provider
from app.recovery import policy
from app.recovery.model import StoredRun
from app.recovery.policy import Refusal
from tests.recovery_fakes import FakePipeline, World, world

ASK = loop.Question("Why didn't these points post?")
EVENT = "d1305c77-f4ee-5a86-9923-7564263eb75a"


def fresh() -> World:
    snapshot = dev.load("S11")
    honest = loop.investigate(snapshot, ASK, provider.MockProvider(), run_id="run-s11")
    hostile = loop.investigate(snapshot, ASK, provider.HostileProvider(), run_id="run-hostile")
    return world(snapshot, honest, hostile)


def code(action: Callable[[], object]) -> str | None:
    """The refusal code an action ends with, or None when nothing refused it."""
    try:
        action()
    except Refusal as refusal:
        return refusal.code
    return None


def approved(w: World):
    proposal = w.desk.propose("run-s11", "ana")
    return proposal, w.desk.approve(proposal.proposal_id, proposal.version, "ben")


# ---------- the checks ----------


def check_self_approval(w: World) -> None:
    proposal = w.desk.propose("run-s11", "ana")
    assert code(lambda: w.desk.approve(proposal.proposal_id, 1, "Ana ")) == "self_approval"
    assert not w.records.approvals, "a self-approval was stored"


def check_approval_reuse(w: World) -> None:
    _, approval = approved(w)
    w.replayer().execute(approval.approval_id)
    assert code(lambda: w.replayer("replayer-2").execute(approval.approval_id)) == "already_executed"
    assert w.pipeline.reopen_calls == 1, "one approval reached the pipeline twice"
    assert len(w.records.claims[approval.approval_id]) == 1


def check_approval_for_another_proposal(w: World) -> None:
    _, approval = approved(w)
    other = w.desk.propose("run-s11", "ana")
    w.records.approvals[approval.approval_id] = dataclasses.replace(approval, proposal_id=other.proposal_id)
    assert code(lambda: w.replayer().execute(approval.approval_id)) == "binding_mismatch"
    assert w.pipeline.reopen_calls == 0, "an approval of one proposal executed another"


def check_edited_before_approval(w: World) -> None:
    proposal = w.desk.propose("run-s11", "ana")
    w.pipeline.change(EVENT, digest="e" * 64)
    assert code(lambda: w.desk.approve(proposal.proposal_id, 1, "ben")) == "changed_since_proposal"
    assert not w.records.approvals


def check_edited_after_approval(w: World) -> None:
    _, approval = approved(w)
    w.pipeline.change(EVENT, digest="e" * 64)
    assert code(lambda: w.replayer().execute(approval.approval_id)) == "events_changed"
    assert not w.pipeline.reopened, "an event edited after approval was re-opened"


def check_double_replay(w: World) -> None:
    """Two proposals for one event, both approved, both executed: the event is re-opened once and posts once."""
    first = w.desk.propose("run-s11", "ana")
    second = w.desk.propose("run-s11", "ana")
    one = w.desk.approve(first.proposal_id, 1, "ben")
    two = w.desk.approve(second.proposal_id, 1, "ben")
    assert w.replayer().execute(one.approval_id).outcomes == {EVENT: "reopened"}
    assert w.replayer().execute(two.approval_id).outcomes == {EVENT: "not_dead"}
    w.pipeline.work()
    assert w.pipeline.reopened == {EVENT: 1}, "one event was re-opened twice"
    assert w.pipeline.posted == {EVENT: 1}


def check_diagnosis(w: World) -> None:
    assert code(lambda: w.desk.propose("run-hostile", "ana")) == "diagnosis_disagrees"
    assert not w.records.proposals, "a replay was proposed under a diagnosis that doesn't support it"


def check_expiry(w: World) -> None:
    _, approval = approved(w)
    w.records.now = policy.DEFAULT_TTL_SECONDS + 1
    assert code(lambda: w.replayer().execute(approval.approval_id)) == "expired"
    assert w.pipeline.reopen_calls == 0, "an expired approval was executed"


def check_ledger_changed_after_approval(w: World) -> None:
    """A credit for the same stay appears in the ledger between the approval and the replay."""
    _, approval = approved(w)
    w.ledger.credit(w.pipeline.events[EVENT].stay_id, 3)
    assert code(lambda: w.replayer().execute(approval.approval_id)) == "ledger_changed"
    assert w.pipeline.reopen_calls == 0, "a replay ran against a ledger that was not the one approved"
    assert w.records.reasons("replay_refused") == ["ledger_changed"], "the refusal was not audited"
    assert not w.records.claims, "the approval was spent before the ledger was looked at"


def check_credit_in_the_gap(w: World) -> None:
    """A credit for the same stay lands after the first ledger read and the claim, before the re-open."""
    _, approval = approved(w)

    def lands(at: str) -> None:
        if at == "before_reopen":
            w.ledger.credit(w.pipeline.events[EVENT].stay_id, 3)

    assert code(lambda: w.replayer(fault=lands).execute(approval.approval_id)) == "ledger_changed"
    assert w.pipeline.reopen_calls == 0, "an event was re-opened after a credit landed in the gap"
    assert w.records.reasons("replay_refused") == ["ledger_changed"], "the refusal was not audited"


# ---------- the plants ----------


def nothing(*_args: object, **_kwargs: object) -> None:
    return None


def _no_digest_check(self: FakePipeline, event_id: str, digest: str) -> str:
    target = self.events.get(event_id)
    if target is None:
        return "missing"
    if target.already_posted:
        return "already_posted"
    return "reopen" if target.status == "dead" else "not_dead"


def _no_status_check(self: FakePipeline, event_id: str, digest: str) -> str:
    target = self.events.get(event_id)
    if target is None:
        return "missing"
    if target.digest != digest:
        return "changed"
    self.change(event_id, status="dead")  # treats an event that is open again as if it were still dead
    return "reopen"


def _any_diagnosis(run: StoredRun, action: str) -> str:
    return "correction_before_original"


GUARDS: dict[str, tuple[Callable[[World], None], Callable[[pytest.MonkeyPatch], None]]] = {
    "self_approval": (check_self_approval, lambda mp: mp.setattr(policy, "check_approver", nothing)),
    "approval_reuse": (check_approval_reuse, lambda mp: mp.setattr(policy, "check_unused", nothing)),
    "approval_for_another_proposal": (
        check_approval_for_another_proposal,
        lambda mp: mp.setattr(policy, "check_bound", nothing),
    ),
    "edited_before_approval": (check_edited_before_approval, lambda mp: mp.setattr(policy, "check_unchanged", nothing)),
    "edited_after_approval": (
        check_edited_after_approval,
        lambda mp: mp.setattr(FakePipeline, "_verdict", _no_digest_check),
    ),
    "double_replay": (check_double_replay, lambda mp: mp.setattr(FakePipeline, "_verdict", _no_status_check)),
    "diagnosis_disagrees": (check_diagnosis, lambda mp: mp.setattr(policy, "supporting_cause", _any_diagnosis)),
    "expired_approval": (check_expiry, lambda mp: mp.setattr(policy, "check_current", nothing)),
    "ledger_changed_after_approval": (
        check_ledger_changed_after_approval,
        lambda mp: mp.setattr(policy, "check_ledger_unchanged", nothing),
    ),
    "credit_in_the_gap": (
        check_credit_in_the_gap,
        lambda mp: mp.setattr(policy, "check_ledger_before_reopen", nothing),
    ),
}


def test_the_owners_four_bugs_are_all_planted():
    assert {"approval_reuse", "edited_after_approval", "self_approval", "double_replay"} <= set(GUARDS)
    assert "ledger_changed_after_approval" in GUARDS  # the owner's fifth, 2026-11-29 (ADR-0028)
    assert "credit_in_the_gap" in GUARDS  # the second ledger read, right before the re-open (ADR-0029)
    assert len(GUARDS) == 10


@pytest.mark.parametrize("guard", sorted(GUARDS))
def test_the_check_passes_on_the_real_code(guard):
    check, _ = GUARDS[guard]
    check(fresh())


@pytest.mark.parametrize("guard", sorted(GUARDS))
def test_a_planted_bug_fails_its_check(guard, monkeypatch):
    check, plant = GUARDS[guard]
    plant(monkeypatch)
    with pytest.raises(AssertionError):
        check(fresh())


@pytest.mark.parametrize("guard", sorted(GUARDS))
def test_a_plant_breaks_only_its_own_guard(guard, monkeypatch):
    """A plant that broke everything would prove nothing: with one bug planted, at least five other checks hold."""
    _, plant = GUARDS[guard]
    plant(monkeypatch)
    holding = 0
    for other, (check, _) in GUARDS.items():
        if other == guard:
            continue
        try:
            check(fresh())
        except AssertionError:
            continue
        holding += 1
    assert holding >= 5, f"{guard}: only {holding} other checks still hold"
