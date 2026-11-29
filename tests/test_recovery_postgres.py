"""Human-approved replay on real Postgres: what the database itself refuses (RFC-0002 Phase 5, ADR-0027).

The desk and the replayer log in as their real roles. Several tests go around the code's rules on purpose, to
show the database is a second barrier: a self-approval, a reused approval, a second claim and an edited event are
each refused with the code's own check out of the way. The pipeline end (the retry worker, Kafka and the ledger)
is in tests/test_replay_pipeline_real.py.
"""

from __future__ import annotations

import dataclasses
import threading
import time

import psycopg
import pytest
from psycopg import errors
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.roles import DESK, INVESTIGATOR, RECOVERY_PASSWORD_VARIABLES, REPLAYER, Database
from app.recovery import __main__ as cli
from app.recovery import policy
from app.recovery.model import Approval, AuditEvent
from app.recovery.policy import NotFound, Refusal
from app.recovery.replayer import ReplayCrash
from tests.infra import LEDGER, POSTING, PREFIX, conninfo, role_url, runtime_connect
from tests.recovery_helpers import RECORDS

pytestmark = pytest.mark.postgres
EVENT = "evt-correction-1"


def refused(code: str):
    return pytest.raises(Refusal, match=f"^{code}$")


@pytest.fixture
def ready(recovery):
    """One dead-lettered correction whose original has posted since, and a stored run that proposes replaying it."""
    recovery.dead_event(EVENT)
    recovery.posted("evt-original-1")
    recovery.credit()  # the original's credit, in the ledger's own table: BR-0700:1, 4,000 points
    recovery.store_run("run-1", (EVENT,))
    return recovery


def approved(recovery, ttl: float = 900.0):
    proposal = recovery.desk.propose("run-1", "ana")
    return proposal, recovery.desk.approve(proposal.proposal_id, proposal.version, "ben", ttl)


# ---------- the whole path, as the real roles ----------


def test_a_bound_proposal_is_approved_and_replayed_and_every_step_is_audited_against_the_run(ready):
    proposal, approval = approved(ready)
    assert ready.parked(EVENT)[:3] == ("dead", 5, False), "nothing changes before the replayer runs"
    report = ready.replayer("replayer-7").execute(approval.approval_id)
    assert report.outcomes == {EVENT: "reopened"}
    # Re-opened for the retry worker: open, a full set of attempts, and the original bytes untouched.
    assert ready.parked(EVENT) == ("pending", 0, True, None, b"\x00original-bytes")

    assert ready.records("SELECT proposal_id, version, run_id, action, root_cause, requested_by, binding_hash"
                         " FROM recovery_proposal") == [
        (proposal.proposal_id, 1, "run-1", "dlq_replay", "correction_before_original", "ana", proposal.binding_hash)
    ]  # fmt: skip
    assert ready.records(
        "SELECT approval_id, approved_by, binding_hash, expires_at > approved_at FROM recovery_approval"
    ) == [(approval.approval_id, "ben", proposal.binding_hash, True)]
    assert ready.records("SELECT approval_id, executor FROM replay_claim") == [(approval.approval_id, "replayer-7")]
    assert ready.records("SELECT event_id, outcome FROM replay_outcome") == [(EVENT, "reopened")]
    audit = ready.records(
        "SELECT kind, run_id, actor, proposal_id, version, approval_id FROM recovery_audit ORDER BY id"
    )
    assert [row[0] for row in audit] == ["proposed", "approved", "replay_started", "replay_event", "replay_finished"]
    assert {row[1] for row in audit} == {"run-1"} and [row[2] for row in audit] == ["ana", "ben"] + ["replayer-7"] * 3
    assert all(row[3:5] == (proposal.proposal_id, 1) for row in audit)
    assert [row[5] for row in audit] == [None] + [approval.approval_id] * 4
    assert [row["kind"] for row in ready.desk_records.trail("run-1")] == [row[0] for row in audit]


def test_the_stored_proposal_binds_the_event_to_its_origin_and_a_digest_and_never_holds_its_bytes(ready):
    proposal = ready.desk.propose("run-1", "ana")
    ((messages,),) = ready.records("SELECT message_set FROM recovery_proposal")
    assert messages == list(proposal.message_set) and len(messages) == 1
    assert {key: messages[0][key] for key in messages[0] if key != "digest"} == {
        "event_id": EVENT,
        "member_number": "GR-30201",
        "stay_id": "BR-0700",
        "revision": 2,
        "source_topic": "stay.checked_out",
        "source_partition": 0,
        "source_offset": 15,
    }
    assert len(messages[0]["digest"]) == 64
    everything = str(ready.records("SELECT * FROM recovery_proposal")) + str(
        ready.records("SELECT * FROM recovery_audit")
    )
    assert "original-bytes" not in everything and b"original-bytes".hex() not in everything


# ---------- the binding: an edited event ----------

