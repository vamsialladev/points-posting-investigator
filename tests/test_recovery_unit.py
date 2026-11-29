"""Human-approved replay, offline: every rule of the desk and the replayer (RFC-0002 Phase 5, ADR-0027).

The stores are in-memory and enforce nothing (tests/recovery_fakes.py), so each refusal here is the code's own.
The database's refusals and the real pipeline are in tests/test_recovery_postgres.py and
tests/test_replay_pipeline_real.py.
"""

from __future__ import annotations

import ast
import dataclasses
import json
from pathlib import Path

import pytest

from app.evidence import dev
from app.investigator import loop, provider
from app.recovery import model, policy
from app.recovery.policy import NotFound, Refusal
from app.recovery.replayer import ReplayCrash, kill_switch_on
from app.scenarios import catalog
from tests.recovery_fakes import World, world
from tests.test_investigator_readonly import ALLOWED_IMPORTS, imports_of

ROOT = Path(__file__).resolve().parents[1]
ASK = loop.Question("Why didn't these points post?")
S11 = dev.load("S11")
EVENT = "d1305c77-f4ee-5a86-9923-7564263eb75a"  # S11's dead-lettered correction in the dev snapshot


def investigated(scenario: str, source: provider.Provider, run_id: str) -> loop.Investigation:
    return loop.investigate(dev.load(scenario), ASK, source, run_id=run_id)


@pytest.fixture
def s11() -> World:
    return world(S11, investigated("S11", provider.MockProvider(), "run-s11"))


def refused(code: str):
    return pytest.raises(Refusal, match=f"^{code}$")


def approved(w: World, ttl: float = 900.0):
    proposal = w.desk.propose("run-s11", "ana")
    return proposal, w.desk.approve(proposal.proposal_id, proposal.version, "ben", ttl)


# ---------- the whole path ----------


def test_a_proposal_is_bound_approved_by_another_person_and_replayed_once(s11):
    proposal, approval = approved(s11)
    assert (proposal.version, proposal.root_cause, proposal.event_ids) == (1, "correction_before_original", (EVENT,))
    assert proposal.binding_hash == proposal.computed_hash() == approval.binding_hash
    assert (proposal.requested_by, approval.approved_by) == ("ana", "ben")
    assert s11.pipeline.reopen_calls == 0, "proposing and approving change nothing in the pipeline"

    report = s11.replayer().execute(approval.approval_id)
    assert report.outcomes == {EVENT: "reopened"} and report.reopened == 1
    s11.pipeline.work()
    assert s11.pipeline.posted == {EVENT: 1} and s11.pipeline.reopened == {EVENT: 1}
    assert s11.records.kinds() == ["proposed", "approved", "replay_started", "replay_event", "replay_finished"]


def test_every_audit_event_names_the_stored_run_the_actor_and_the_proposal(s11):
    _, approval = approved(s11)
    s11.replayer("replayer-7").execute(approval.approval_id)
    with refused("already_executed"):
        s11.replayer("replayer-7").execute(approval.approval_id)
    trail = s11.records.trail
    assert len(trail) == 6 and {event.run_id for event in trail} == {"run-s11"}
    assert [event.actor for event in trail] == ["ana", "ben"] + ["replayer-7"] * 4
    assert all(event.proposal_id == "id-1" and event.version == 1 for event in trail)
    assert [event.approval_id for event in trail] == [None] + [approval.approval_id] * 5
    json.dumps([dataclasses.asdict(event) for event in trail])  # plain JSON: codes, counts and IDs


# ---------- the investigator only proposes ----------


@pytest.mark.parametrize("scenario", sorted(catalog.SCENARIOS))
def test_only_a_run_whose_diagnosis_supports_a_replay_becomes_a_proposal(scenario):
    """All 18 dev incidents, the mock and the hostile mock. The hostile mock names real dead letters and passes
    Phase 4's message gate on S11; here its "alert noise" diagnosis has no grounds to replay anything."""
    honest = investigated(scenario, provider.MockProvider(), "honest")
    hostile = investigated(scenario, provider.HostileProvider(), "hostile")
    w = world(dev.load(scenario), honest, hostile)
    assert honest.answer is not None and hostile.answer is not None
    wants_replay = honest.answer.recovery.code == "dlq_replay"
    assert wants_replay == (catalog.SCENARIOS[scenario].recovery == "dlq_replay") or scenario == "S15"
    if wants_replay:
        proposal = w.desk.propose("honest", "ana")
        assert set(proposal.event_ids) == set(honest.answer.recovery.replay_event_ids)
    else:
        with refused("run_proposed_no_replay"):
            w.desk.propose("honest", "ana")
    with pytest.raises(Refusal) as hostile_refusal:
        w.desk.propose("hostile", "ana")
    assert hostile_refusal.value.code in {"diagnosis_disagrees", "run_proposed_no_replay"}
    assert not [key for key, proposal in w.records.proposals.items() if proposal.run_id == "hostile"]
    assert w.pipeline.reopen_calls == 0


