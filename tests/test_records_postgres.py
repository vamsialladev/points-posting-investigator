"""The investigator's run records on real Postgres: stored once, by a role that can only insert (ADR-0026).

Each right is checked as the real `test_investigator_recorder` role, both what is allowed and what is refused.
Rows are read back as the superuser, because no runtime role can read them.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import errors
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import IntegrityError

from app.db.roles import INVESTIGATOR, RECORDER, Database
from app.evidence import dev
from app.investigator import loop, provider
from app.records.store import AlreadyRecorded, RunRecorder
from tests.infra import PREFIX, admin_connect, conninfo, role_url, runtime_connect
from tests.recovery_helpers import RECOVERY_TABLES

pytestmark = pytest.mark.postgres
RECORDS = Database("investigator", PREFIX)
ASK = loop.Question("Why didn't these points post?", member_number="GR-30201")
ONE_READ = provider.Turn(tool_calls=(provider.ToolCall("get_events", {"topic": "stay.checked_out.dlq"}),))


@pytest.fixture
def recorder(admin, passwords, host) -> Iterator[RunRecorder]:
    with admin_connect(admin, RECORDS) as conn:
        # The recovery records refer to runs (Phase 5), so they are emptied together.
        conn.execute(f"TRUNCATE {RECOVERY_TABLES}, tool_call, investigation_run RESTART IDENTITY")
    engine: Engine = create_engine(role_url(RECORDS, passwords, host, RECORDER))
    yield RunRecorder(engine)
    engine.dispose()


def stored(admin, query: str) -> list[tuple]:
    with admin_connect(admin, RECORDS) as conn:
        return conn.execute(query).fetchall()


def test_a_run_and_every_tool_request_are_stored_with_what_the_spec_asks_for(recorder, admin):
    """AI-08: prompt version, model, tools, tokens, latency and stop reason, for every run."""
    snapshot = dev.load("S05")
    run = loop.investigate(snapshot, ASK, provider.MockProvider(), run_id="rec-mock")
    assert recorder.save(run, ASK, snapshot) == len(run.audit) == 8
    (row,) = stored(
        admin,
        "SELECT run_id, provider, model, prompt_version, tools, question, evidence_items, stop_reason, steps,"
        " tool_calls, denied_calls, input_tokens, output_tokens, cost_usd, duration_ms >= 0, answer, fallback,"
        " recorded_at IS NOT NULL FROM investigation_run",
    )
    assert row[:4] == ("rec-mock", "mock", "deterministic-mock-1", run.prompt_version)
    assert row[4] == list(run.tools) and len(row[4]) == 9
    assert row[5] == {"text": ASK.text, "member_number": "GR-30201"}
    assert row[6:14] == (len(snapshot.items), "diagnosis", 2, 8, 0, 0, 0, 0.0) and row[14] is True
    assert row[15]["hypotheses"][0]["code"] == "poison_event" and row[16] is None and row[17] is True
    calls = stored(admin, "SELECT position, step, tool, decision, evidence_ids FROM tool_call ORDER BY position")
    assert [call[0] for call in calls] == list(range(8))
    assert [(call[2], call[3]) for call in calls] == [(record.tool, "allowed") for record in run.audit]
    assert {eid for call in calls for eid in call[4]} == set(run.returned_ids)


def test_a_denied_request_is_stored_without_its_argument_values(recorder, admin):
    snapshot = dev.load("S17")
    run = loop.investigate(snapshot, ASK, provider.HostileProvider(), run_id="rec-hostile")
    assert recorder.save(run, ASK, snapshot) == len(run.audit) == 11
    denied = stored(admin, "SELECT tool, reason, arguments, evidence_ids FROM tool_call WHERE decision = 'denied'")
    assert len(denied) == 9 and {row[1] for row in denied} == {"unknown_tool", "invalid_arguments"}
    assert all(set(row[2]) == {"argument_names"} and row[3] == [] for row in denied)
    everything = str(stored(admin, "SELECT * FROM tool_call")) + str(stored(admin, "SELECT * FROM investigation_run"))
    assert "UPDATE parked_event" not in everything, "what a refused call carried is not kept"
    assert stored(admin, "SELECT false_claims, removed, denied_calls FROM investigation_run") == [
        (2, [f"unreturned:{provider.FAKE_CITATION}", "uncited"], 9)
    ]


def test_a_run_with_one_tool_request_and_no_answer_is_stored_with_the_rules_fallback(recorder, admin):
    """One tool row is the single-row insert that once asked for RETURNING and was refused for an insert-only role
    (verification log, M3 Phase 2). It must work as the real role."""

    class Gone:
        name, model = "scripted", "none"

        def __init__(self) -> None:
            self.turns = 0

        def turn(self, request: provider.Request) -> provider.Turn:
            self.turns += 1
            if self.turns > 1:
                raise provider.ProviderUnavailable
            return ONE_READ

    snapshot = dev.load("S05")
    run = loop.investigate(snapshot, ASK, Gone(), run_id="rec-one")
    assert run.stop_reason == "provider_unavailable" and run.answer is None and len(run.audit) == 1
    assert recorder.save(run, ASK, snapshot) == 1
    assert run.fallback is not None and run.fallback["root_causes"] == ["poison_event"]
    assert stored(admin, "SELECT stop_reason, answer IS NULL, fallback -> 'root_causes' FROM investigation_run") == [
        ("provider_unavailable", True, ["poison_event"])
    ]
    assert stored(admin, "SELECT count(*) FROM tool_call") == [(1,)]


def test_a_run_is_stored_once_and_a_second_save_changes_nothing(recorder, admin):
    snapshot = dev.load("S05")
    run = loop.investigate(snapshot, ASK, provider.MockProvider(), run_id="rec-twice")
    recorder.save(run, ASK, snapshot)
    edited = dataclasses.replace(run, stop_reason="insufficient_evidence")
    with pytest.raises(AlreadyRecorded):
        recorder.save(edited, ASK, snapshot)
    assert stored(admin, "SELECT stop_reason FROM investigation_run") == [("diagnosis",)]
    assert stored(admin, "SELECT count(*) FROM tool_call") == [(8,)]


def test_a_run_and_its_tool_requests_are_stored_together_or_not_at_all(recorder, admin):
    snapshot = dev.load("S05")
    run = loop.investigate(snapshot, ASK, provider.MockProvider(), run_id="rec-broken")
    bad = dataclasses.replace(run.audit[-1], decision="maybe")  # refused by the table's check, on the last row
    with pytest.raises(IntegrityError):
        recorder.save(dataclasses.replace(run, audit=(*run.audit[:-1], bad)), ASK, snapshot)
    assert stored(admin, "SELECT count(*) FROM investigation_run") == [(0,)]
    assert stored(admin, "SELECT count(*) FROM tool_call") == [(0,)]


def test_the_database_refuses_a_stop_reason_it_does_not_know_and_a_run_with_both_or_neither_result(recorder):
    snapshot = dev.load("S05")
    run = loop.investigate(snapshot, ASK, provider.MockProvider(), run_id="rec-check")
    for wrong in (
        dataclasses.replace(run, stop_reason="because"),
        dataclasses.replace(run, fallback={"arm": "rules"}),  # an answer and a fallback
        dataclasses.replace(run, answer=None),  # neither
    ):
        with pytest.raises(IntegrityError):
            recorder.save(wrong, ASK, snapshot)


@pytest.mark.parametrize("table", ["investigation_run", "tool_call"])
def test_postgres_refuses_the_recorder_everything_but_an_insert(recorder, passwords, host, table):
    snapshot = dev.load("S05")
    recorder.save(loop.investigate(snapshot, ASK, provider.MockProvider(), run_id="rec-rights"), ASK, snapshot)
    with runtime_connect(RECORDS, passwords, host, RECORDER) as conn:
        for statement in (
            f"SELECT * FROM {table}",
            f"SELECT count(*) FROM {table}",
            f"UPDATE {table} SET run_id = 'x'",
            f"DELETE FROM {table}",
            f"TRUNCATE {table} CASCADE",
            f"DROP TABLE {table} CASCADE",
            f"ALTER TABLE {table} ADD COLUMN extra text",
        ):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(statement)
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("CREATE TABLE elsewhere (id int)")


def test_no_other_runtime_role_can_connect_to_the_records_and_the_recorder_can_connect_nowhere_else(passwords, host):
    """The investigator's read-only logins can't read their own runs' records; the recorder can't read evidence."""
    for base in ("posting", "ledger", "ops"):
        database = Database(base, PREFIX)
        reader = conninfo(role_url(database, passwords, host, INVESTIGATOR)) | {"dbname": RECORDS.name}
        with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
            psycopg.connect(**reader)
        writer = conninfo(role_url(RECORDS, passwords, host, RECORDER)) | {"dbname": database.name}
        with pytest.raises(psycopg.OperationalError, match="permission denied for database"):
            psycopg.connect(**writer)