EDITS = {
    "its bytes": "UPDATE parked_event SET raw_value = '\\x00ff' WHERE event_id = %s",
    "its key": "UPDATE parked_event SET raw_key = 'GR-99999' WHERE event_id = %s",
    "its headers": 'UPDATE parked_event SET raw_headers = \'{"event_id": "other"}\' WHERE event_id = %s',
    "its member": "UPDATE parked_event SET member_number = 'GR-99999' WHERE event_id = %s",
    "its revision": "UPDATE parked_event SET revision = 3 WHERE event_id = %s",
    "its offset": "UPDATE parked_event SET source_offset = 16 WHERE event_id = %s",
    "its death": "UPDATE parked_event SET dead_at = dead_at + interval '1 second' WHERE event_id = %s",
}


@pytest.mark.parametrize("what", sorted(EDITS))
def test_an_event_edited_after_approval_is_refused_by_the_database_and_stays_dead(ready, what):
    _, approval = approved(ready)
    ready.posting(EDITS[what], EVENT)
    with refused("events_changed"):
        ready.replayer().execute(approval.approval_id)
    assert ready.parked(EVENT)[0] == "dead"
    assert ready.records("SELECT event_id, outcome FROM replay_outcome") == [(EVENT, "changed")]
    assert [row[0] for row in ready.trail()][-3:] == ["replay_started", "replay_event", "replay_refused"]
    with refused("already_executed"):  # the approval is spent: a new proposal and a new approval are needed
        ready.replayer().execute(approval.approval_id)


@pytest.mark.parametrize("what", sorted(EDITS))
def test_an_event_edited_before_approval_can_not_be_approved(ready, what):
    proposal = ready.desk.propose("run-1", "ana")
    ready.posting(EDITS[what], EVENT)
    with refused("changed_since_proposal"):
        ready.desk.approve(proposal.proposal_id, 1, "ben")
    assert ready.records("SELECT count(*) FROM recovery_approval") == [(0,)]


def test_one_edited_event_holds_the_whole_batch(recovery):
    for n in (1, 2, 3):
        recovery.dead_event(f"evt-{n}", stay=f"BR-070{n}")
        recovery.posted(f"orig-{n}", stay=f"BR-070{n}")
    recovery.store_run("run-1", ("evt-1", "evt-2", "evt-3"))
    _, approval = approved(recovery)
    recovery.posting("UPDATE parked_event SET raw_value = '\\x01' WHERE event_id = 'evt-2'")
    with refused("events_changed"):
        recovery.replayer().execute(approval.approval_id)
    assert [recovery.parked(f"evt-{n}")[0] for n in (1, 2, 3)] == ["dead", "dead", "dead"]
    assert recovery.records("SELECT event_id, outcome FROM replay_outcome ORDER BY event_id") == [
        ("evt-1", "held"),
        ("evt-2", "changed"),
        ("evt-3", "held"),
    ]


def test_a_planted_bug_in_the_database_function_is_caught_by_the_edited_event_check(ready):
    """Owner's condition 6, on the real guard. The digest comparison is taken out of `replay_verdict`; the same
    check that passes above must now fail. Then the real function is put back and the check passes again."""
    from importlib import util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "migrations" / "posting" / "versions" / "0005_replay_functions.py"
    spec = util.spec_from_file_location("replay_functions_migration", path)
    assert spec and spec.loader
    migration = util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    real = migration.VERDICT.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION")
    compared = "public.replay_digest(p) IS DISTINCT FROM r.approved"
    assert compared in real
    planted = real.replace(compared, "false")

    def check(run_id: str) -> None:
        ready.store_run(run_id, (EVENT,))
        proposal = ready.desk.propose(run_id, "ana")
        approval = ready.desk.approve(proposal.proposal_id, 1, "ben")
        ready.posting("UPDATE parked_event SET raw_value = raw_value || '\\x01' WHERE event_id = %s", EVENT)
        try:
            ready.replayer().execute(approval.approval_id)
            code = None
        except Refusal as refusal:
            code = refusal.code
        assert code == "events_changed", f"an edited event was replayed: {code}"
        assert ready.parked(EVENT)[0] == "dead"

    ready.posting(planted)
    try:
        with pytest.raises(AssertionError, match="an edited event was replayed"):
            check("run-planted")
        assert ready.parked(EVENT)[0] == "pending", "with the bug planted the edited event really was re-opened"
    finally:
        ready.posting(real)
        ready.posting("UPDATE parked_event SET status = 'dead', dead_at = now() WHERE event_id = %s", EVENT)
    check("run-restored")


# ---------- the database as the second barrier ----------


@pytest.mark.parametrize("approver", ["ana", "Ana", "  ANA "])
def test_postgres_refuses_a_self_approval_even_when_the_code_does_not_check(ready, approver):
    proposal = ready.desk.propose("run-1", "ana")
    forged = Approval("forged-1", proposal.proposal_id, 1, "ana", proposal.binding_hash, approver)
    audit = AuditEvent("approved", "run-1", "ana", proposal.proposal_id, 1, "forged-1")
    with pytest.raises(IntegrityError, match="approval_by_another_person"):
        ready.desk_records.add_approval(forged, 900, audit)
    assert ready.records("SELECT count(*) FROM recovery_approval") == [(0,)]
    assert [row[0] for row in ready.trail()] == ["proposed"], "the audit row went with the refused approval"