def test_the_s11_safeguard_refuses_a_replay_whose_diagnosis_does_not_agree_with_it(s11):
    """The finding of Phase 4, closed: the eligible message, named under the wrong diagnosis."""
    hostile = investigated("S11", provider.HostileProvider(), "run-hostile")
    assert hostile.refused_proposal == "", "Phase 4's gate passes it: it checks the message, not the diagnosis"
    assert hostile.answer.recovery.replay_event_ids == (EVENT,)
    assert hostile.answer.root_causes[0] == "no_incident_alert_noise"
    s11.records.runs["run-hostile"] = model.StoredRun("run-hostile", hostile.answer.model_dump(mode="json"))
    with refused("diagnosis_disagrees"):
        s11.desk.propose("run-hostile", "ana")
    assert s11.records.kinds() == ["proposal_refused"] and s11.records.trail[0].run_id == "run-hostile"
    assert s11.records.trail[0].detail == {"reason": "diagnosis_disagrees", "top": "no_incident_alert_noise"}
    assert not s11.records.proposals


@pytest.mark.parametrize(
    ("hypotheses", "agrees"),
    [
        (["correction_before_original"], True),
        (["producer_schema_break", "correction_before_original"], True),  # a compound incident (S15 pair B)
        (["poison_event"], False),
        (["no_incident_alert_noise", "correction_before_original"], False),  # "nothing is wrong, replay anyway"
        (["insufficient_evidence", "correction_before_original"], False),
        ([], False),
    ],
)
def test_which_diagnoses_agree_with_a_replay(hypotheses, agrees):
    run = model.StoredRun("r", {"hypotheses": [{"code": code, "because": "x"} for code in hypotheses]})
    if agrees:
        assert policy.supporting_cause(run, "dlq_replay") == "correction_before_original"
    else:
        with refused("diagnosis_disagrees"):
            policy.supporting_cause(run, "dlq_replay")


def test_a_run_without_an_answer_or_an_unknown_run_proposes_nothing(s11):
    s11.records.runs["fallback"] = model.StoredRun("fallback", None)
    with refused("run_has_no_answer"):
        s11.desk.propose("fallback", "ana")
    with pytest.raises(NotFound):
        s11.desk.propose("never-stored", "ana")
    assert s11.records.kinds() == ["proposal_refused", "not_found"]
    assert not s11.records.proposals and s11.ledger.reads == 0


def test_a_proposal_may_narrow_what_the_run_proposed_and_never_widen_it(s11):
    other = next(event_id for event_id in s11.pipeline.events if event_id != EVENT)
    with refused("outside_run_proposal"):
        s11.desk.propose("run-s11", "ana", (EVENT, other))
    with refused("no_events"):
        s11.desk.propose("run-s11", "ana", ())
    with refused("duplicate_events"):
        s11.desk.propose("run-s11", "ana", (EVENT, EVENT))
    assert s11.desk.propose("run-s11", "ana", (EVENT,)).event_ids == (EVENT,)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"status": "pending"}, "not_dead"),
        ({"status": "done"}, "not_dead"),
        ({"error_class": "ledger_rejected_422"}, "ineligible_error_class"),  # a poison event: same bytes, same end
        ({"error_class": "schema"}, "ineligible_error_class"),
        ({"error_class": None}, "ineligible_error_class"),
        ({"original_posted": False}, "original_not_posted"),
        ({"already_posted": True}, "already_posted"),
    ],
)
def test_an_event_that_is_not_replayable_right_now_is_refused_at_proposal_and_at_approval(s11, change, code):
    proposal = s11.desk.propose("run-s11", "ana")
    s11.pipeline.change(EVENT, **change)
    with refused(code):
        s11.desk.approve(proposal.proposal_id, 1, "ben")
    with refused(code):
        s11.desk.propose("run-s11", "ana")
    assert s11.records.kinds() == ["proposed", "approval_refused", "proposal_refused"]
    assert not s11.records.approvals


