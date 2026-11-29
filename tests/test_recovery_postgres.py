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

from app.db.roles import DESK, INVESTIGATOR, REPLAYER, Database
from app.recovery import __main__ as cli
from app.recovery.model import Approval, AuditEvent
from app.recovery.policy import Refusal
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
    assert ready.trail() == []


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
        "DESK_DB_PASSWORD": passwords["DESK_DB_PASSWORD"],
        "REPLAYER_DB_PASSWORD": passwords["REPLAYER_DB_PASSWORD"],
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
    for secret in (passwords["DESK_DB_PASSWORD"], passwords["REPLAYER_DB_PASSWORD"]):
        assert secret not in json.dumps([proposal, approval, report, trail], default=str)