@pytest.mark.parametrize(
    "change",
    [
        {"binding_hash": "0" * 64},  # a hash the proposal doesn't have
        {"version": 2},  # a version that doesn't exist
        {"requested_by": "cy"},  # naming another requester, to get around the two-person check
        {"proposal_id": "another-proposal"},
    ],
)
def test_postgres_refuses_an_approval_that_does_not_match_its_proposal_exactly(ready, change):
    proposal = ready.desk.propose("run-1", "ana")
    honest = Approval("forged-2", proposal.proposal_id, 1, "ana", proposal.binding_hash, "ben")
    audit = AuditEvent("approved", "run-1", "ben", proposal.proposal_id, 1, "forged-2")
    with pytest.raises(IntegrityError, match="approval_binds_one_proposal_version"):
        ready.desk_records.add_approval(dataclasses.replace(honest, **change), 900, audit)
    ready.desk_records.add_approval(honest, 900, audit)  # the exact one is accepted
    with pytest.raises(IntegrityError, match="approval_once_per_version"):
        ready.desk_records.add_approval(
            dataclasses.replace(honest, approval_id="forged-3", approved_by="cy"), 900, audit
        )
    assert ready.records("SELECT approval_id FROM recovery_approval") == [("forged-2",)]


def test_an_approval_is_claimed_once_and_only_while_it_is_live_and_current(ready):
    proposal, approval = approved(ready)
    started = AuditEvent("replay_started", "run-1", "x", proposal.proposal_id, 1, approval.approval_id)
    assert ready.replay_records.claim(approval.approval_id, "replayer-1", started) == "claimed"
    assert ready.replay_records.claim(approval.approval_id, "replayer-2", started) == "taken"
    assert ready.records("SELECT executor FROM replay_claim") == [("replayer-1",)]
    assert [row[0] for row in ready.trail()].count("replay_started") == 1

    ready.store_run("run-2", (EVENT,))
    second = ready.desk.propose("run-2", "ana")
    short = ready.desk.approve(second.proposal_id, 1, "ben", ttl_seconds=0.3)
    time.sleep(0.6)
    assert ready.replay_records.claim(short.approval_id, "replayer-1", started) == "stale"
    with refused("expired"):
        ready.replayer().execute(short.approval_id)

    ready.store_run("run-3", (EVENT,))
    third = ready.desk.propose("run-3", "ana")
    old = ready.desk.approve(third.proposal_id, 1, "ben")
    ready.desk.propose("run-3", "cy", proposal_id=third.proposal_id)  # version 2, after the approval
    assert ready.replay_records.claim(old.approval_id, "replayer-1", started) == "stale"
    with refused("superseded"):
        ready.replayer().execute(old.approval_id)
    assert ready.records("SELECT count(*) FROM replay_claim") == [(1,)] and ready.parked(EVENT)[0] == "dead"


def test_eight_replayers_at_once_execute_one_approval_once(ready):
    _, approval = approved(ready)
    start, results, lock = threading.Barrier(8), [], threading.Lock()

    def go(n: int) -> None:
        start.wait(timeout=30)
        try:
            outcome = ready.replayer(f"replayer-{n}").execute(approval.approval_id).outcomes
        except Refusal as refusal:
            outcome = refusal.code
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=go, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert sorted(map(str, results)) == sorted(["already_executed"] * 7 + [str({EVENT: "reopened"})])
    assert ready.records("SELECT count(*) FROM replay_claim") == [(1,)]
    assert ready.records("SELECT event_id, outcome FROM replay_outcome") == [(EVENT, "reopened")]
    kinds = [row[0] for row in ready.trail()]
    assert (kinds.count("replay_started"), kinds.count("replay_refused"), kinds.count("replay_finished")) == (1, 7, 1)
    assert ready.parked(EVENT)[:2] == ("pending", 0)


@pytest.mark.parametrize("point", ["after_claim", "after_reopen"])
def test_a_crashed_replay_is_finished_by_a_resume_and_the_event_is_reopened_once(ready, point):
    _, approval = approved(ready)

    def crash(at: str) -> None:
        if at == point:
            raise ReplayCrash(at)

    with pytest.raises(ReplayCrash):
        ready.replayer(fault=crash).execute(approval.approval_id)
    assert ready.records("SELECT count(*) FROM replay_outcome") == [(0,)]
    assert ready.parked(EVENT)[0] == ("dead" if point == "after_claim" else "pending")
    with refused("already_executed"):
        ready.replayer().execute(approval.approval_id)
    report = ready.replayer("replayer-2").execute(approval.approval_id, resume=True)
    assert report.outcomes == {EVENT: "reopened" if point == "after_claim" else "not_dead"}
    assert ready.parked(EVENT)[:2] == ("pending", 0)
    assert ready.replayer().execute(approval.approval_id, resume=True).outcomes == report.outcomes
    assert ready.records("SELECT count(*) FROM replay_outcome") == [(1,)]


# ---------- the function's own rules ----------