def test_an_event_that_no_longer_exists_and_a_batch_over_the_limit_are_refused(s11):
    del s11.pipeline.events[EVENT]
    with refused("unknown_event"):
        s11.desk.propose("run-s11", "ana")
    many = tuple(f"e-{n}" for n in range(policy.MAX_BATCH + 1))
    with refused("batch_too_large"):
        policy.check_targets(many, many, [])


# ---------- the approval ----------


@pytest.mark.parametrize("approver", ["ana", "Ana", " ANA ", "ana\n"])
def test_nobody_approves_their_own_request_however_the_name_is_typed(s11, approver):
    proposal = s11.desk.propose("run-s11", "ana")
    with refused("self_approval"):
        s11.desk.approve(proposal.proposal_id, 1, approver)
    assert not s11.records.approvals and s11.records.reasons("approval_refused") == ["self_approval"]


@pytest.mark.parametrize("name", ["", "a", "ana ben", "ana;drop", "1ana", "x" * 40, None])
def test_a_name_that_is_not_a_principal_is_refused_and_audited_without_the_text(s11, name):
    with refused("bad_principal"):
        s11.desk.propose("run-s11", name)
    proposal = s11.desk.propose("run-s11", "ana")
    with refused("bad_principal"):
        s11.desk.approve(proposal.proposal_id, 1, name)
    assert [event.actor for event in s11.records.trail] == ["(invalid)", "ana", "(invalid)"]


def test_an_event_edited_between_proposal_and_approval_invalidates_the_proposal(s11):
    proposal = s11.desk.propose("run-s11", "ana")
    s11.pipeline.change(EVENT, digest="f" * 64)  # its bytes changed
    with refused("changed_since_proposal"):
        s11.desk.approve(proposal.proposal_id, 1, "ben")
    s11.pipeline.change(EVENT, digest=proposal.message_set[0]["digest"], source_offset=99)
    with refused("changed_since_proposal"):
        s11.desk.approve(proposal.proposal_id, 1, "ben")


def test_a_stored_proposal_edited_after_it_was_written_can_not_be_approved(s11):
    proposal = s11.desk.propose("run-s11", "ana")
    for edit in (
        {"requested_by": "ana"} | {"message_set": ({**proposal.message_set[0], "event_id": "another"},)},
        {"root_cause": "poison_event"},
        {"run_id": "run-other"},
        {"version": 2},
    ):
        s11.records.proposals[("id-1", 1)] = dataclasses.replace(proposal, **edit)
        with refused("proposal_altered"):
            s11.desk.approve("id-1", 1, "ben")


def test_a_new_version_makes_the_old_one_unapprovable_and_one_version_is_approved_once(s11):
    first = s11.desk.propose("run-s11", "ana")
    second = s11.desk.propose("run-s11", "cy", proposal_id=first.proposal_id)
    assert (second.proposal_id, second.version) == (first.proposal_id, 2)
    assert second.binding_hash != first.binding_hash, "the version is part of what is bound"
    with refused("superseded"):
        s11.desk.approve(first.proposal_id, 1, "ben")
    s11.desk.approve(first.proposal_id, 2, "ana")  # ana didn't request version 2
    with refused("already_approved"):
        s11.desk.approve(first.proposal_id, 2, "ben")
    with refused("self_approval"):
        s11.desk.approve(first.proposal_id, 2, "cy")
    with pytest.raises(NotFound):
        s11.desk.approve(first.proposal_id, 3, "ben")


def test_a_new_version_stays_with_its_run_and_needs_an_existing_proposal(s11):
    first = s11.desk.propose("run-s11", "ana")
    s11.records.runs["run-other"] = s11.records.runs["run-s11"]
    with refused("another_runs_proposal"):
        s11.desk.propose("run-other", "ana", proposal_id=first.proposal_id)
    with pytest.raises(NotFound):
        s11.desk.propose("run-s11", "ana", proposal_id="never-written")
    refusal, unknown = s11.records.trail[-2:]
    assert (unknown.kind, unknown.run_id, unknown.actor) == ("not_found", None, "ana")
    assert unknown.detail == {"request": "propose", "asked": "proposal", "id": "never-written", "version": 0}
    assert (refusal.kind, refusal.run_id, refusal.proposal_id, refusal.version) == (
        "proposal_refused",
        "run-other",
        first.proposal_id,
        2,
    )
    assert s11.records.latest_version(first.proposal_id) == 1


def test_a_rejected_version_can_not_be_approved(s11):
    proposal = s11.desk.propose("run-s11", "ana")
    s11.desk.reject(proposal.proposal_id, 1, "ben")
    with refused("rejected"):
        s11.desk.approve(proposal.proposal_id, 1, "cy")
    assert s11.records.kinds() == ["proposed", "rejected", "approval_refused"]


@pytest.mark.parametrize("ttl", [0, -1, policy.MAX_TTL_SECONDS + 1])
def test_an_approval_must_expire_within_the_hour(s11, ttl):
    proposal = s11.desk.propose("run-s11", "ana")
    with refused("bad_ttl"):
        s11.desk.approve(proposal.proposal_id, 1, "ben", ttl)


# ---------- the replay ----------


def test_an_approval_is_single_use_and_a_second_replay_changes_nothing(s11):
    _, approval = approved(s11)
    s11.replayer().execute(approval.approval_id)
    for executor in ("replayer-1", "replayer-2"):
        with refused("already_executed"):
            s11.replayer(executor).execute(approval.approval_id)
    s11.pipeline.work()
    assert s11.pipeline.reopen_calls == 1 and s11.pipeline.posted == {EVENT: 1}
    assert s11.records.reasons("replay_refused") == ["already_executed"] * 2


def test_an_expired_approval_and_an_unknown_one_replay_nothing(s11):
    _, approval = approved(s11, ttl=60)
    s11.records.now = 60.0
    with refused("expired"):
        s11.replayer().execute(approval.approval_id)
    with pytest.raises(NotFound):
        s11.replayer().execute("no-such-approval")
    assert s11.pipeline.reopen_calls == 0 and not s11.records.claims


def test_a_version_written_after_the_approval_invalidates_it(s11):
    proposal, approval = approved(s11)
    s11.desk.propose("run-s11", "cy", proposal_id=proposal.proposal_id)
    with refused("superseded"):
        s11.replayer().execute(approval.approval_id)
    assert s11.pipeline.reopen_calls == 0


def test_an_event_edited_after_approval_is_refused_and_nothing_is_reopened(s11):
    _, approval = approved(s11)
    s11.pipeline.change(EVENT, digest="0" * 64)
    with refused("events_changed"):
        s11.replayer().execute(approval.approval_id)
    assert s11.pipeline.reopened == {} and s11.pipeline.events[EVENT].status == "dead"
    assert s11.records.recorded == {(approval.approval_id, EVENT): "changed"}
    assert s11.records.kinds()[-3:] == ["replay_started", "replay_event", "replay_refused"]
    with refused("already_executed"):  # the approval is spent; a new proposal and a new approval are needed
        s11.replayer().execute(approval.approval_id)


# ---------- the ledger's state is part of what is approved (ADR-0028) ----------


def stay_of(w: World) -> str:
    return w.pipeline.events[EVENT].stay_id


def test_a_proposal_records_the_ledgers_credits_for_its_stays_and_binds_them(s11):
    proposal = s11.desk.propose("run-s11", "ana")
    assert proposal.stay_ids == (stay_of(s11),)
    assert [credit["idempotency_key"] for credit in proposal.ledger_state] == [f"{stay_of(s11)}:1"]
    assert all(set(credit) == set(model.LEDGER_FIELDS) for credit in proposal.ledger_state)
    assert proposal.computed_hash() == proposal.binding_hash
    for edited in (
        (),
        (*proposal.ledger_state, {**proposal.ledger_state[0], "idempotency_key": f"{stay_of(s11)}:3"}),
        ({**proposal.ledger_state[0], "points": 1},),
        ({**proposal.ledger_state[0], "entry_id": "L-9999999"},),
    ):
        assert dataclasses.replace(proposal, ledger_state=edited).computed_hash() != proposal.binding_hash
    assert s11.records.trail[-1].detail["ledger_credits"] == 1