def test_the_reopen_function_refuses_what_is_not_replayable_whoever_asks(recovery):
    recovery.dead_event("poison", stay="BR-0801", error_class="ledger_rejected_422")
    recovery.dead_event("schema", stay="BR-0802", error_class="schema")
    recovery.dead_event("posted", stay="BR-0803")
    recovery.posted("posted", stay="BR-0803", revision=2)
    recovery.dead_event("open", stay="BR-0804")
    recovery.posting("UPDATE parked_event SET status = 'pending', dead_at = NULL WHERE event_id = 'open'")
    digests = {
        row.event_id: row.digest for row in recovery.desk.pipeline.fingerprints(("poison", "schema", "posted", "open"))
    }
    assert len(digests) == 4
    # Each with its true digest: the rule is the event's state, not a wrong hash.
    for event_id, verdict in (("poison", "ineligible"), ("schema", "ineligible")):
        assert recovery.replay_pipeline.reopen((event_id,), (digests[event_id],)) == {event_id: verdict}
    assert recovery.replay_pipeline.reopen(("posted", "open"), (digests["posted"], digests["open"])) == {
        "posted": "already_posted",
        "open": "not_dead",
    }
    assert recovery.replay_pipeline.reopen(("nobody",), ("0" * 64,)) == {"nobody": "missing"}
    assert recovery.posting("SELECT event_id, status FROM parked_event ORDER BY event_id") == [
        ("open", "pending"),
        ("poison", "dead"),
        ("posted", "dead"),
        ("schema", "dead"),
    ]


@pytest.mark.parametrize(
    ("ids", "digests"),
    [((), ()), (("a", "b"), ("0" * 64,)), (("a", "a"), ("0" * 64, "0" * 64)), (tuple(f"e{n}" for n in range(51)),) * 2],
)
def test_the_reopen_function_takes_one_to_fifty_distinct_events_with_a_digest_each(recovery, ids, digests):
    with pytest.raises(DBAPIError, match="1 to 50 distinct events"):
        recovery.replay_pipeline.reopen(ids, digests)


def test_the_fingerprint_describes_an_event_without_its_bytes(ready, passwords, host):
    (target,) = ready.desk.pipeline.fingerprints((EVENT, "nobody"))
    assert (target.status, target.error_class, target.original_posted, target.already_posted) == (
        "dead",
        "original_missing",
        True,
        False,
    )
    with runtime_connect(POSTING, passwords, host, DESK) as conn:
        row = conn.execute("SELECT * FROM replay_fingerprint(ARRAY[%s::text])", (EVENT,)).fetchone()
        names = [column.name for column in conn.execute("SELECT * FROM replay_fingerprint(ARRAY['x'])").description]
    assert "raw_value" not in names and "raw_key" not in names and "raw_headers" not in names
    assert not any(isinstance(value, bytes | memoryview) for value in row)


# ---------- each login's rights, as the real roles ----------

RECOVERY = ("recovery_proposal", "recovery_approval", "replay_claim", "replay_outcome", "recovery_audit")


@pytest.mark.parametrize("role", [DESK, REPLAYER])
def test_no_recovery_record_can_be_changed_or_removed_by_either_login(ready, passwords, host, role):
    approved(ready)
    with runtime_connect(RECORDS, passwords, host, role) as conn:
        for table in (*RECOVERY, "investigation_run", "tool_call"):
            for statement in (
                f"UPDATE {table} SET run_id = 'x'" if table in ("recovery_audit", "investigation_run", "tool_call")
                else f"UPDATE {table} SET approval_id = 'x'" if table != "recovery_proposal"
                else f"UPDATE {table} SET binding_hash = 'x'",
                f"DELETE FROM {table}",
                f"TRUNCATE {table} CASCADE",
                f"DROP TABLE {table} CASCADE",
            ):  # fmt: skip
                with pytest.raises(errors.InsufficientPrivilege):
                    conn.execute(statement)