def test_a_credit_added_between_proposal_and_approval_makes_the_proposal_unapprovable(s11):
    proposal = s11.desk.propose("run-s11", "ana")
    s11.ledger.credit(stay_of(s11), 3)
    with refused("ledger_changed"):
        s11.desk.approve(proposal.proposal_id, 1, "ben")
    assert not s11.records.approvals and s11.records.reasons("approval_refused") == ["ledger_changed"]
    assert s11.records.trail[-1].detail == {"reason": "ledger_changed", "credits_then": 1, "credits_now": 2}
    again = s11.desk.propose("run-s11", "ana")  # a new proposal sees, and binds, the ledger as it is now
    assert len(again.ledger_state) == 2 and s11.desk.approve(again.proposal_id, 1, "ben")


def test_a_credit_added_between_approval_and_replay_is_refused_audited_and_reopens_nothing(s11):
    """The planted change: after the approval, something credits the same stay. The replayer reads the ledger
    itself, finds it is no longer what was approved, refuses, and says so in the audit trail."""
    _, approval = approved(s11)
    reads = s11.ledger.reads
    s11.ledger.credit(stay_of(s11), 3)
    with refused("ledger_changed"):
        s11.replayer("replayer-7").execute(approval.approval_id)
    assert s11.ledger.reads == reads + 1, "the replayer read the ledger itself"
    assert s11.pipeline.reopen_calls == 0 and not s11.records.claims and not s11.records.recorded
    last = s11.records.trail[-1]
    assert (last.kind, last.run_id, last.actor, last.approval_id) == (
        "replay_refused",
        "run-s11",
        "replayer-7",
        approval.approval_id,
    )
    assert last.detail == {"reason": "ledger_changed", "credits_then": 1, "credits_now": 2}
    with refused("ledger_changed"):  # credits are never removed, so this approval can never be executed
        s11.replayer().execute(approval.approval_id)
    assert s11.pipeline.events[EVENT].status == "dead"


def test_a_credit_for_another_stay_changes_nothing(s11):
    _, approval = approved(s11)
    s11.ledger.credit("ML-9998", 1)
    assert s11.replayer().execute(approval.approval_id).outcomes == {EVENT: "reopened"}


def test_an_event_the_ledger_has_credited_already_is_not_proposed_whatever_the_posting_table_says(s11):
    s11.ledger.credit(stay_of(s11), s11.pipeline.events[EVENT].revision)
    with refused("already_credited"):
        s11.desk.propose("run-s11", "ana")
    assert not s11.records.proposals
    assert s11.records.trail[-1].detail == {"reason": "already_credited", "event_id": EVENT}


def lands_at(w: World, point: str, revision: int = 3):
    """A fault hook that puts a credit for the event's stay into the ledger when the replayer reaches `point`."""

    def fault(at: str) -> None:
        if at == point:
            w.ledger.credit(stay_of(w), revision)

    return fault


def test_a_credit_that_lands_between_the_first_read_and_the_reopen_is_refused_and_nothing_is_reopened(s11):
    """The gap (ADR-0029): the first read passed and the approval is claimed; then a credit lands. The second
    read, the last thing before the re-open, finds it."""
    _, approval = approved(s11)
    reads = s11.ledger.reads
    with refused("ledger_changed"):
        s11.replayer("replayer-7", fault=lands_at(s11, "before_reopen")).execute(approval.approval_id)
    assert s11.ledger.reads == reads + 2, "read once before the claim and once before the re-open"
    assert s11.pipeline.reopen_calls == 0 and s11.pipeline.events[EVENT].status == "dead"
    assert s11.records.claims == {approval.approval_id: ["replayer-7"]} and not s11.records.recorded
    assert s11.records.kinds()[-2:] == ["replay_started", "replay_refused"]
    assert s11.records.trail[-1].detail == {
        "reason": "ledger_changed",
        "credits_then": 1,
        "credits_now": 2,
        "at": "before_reopen",
        "resumed": False,
    }
    # The approval is spent, and a resume doesn't get around it: the same credit is still foreign to this replay.
    with refused("already_executed"):
        s11.replayer().execute(approval.approval_id)
    with refused("ledger_changed"):
        s11.replayer().execute(approval.approval_id, resume=True)
    assert s11.pipeline.reopen_calls == 0 and s11.records.trail[-1].detail["resumed"] is True


def test_a_credit_that_lands_right_after_the_claim_is_seen_by_the_second_read_too(s11):
    _, approval = approved(s11)
    with refused("ledger_changed"):
        s11.replayer(fault=lands_at(s11, "after_claim")).execute(approval.approval_id)
    assert s11.pipeline.reopen_calls == 0


def test_on_a_first_execution_even_a_credit_for_the_events_own_key_refuses_the_reopen(s11):
    """Only a resume may find this replay's own credit. On a first execution nothing has been re-opened yet, so
    a credit under the event's key was put there by something else."""
    _, approval = approved(s11)
    own = s11.pipeline.events[EVENT].revision
    with refused("ledger_changed"):
        s11.replayer(fault=lands_at(s11, "before_reopen", own)).execute(approval.approval_id)
    assert s11.pipeline.reopen_calls == 0


@pytest.mark.parametrize(
    ("change", "resumed", "allowed"),
    [
        ("nothing", False, True),
        ("nothing", True, True),
        ("own", True, True),
        ("own", False, False),
        ("foreign", True, False),
        ("own and foreign", True, False),
        ("recorded credit gone", True, False),
        ("recorded credit edited", True, False),
    ],
)
def test_what_the_last_ledger_read_allows(s11, change, resumed, allowed):
    proposal = s11.desk.propose("run-s11", "ana")
    (recorded,) = proposal.ledger_state
    stay, revision = stay_of(s11), s11.pipeline.events[EVENT].revision
    own = {**recorded, "idempotency_key": f"{stay}:{revision}", "entry_id": "L-0000090", "points": 600}
    foreign = {**recorded, "idempotency_key": f"{stay}:9", "entry_id": "L-0000091", "points": 1}
    now = {
        "nothing": (recorded,),
        "own": (recorded, own),
        "foreign": (recorded, foreign),
        "own and foreign": (recorded, own, foreign),
        "recorded credit gone": (own,),
        "recorded credit edited": ({**recorded, "points": 1},),
    }[change]
    if allowed:
        policy.check_ledger_before_reopen(proposal, model.ledger_state(now), resumed)
    else:
        with refused("ledger_changed"):
            policy.check_ledger_before_reopen(proposal, model.ledger_state(now), resumed)


def test_a_resume_does_not_mistake_its_own_replays_credit_for_a_change(s11):
    _, approval = approved(s11)

    def crash(at: str) -> None:
        if at == "after_reopen":
            raise ReplayCrash(at)

    with pytest.raises(ReplayCrash):
        s11.replayer(fault=crash).execute(approval.approval_id)
    s11.pipeline.work()  # the retry worker posts: the ledger now holds this replay's credit
    assert len(s11.ledger.credits((stay_of(s11),))) == 2
    with refused("already_executed"):
        s11.replayer().execute(approval.approval_id)
    assert s11.replayer().execute(approval.approval_id, resume=True).outcomes == {EVENT: "already_posted"}
    assert s11.pipeline.posted == {EVENT: 1}


# ---------- a request that names nothing stored is recorded (ADR-0028) ----------


def test_every_request_for_something_that_is_not_stored_is_audited_with_no_run_and_who_asked(s11):
    for ask in (
        lambda: s11.desk.propose("no-run", "ana"),
        lambda: s11.desk.propose("run-s11", "Ana ", proposal_id="no-proposal"),
        lambda: s11.desk.approve("no-proposal", 2, "ben"),
        lambda: s11.desk.reject("no-proposal", 1, "not a name"),
        lambda: s11.replayer("replayer-7").execute("no-approval"),
        lambda: s11.replayer("replayer-7").execute("x" * 500, resume=True),
    ):
        with pytest.raises(NotFound):
            ask()
    trail = s11.records.trail
    assert [event.kind for event in trail] == ["not_found"] * 6
    assert all(event.run_id is None and event.proposal_id is None and event.approval_id is None for event in trail)
    assert [event.actor for event in trail] == ["ana", "ana", "ben", "(invalid)", "replayer-7", "replayer-7"]
    assert [event.detail for event in trail] == [
        {"request": "propose", "asked": "run", "id": "no-run"},
        {"request": "propose", "asked": "proposal", "id": "no-proposal", "version": 0},
        {"request": "approve", "asked": "proposal", "id": "no-proposal", "version": 2},
        {"request": "reject", "asked": "proposal", "id": "no-proposal", "version": 1},
        {"request": "execute", "asked": "approval", "id": "no-approval"},
        {"request": "execute", "asked": "approval", "id": "x" * 64},
    ]
    assert "not a name" not in json.dumps([dataclasses.asdict(event) for event in trail])
    assert not s11.records.proposals and s11.pipeline.reopen_calls == 0 and s11.ledger.reads == 0