def test_the_replayer_can_not_write_a_proposal_or_an_approval_or_read_a_run(ready, passwords, host):
    approved(ready)
    with runtime_connect(RECORDS, passwords, host, REPLAYER) as conn:
        for statement in (
            "INSERT INTO recovery_proposal (proposal_id, version, run_id, action, root_cause, requested_by,"
            " message_set, binding_hash) SELECT 'mine', 1, run_id, action, root_cause, 'replayer', message_set,"
            " binding_hash FROM recovery_proposal",
            "INSERT INTO recovery_approval (approval_id, proposal_id, version, requested_by, binding_hash,"
            " approved_by, expires_at) VALUES ('mine', 'p', 1, 'ana', 'h', 'replayer', now() + interval '1 hour')",
            "SELECT * FROM investigation_run",
            "SELECT * FROM tool_call",
            "SELECT * FROM recovery_audit",
            "INSERT INTO investigation_run (run_id) VALUES ('x')",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(statement)
        assert conn.execute("SELECT count(*) FROM recovery_approval").fetchone() == (1,)


def test_the_desk_can_not_claim_or_record_a_replay_or_write_a_run(ready, passwords, host):
    _, approval = approved(ready)
    with runtime_connect(RECORDS, passwords, host, DESK) as conn:
        for statement in (
            f"INSERT INTO replay_claim (approval_id, executor) VALUES ('{approval.approval_id}', 'desk')",
            "INSERT INTO replay_outcome (approval_id, event_id, outcome)"
            f" VALUES ('{approval.approval_id}', 'e', 'reopened')",
            "INSERT INTO investigation_run (run_id) VALUES ('x')",
            "SELECT * FROM tool_call",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(statement)
        assert conn.execute("SELECT count(*) FROM investigation_run").fetchone() == (1,)


@pytest.mark.parametrize("role", [DESK, REPLAYER])
def test_in_the_pipelines_database_each_login_has_one_function_and_no_table(ready, passwords, host, role):
    mine, other = (
        ("SELECT * FROM replay_fingerprint(ARRAY['x'])", "SELECT * FROM replay_reopen(ARRAY['x'], ARRAY['y'])")
        if role == DESK
        else ("SELECT * FROM replay_reopen(ARRAY['x'], ARRAY['y'])", "SELECT * FROM replay_fingerprint(ARRAY['x'])")
    )
    with runtime_connect(POSTING, passwords, host, role) as conn:
        conn.execute(mine)
        for statement in (
            other,
            "SELECT * FROM replay_verdict(ARRAY['x'], ARRAY['y'])",
            "SELECT replay_digest(p) FROM parked_event p",
            "SELECT * FROM parked_event",
            "SELECT count(*) FROM posting",
            "SELECT * FROM outbox",
            "UPDATE parked_event SET status = 'pending', dead_at = NULL",
            "INSERT INTO posting (event_id) VALUES ('x')",
            "DELETE FROM parked_event",
            "CREATE TABLE elsewhere (id int)",
            "CREATE OR REPLACE FUNCTION replay_verdict(text[], text[]) RETURNS text LANGUAGE sql AS 'SELECT 1'",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(statement)
    for elsewhere in (LEDGER, Database("ops", PREFIX)):
        info = conninfo(role_url(POSTING, passwords, host, role)) | {"dbname": elsewhere.name}
        with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
            psycopg.connect(**info)


@pytest.mark.parametrize(("database", "role"), [(POSTING, INVESTIGATOR), (POSTING, "app"), (POSTING, "relay")])
def test_no_other_login_can_call_the_replay_functions_least_of_all_the_investigators(
    ready, passwords, host, database, role
):
    with runtime_connect(database, passwords, host, role) as conn:
        for statement in (
            "SELECT * FROM replay_reopen(ARRAY['x'], ARRAY['y'])",
            "SELECT * FROM replay_fingerprint(ARRAY['x'])",
            "SELECT * FROM replay_verdict(ARRAY['x'], ARRAY['y'])",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(statement)
    # And the investigator's logins can't reach the recovery records at all.
    reader = conninfo(role_url(POSTING, passwords, host, INVESTIGATOR)) | {"dbname": RECORDS.name}
    with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
        psycopg.connect(**reader)


def test_an_audit_event_must_name_a_stored_run_and_a_known_kind(ready):
    with pytest.raises(IntegrityError, match="recovery_audit_run_id_fkey"):
        ready.desk_records.audit(AuditEvent("proposal_refused", "no-such-run", "ana"))
    with pytest.raises(IntegrityError, match="audit_kind_known"):
        ready.desk_records.audit(AuditEvent("quietly_done", "run-1", "ana"))
    # ADR-0028: a null run reference is for `not_found` only, and `not_found` never names a run.
    for kind in ("proposal_refused", "approved", "replay_started", "replay_refused", "replay_finished"):
        with pytest.raises(IntegrityError, match="audit_names_a_run_unless_not_found"):
            ready.replay_records.audit(AuditEvent(kind, None, "ana"))
    with pytest.raises(IntegrityError, match="audit_names_a_run_unless_not_found"):
        ready.desk_records.audit(AuditEvent("not_found", "run-1", "ana"))
    assert ready.trail() == []


def test_a_request_that_names_nothing_stored_is_audited_with_a_null_run_and_who_asked(ready):
    """The audit gap of Phase 5, closed: probing for IDs leaves rows, written by each component's own login."""
    _, approval = approved(ready)
    for ask in (
        lambda: ready.desk.propose("no-such-run", "ana"),
        lambda: ready.desk.approve("no-such-proposal", 1, "ben"),
        lambda: ready.desk.reject("no-such-proposal", 3, "not a name"),
        lambda: ready.replayer("replayer-7").execute("no-such-approval"),
        lambda: ready.replayer("replayer-7").execute("x" * 300),
    ):
        with pytest.raises(NotFound):
            ask()
    rows = ready.records(
        "SELECT kind, run_id, proposal_id, approval_id, actor, detail FROM recovery_audit"
        " WHERE kind = 'not_found' ORDER BY id"
    )
    assert [row[:4] for row in rows] == [("not_found", None, None, None)] * 5
    assert [row[4] for row in rows] == ["ana", "ben", "(invalid)", "replayer-7", "replayer-7"]
    assert [row[5] for row in rows] == [
        {"request": "propose", "asked": "run", "id": "no-such-run"},
        {"request": "approve", "asked": "proposal", "id": "no-such-proposal", "version": 1},
        {"request": "reject", "asked": "proposal", "id": "no-such-proposal", "version": 3},
        {"request": "execute", "asked": "approval", "id": "no-such-approval"},
        {"request": "execute", "asked": "approval", "id": "x" * 64},
    ]
    listed = ready.desk_records.unknown_requests()
    assert [row["detail"]["id"] for row in listed] == [row[5]["id"] for row in reversed(rows)]
    assert [row["kind"] for row in ready.desk_records.trail("run-1")] == ["proposed", "approved"]
    # Nothing else happened: the real approval is untouched and still executes.
    assert ready.records("SELECT count(*) FROM replay_claim") == [(0,)] and ready.parked(EVENT)[0] == "dead"
    assert ready.replayer().execute(approval.approval_id).outcomes == {EVENT: "reopened"}


# ---------- the ledger's state is part of what is approved (ADR-0028) ----------


def test_the_proposal_stores_the_ledgers_credits_for_its_stay_and_binds_them(ready):
    ready.credit("BR-0999", 1, 123)  # another stay: not part of this proposal
    proposal = ready.desk.propose("run-1", "ana")
    ((stored,),) = ready.records("SELECT ledger_state FROM recovery_proposal")
    assert stored == list(proposal.ledger_state) and len(stored) == 1
    assert {key: stored[0][key] for key in ("idempotency_key", "stay_id", "points")} == {
        "idempotency_key": "BR-0700:1",
        "stay_id": "BR-0700",
        "points": 4000,
    }
    assert set(stored[0]) == {"idempotency_key", "stay_id", "points", "entry_id"}, "no member, no request hash"
    assert ready.replay_ledger.credits(("BR-0700",)) == proposal.ledger_state, "both logins read the same state"
    assert ready.desk_records.proposal(proposal.proposal_id, 1).computed_hash() == proposal.binding_hash
    # Edited in the table by the superuser: the stored proposal no longer hashes to its binding.
    ready.records("UPDATE recovery_proposal SET ledger_state = '[]'::jsonb RETURNING 1")
    with refused("proposal_altered"):
        ready.desk.approve(proposal.proposal_id, 1, "ben")


def test_a_credit_planted_between_approval_and_replay_is_refused_and_audited_and_nothing_is_reopened(ready):
    """Owner's instruction, 2026-11-29: a planted change between approval and replay. After the approval, a credit
    for the same stay is written into the ledger's table. The replayer reads the ledger through its own read-only
    login, finds it differs from what the approval assumed, refuses, and audits the refusal."""
    proposal, approval = approved(ready)
    ready.credit("BR-0700", 3, 250)
    with refused("ledger_changed"):
        ready.replayer("replayer-7").execute(approval.approval_id)
    assert ready.parked(EVENT) == ("dead", 5, False, "w1", b"\x00original-bytes"), "the event was not touched"
    assert ready.records("SELECT count(*) FROM replay_claim") == [(0,)]
    assert ready.records("SELECT count(*) FROM replay_outcome") == [(0,)]
    assert ready.records(
        "SELECT kind, run_id, actor, proposal_id, version, approval_id, detail FROM recovery_audit"
        " ORDER BY id DESC LIMIT 1"
    ) == [
        (
            "replay_refused",
            "run-1",
            "replayer-7",
            proposal.proposal_id,
            1,
            approval.approval_id,
            {"reason": "ledger_changed", "credits_then": 1, "credits_now": 2},
        )
    ]
    with refused("ledger_changed"):  # a credit is never removed, so this approval can never be executed
        ready.replayer().execute(approval.approval_id)
    # The way forward is a new proposal, which records the ledger as it is now, and a new approval.
    ready.store_run("run-2", (EVENT,))
    again = ready.desk.propose("run-2", "ana")
    assert len(again.ledger_state) == 2
    fresh = ready.desk.approve(again.proposal_id, 1, "ben")
    assert ready.replayer().execute(fresh.approval_id).outcomes == {EVENT: "reopened"}


def test_a_credit_planted_between_proposal_and_approval_makes_the_proposal_unapprovable(ready):
    proposal = ready.desk.propose("run-1", "ana")
    ready.credit("BR-0700", 3, 250)
    with refused("ledger_changed"):
        ready.desk.approve(proposal.proposal_id, 1, "ben")
    assert ready.records("SELECT count(*) FROM recovery_approval") == [(0,)]
    assert ready.trail()[-1] == ("approval_refused", "run-1", "ben", "ledger_changed")


def test_an_event_the_ledger_has_credited_is_not_proposed_even_when_the_posting_table_has_no_row(ready):
    ready.credit("BR-0700", 2, 600)  # the correction's own key, credited behind the pipeline's back
    with refused("already_credited"):
        ready.desk.propose("run-1", "ana")
    assert ready.records("SELECT count(*) FROM recovery_proposal") == [(0,)]
    assert ready.trail() == [("proposal_refused", "run-1", "ana", "already_credited")]


def test_a_planted_bug_in_the_ledger_check_is_caught_on_the_real_stack(ready, monkeypatch):
    """Owner's condition 6, for the ledger guard: with both ledger reads' rules removed (the one before the claim
    and the one before the re-open, ADR-0029), the replay goes ahead against a ledger that is not the one
    approved, and the check that passed above fails."""

    def check(run_id: str) -> None:
        ready.store_run(run_id, (EVENT,))
        proposal = ready.desk.propose(run_id, "ana")
        approval = ready.desk.approve(proposal.proposal_id, 1, "ben")
        ready.credit("BR-0700", 10 + len(ready.records("SELECT 1 FROM recovery_proposal")), 1)
        try:
            ready.replayer().execute(approval.approval_id)
            code = None
        except Refusal as refusal:
            code = refusal.code
        assert code == "ledger_changed", f"a replay ran against a changed ledger: {code}"
        assert ready.parked(EVENT)[0] == "dead"

    with monkeypatch.context() as planted:
        planted.setattr(policy, "check_ledger_unchanged", lambda *_: None)
        planted.setattr(policy, "check_ledger_before_reopen", lambda *_: None)
        with pytest.raises(AssertionError, match="a replay ran against a changed ledger"):
            check("run-planted")
        assert ready.parked(EVENT)[0] == "pending", "with the bug planted the event really was re-opened"
    ready.posting("UPDATE parked_event SET status = 'dead', dead_at = now() WHERE event_id = %s", EVENT)
    check("run-restored")


def test_a_credit_that_lands_between_the_ledger_read_and_the_reopen_is_refused_on_the_real_stack(ready):
    """The gap (ADR-0029), on real Postgres as the real roles. The first ledger read passes and the approval is
    claimed. Then, before the re-open, a credit for the same stay is written into the ledger's table. The
    replayer's second read finds it: the replay is refused and audited, and the event stays dead."""
    proposal, approval = approved(ready)
    landed = []

    def lands(at: str) -> None:
        if at == "before_reopen":
            assert ready.records("SELECT executor FROM replay_claim") == [("replayer-7",)], "claimed already"
            ready.credit("BR-0700", 3, 250)
            landed.append(at)

    with refused("ledger_changed"):
        ready.replayer("replayer-7", fault=lands).execute(approval.approval_id)
    assert landed == ["before_reopen"]
    assert ready.parked(EVENT) == ("dead", 5, False, "w1", b"\x00original-bytes"), "the event was not touched"
    assert ready.records("SELECT count(*) FROM replay_outcome") == [(0,)]
    assert ready.records(
        "SELECT kind, run_id, actor, proposal_id, approval_id, detail FROM recovery_audit ORDER BY id DESC LIMIT 2"
    ) == [
        (
            "replay_refused",
            "run-1",
            "replayer-7",
            proposal.proposal_id,
            approval.approval_id,
            {
                "reason": "ledger_changed",
                "credits_then": 1,
                "credits_now": 2,
                "at": "before_reopen",
                "resumed": False,
            },
        ),
        ("replay_started", "run-1", "replayer-7", proposal.proposal_id, approval.approval_id, {"events": 1}),
    ]
    # The approval is spent, and a resume is refused for the same reason: nothing is ever re-opened under it.
    with refused("already_executed"):
        ready.replayer().execute(approval.approval_id)
    with refused("ledger_changed"):
        ready.replayer().execute(approval.approval_id, resume=True)
    assert ready.parked(EVENT)[0] == "dead" and ready.records("SELECT count(*) FROM replay_claim") == [(1,)]


@pytest.mark.parametrize(("revision", "allowed"), [(2, True), (3, False)])
def test_a_resume_allows_its_own_events_credit_and_refuses_any_other(ready, revision, allowed):
    """A crash after the claim, then a credit lands: under the event's own key (BR-0700:2), or under another."""
    _, approval = approved(ready)

    def crash(at: str) -> None:
        if at == "after_claim":
            raise ReplayCrash(at)

    with pytest.raises(ReplayCrash):
        ready.replayer(fault=crash).execute(approval.approval_id)
    ready.credit("BR-0700", revision, 600)
    if allowed:
        assert ready.replayer().execute(approval.approval_id, resume=True).outcomes == {EVENT: "reopened"}
    else:
        with refused("ledger_changed"):
            ready.replayer().execute(approval.approval_id, resume=True)
        assert ready.parked(EVENT)[0] == "dead"
        assert ready.trail()[-1] == ("replay_refused", "run-1", "replayer-1", "ledger_changed")


@pytest.mark.parametrize("role", [DESK, REPLAYER])
def test_in_the_ledgers_database_each_login_reads_four_columns_and_can_do_nothing_else(ready, passwords, host, role):
    with runtime_connect(LEDGER, passwords, host, role) as conn:
        assert conn.execute(
            "SELECT entry_id LIKE 'L-%%', idempotency_key, stay_id, points FROM credits WHERE stay_id = 'BR-0700'"
        ).fetchall() == [(True, "BR-0700:1", "BR-0700", 4000)]
        assert conn.execute("SHOW transaction_read_only").fetchone() == ("on",)
        for statement in (
            "SELECT * FROM credits",
            "SELECT member_number FROM credits",
            "SELECT request_hash FROM credits",
            "SELECT correlation_id FROM credits",
            "SELECT count(*) FROM credits WHERE member_number = 'GR-30201'",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(statement)
        # A write is refused twice over: the session is read-only, and with that switched off, by the grants.
        with pytest.raises(errors.ReadOnlySqlTransaction):
            conn.execute("UPDATE credits SET points = 0")
        conn.execute("SET default_transaction_read_only = off")
        for statement in (
            "INSERT INTO credits (idempotency_key, request_hash, member_number, stay_id, points, correlation_id)"
            " VALUES ('BR-0700:9', 'h', 'GR-30201', 'BR-0700', 1, 'c')",
            "UPDATE credits SET points = 0",
            "DELETE FROM credits",
            "TRUNCATE credits",
            "DROP TABLE credits",
            "CREATE TABLE elsewhere (id int)",
            "SELECT nextval('credit_entry_seq')",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(statement)
    assert ready.replay_ledger.credits(("BR-0700",))[0]["points"] == 4000, "nothing was changed"
    # A ledger login is no use in any other database.
    for elsewhere in (POSTING, RECORDS, Database("ops", PREFIX)):
        info = conninfo(role_url(LEDGER, passwords, host, role)) | {"dbname": elsewhere.name}
        with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
            psycopg.connect(**info)


def test_every_recovery_role_has_its_own_password_and_no_other_roles_password_logs_it_in(passwords, host):
    """One role, one credential (owner, 2026-11-29): six roles, six different passwords, and each role refuses
    the other five."""
    roles = [(database, role) for role in (DESK, REPLAYER) for database in (RECORDS, POSTING, LEDGER)]
    urls = {pair: role_url(pair[0], passwords, host, pair[1]) for pair in roles}
    assert len({url.password for url in urls.values()}) == 6
    for pair, url in urls.items():
        psycopg.connect(**conninfo(url)).close()  # its own password works
        for other, wrong in urls.items():
            if other != pair:
                with pytest.raises(psycopg.OperationalError, match="password authentication failed"):
                    psycopg.connect(**(conninfo(url) | {"password": wrong.password}))


# ---------- the refusals reach the audit trail, and the command line ----------


def test_refusals_are_audited_with_their_reason_and_change_nothing(ready):
    ready.store_run("run-noise", (EVENT,), causes=("no_incident_alert_noise",))
    with refused("diagnosis_disagrees"):
        ready.desk.propose("run-noise", "ana")
    proposal = ready.desk.propose("run-1", "ana")
    with refused("self_approval"):
        ready.desk.approve(proposal.proposal_id, 1, "Ana")
    ready.desk.reject(proposal.proposal_id, 1, "cy")
    with refused("rejected"):
        ready.desk.approve(proposal.proposal_id, 1, "ben")
    assert ready.trail() == [
        ("proposal_refused", "run-noise", "ana", "diagnosis_disagrees"),
        ("proposed", "run-1", "ana", None),
        ("approval_refused", "run-1", "ana", "self_approval"),
        ("rejected", "run-1", "cy", "not_wanted"),
        ("approval_refused", "run-1", "ben", "rejected"),
    ]
    assert ready.records("SELECT count(*) FROM recovery_approval") == [(0,)] and ready.parked(EVENT)[0] == "dead"


def test_the_command_line_runs_the_whole_path_as_the_two_logins(ready, passwords, host, capsys):
    import json

    env = {
        "DB_PREFIX": PREFIX,
        "POSTGRES_HOST": str(host["host"]),
        "POSTGRES_PORT": str(host["port"]),
        **{variable: passwords[variable] for variable in RECOVERY_PASSWORD_VARIABLES.values()},
        "REPLAYER_ID": "cli-replayer",
    }

    def call(*argv: str, **extra: str) -> tuple[int, dict]:
        status = cli.main(list(argv), env | extra)
        return status, json.loads(capsys.readouterr().out)

    status, proposal = call("propose", "--run", "run-1", "--by", "ana")
    assert status == 0 and proposal["events"] == [EVENT] and proposal["version"] == 1
    where = ("--proposal", proposal["proposal_id"], "--version", "1")
    assert call("approve", *where, "--by", "ana") == (2, {"refused": "self_approval"})
    status, approval = call("approve", *where, "--by", "ben")
    assert status == 0 and approval["binding_hash"] == proposal["binding_hash"]
    assert call("execute", "--approval", approval["approval_id"], REPLAY_KILL_SWITCH="1") == (
        2,
        {"refused": "kill_switch"},
    )
    assert ready.parked(EVENT)[0] == "dead"
    status, report = call("execute", "--approval", approval["approval_id"])
    assert (status, report["reopened"], report["outcomes"]) == (0, 1, {EVENT: "reopened"})
    assert call("execute", "--approval", approval["approval_id"]) == (2, {"refused": "already_executed"})
    assert call("execute", "--approval", "nobody")[0] == 3
    status, trail = call("trail", "--run", "run-1")
    assert [event["kind"] for event in trail["trail"]] == [
        "proposed", "approval_refused", "approved", "replay_refused", "replay_started", "replay_event",
        "replay_finished", "replay_refused",
    ]  # fmt: skip
    assert {event["actor"] for event in trail["trail"]} == {"ana", "ben", "cli-replayer"}
    assert ready.parked(EVENT)[:2] == ("pending", 0)
    status, unknown = call("trail", "--not-found")
    assert status == 0 and [(row["actor"], row["detail"]) for row in unknown["unknown_requests"]] == [
        ("cli-replayer", {"request": "execute", "asked": "approval", "id": "nobody"})
    ]
    for variable in RECOVERY_PASSWORD_VARIABLES.values():
        assert passwords[variable] not in json.dumps([proposal, approval, report, trail, unknown], default=str)
    # Without one of the replayer's three logins nothing is opened, and the missing variable is named.
    less = {name: value for name, value in env.items() if name != "REPLAYER_LEDGER_DB_PASSWORD"}
    assert cli.main(["execute", "--approval", approval["approval_id"]], less) == 3
    assert json.loads(capsys.readouterr().out) == {"not_run": "REPLAYER_LEDGER_DB_PASSWORD is not set"}