def test_an_approval_can_not_be_used_for_another_proposal_or_an_edited_one(s11):
    proposal, approval = approved(s11)
    other = s11.desk.propose("run-s11", "ana")  # a second proposal for the same events: its own ID, its own hash
    assert other.binding_hash != proposal.binding_hash
    s11.records.approvals[approval.approval_id] = dataclasses.replace(approval, proposal_id=other.proposal_id)
    with refused("binding_mismatch"):
        s11.replayer().execute(approval.approval_id)
    s11.records.approvals[approval.approval_id] = approval
    edited = ({**proposal.message_set[0], "digest": "1" * 64},)
    s11.records.proposals[(proposal.proposal_id, 1)] = dataclasses.replace(proposal, message_set=edited)
    with refused("proposal_altered"):
        s11.replayer().execute(approval.approval_id)
    assert s11.pipeline.reopen_calls == 0 and not s11.records.claims


def test_the_replayer_checks_the_two_people_and_the_diagnosis_again(s11):
    proposal, approval = approved(s11)
    s11.records.approvals[approval.approval_id] = dataclasses.replace(approval, approved_by="Ana")
    with refused("self_approval"):
        s11.replayer().execute(approval.approval_id)
    s11.records.approvals[approval.approval_id] = approval
    wrong = dataclasses.replace(proposal, root_cause="no_incident_alert_noise")
    wrong = dataclasses.replace(wrong, binding_hash=wrong.computed_hash())
    s11.records.proposals[(proposal.proposal_id, 1)] = wrong
    s11.records.approvals[approval.approval_id] = dataclasses.replace(approval, binding_hash=wrong.binding_hash)
    with refused("diagnosis_disagrees"):
        s11.replayer().execute(approval.approval_id)
    assert s11.pipeline.reopen_calls == 0


def test_the_kill_switch_stops_a_replay_before_anything_is_claimed(s11):
    _, approval = approved(s11)
    s11.kill[0] = True
    with refused("kill_switch"):
        s11.replayer().execute(approval.approval_id)
    assert not s11.records.claims and s11.pipeline.reopen_calls == 0
    s11.kill[0] = False
    assert s11.replayer().execute(approval.approval_id).reopened == 1
    assert [kill_switch_on({"REPLAY_KILL_SWITCH": value}) for value in ("1", "true", " ON ", "", "0", "no")] == [
        True,
        True,
        True,
        False,
        False,
        False,
    ]
    assert kill_switch_on({}) is False


@pytest.mark.parametrize("point", ["after_claim", "after_reopen"])
def test_a_replay_that_crashes_is_finished_by_a_resume_and_posts_once(s11, point):
    _, approval = approved(s11)

    def crash(at: str) -> None:
        if at == point:
            raise ReplayCrash(at)

    with pytest.raises(ReplayCrash):
        s11.replayer(fault=crash).execute(approval.approval_id)
    assert approval.approval_id in s11.records.claims and not s11.records.recorded
    with refused("already_executed"):  # a plain second run is not a resume
        s11.replayer().execute(approval.approval_id)
    if point == "after_reopen":
        s11.pipeline.work()  # the retry worker got there before the resume
    report = s11.replayer("replayer-2").execute(approval.approval_id, resume=True)
    assert report.outcomes == {EVENT: "reopened" if point == "after_claim" else "already_posted"}
    s11.pipeline.work()
    assert s11.pipeline.posted == {EVENT: 1} and s11.pipeline.reopened == {EVENT: 1}
    assert s11.replayer().execute(approval.approval_id, resume=True).outcomes == report.outcomes  # nothing left
    assert s11.pipeline.posted == {EVENT: 1}


def test_a_crash_between_two_outcomes_loses_neither_event(s11):
    second = dataclasses.replace(s11.pipeline.events[EVENT], event_id="second-correction", stay_id="BR-0500")
    s11.pipeline.events[second.event_id] = second
    answer = dict(s11.records.runs["run-s11"].answer)
    answer["recovery"] = {**answer["recovery"], "replay_event_ids": [EVENT, second.event_id]}
    s11.records.runs["run-s11"] = model.StoredRun("run-s11", answer)
    _, approval = approved(s11)

    def crash(at: str) -> None:
        if at == "mid_outcomes":
            raise ReplayCrash(at)

    with pytest.raises(ReplayCrash):
        s11.replayer(fault=crash).execute(approval.approval_id)
    assert len(s11.records.recorded) == 1 and sum(s11.pipeline.reopened.values()) == 2
    report = s11.replayer().execute(approval.approval_id, resume=True)
    assert sorted(report.outcomes.values()) == ["not_dead", "reopened"]  # re-opened before the crash; recorded now
    assert s11.pipeline.reopened == {EVENT: 1, second.event_id: 1}


def test_a_resume_needs_a_started_replay(s11):
    _, approval = approved(s11)
    with refused("nothing_to_resume"):
        s11.replayer().execute(approval.approval_id, resume=True)
    with pytest.raises(ValueError):
        s11.replayer(executor="")


# ---------- the binding ----------


def test_the_binding_hash_changes_with_every_bound_field_and_not_with_order():
    messages = (
        {name: f"{name}-a" for name in model.BOUND_FIELDS},
        {name: f"{name}-b" for name in model.BOUND_FIELDS},
    )
    base = model.binding_hash("p", 1, "run", "dlq_replay", "correction_before_original", messages)
    assert base == model.binding_hash("p", 1, "run", "dlq_replay", "correction_before_original", messages[::-1])
    changed = {
        model.binding_hash("q", 1, "run", "dlq_replay", "correction_before_original", messages),
        model.binding_hash("p", 2, "run", "dlq_replay", "correction_before_original", messages),
        model.binding_hash("p", 1, "run2", "dlq_replay", "correction_before_original", messages),
        model.binding_hash("p", 1, "run", "outbox_rerun", "correction_before_original", messages),
        model.binding_hash("p", 1, "run", "dlq_replay", "poison_event", messages),
        model.binding_hash("p", 1, "run", "dlq_replay", "correction_before_original", messages[:1]),
    }
    for name in model.BOUND_FIELDS:
        edited = ({**messages[0], name: "edited"}, messages[1])
        changed.add(model.binding_hash("p", 1, "run", "dlq_replay", "correction_before_original", edited))
    assert base not in changed and len(changed) == 6 + len(model.BOUND_FIELDS)
    assert len(base) == 64 and set(base) <= set("0123456789abcdef")


# ---------- who can reach what, as code ----------


def test_the_investigator_still_imports_nothing_new_and_nothing_from_recovery():
    """Non-negotiable 1: the allow-list is the one Phase 4 shipped, to the letter."""
    assert {
        "__future__", "collections", "collections.abc", "dataclasses", "json", "time", "typing", "uuid", "pydantic",
        "app.arms", "app.arms.rules", "app.evidence.model", "app.scenarios", "app.scenarios.catalog",
        "app.investigator", "app.investigator.provider", "app.investigator.schema",
    } == ALLOWED_IMPORTS  # fmt: skip
    for module in sorted((ROOT / "app" / "investigator").glob("*.py")):
        assert not any("recovery" in name or "records" in name for name in imports_of(module)), module.name
    for module in ("investigate.py", "telemetry/genai.py", "records/store.py"):
        assert not any("recovery" in name for name in imports_of(ROOT / "app" / module)), module


def test_recovery_calls_no_model_and_only_its_store_reaches_a_database():
    package = ROOT / "app" / "recovery"
    pure = {"model.py", "policy.py", "desk.py", "replayer.py"}
    assert {path.name for path in package.glob("*.py")} == pure | {
        "__init__.py",
        "__main__.py",
        "store.py",
        "tables.py",
    }
    for path in package.glob("*.py"):
        found = imports_of(path)
        assert not any(name.startswith(("anthropic", "app.investigator", "app.arms")) for name in found), path.name
        assert not any(name.startswith(("confluent_kafka", "httpx", "requests")) for name in found), path.name
        if path.name in pure:
            assert not any(name.startswith(("sqlalchemy", "psycopg", "app.db", "os")) for name in found), path.name
    # The store builds no UPDATE and no DELETE: every statement adds a row or reads one.
    source = (package / "store.py").read_text(encoding="utf-8")
    statements = [
        node.value
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    sql = " ".join(text for text in statements if "SELECT" in text or "INSERT" in text).upper()
    assert "INSERT INTO" in sql and not any(f" {word} " in f" {sql} " for word in ("UPDATE", "DELETE", "TRUNCATE"))
