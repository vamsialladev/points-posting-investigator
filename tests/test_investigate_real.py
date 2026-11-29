"""`python -m app.investigate` on the real stack: read-only logins in, one stored run out, nothing else changed.

It runs against the compose stack's own databases and broker (no `test_` prefix), like the scenario tests. The
run is stored through `investigator_recorder` and read back here as the superuser, because no runtime role can.
"""

from __future__ import annotations

import json
import os
import uuid

import psycopg
import pytest
from sqlalchemy.engine import make_url

from app import investigate
from app.db.bootstrap import conninfo
from app.investigator import loop
from app.records.store import RunRecorder, engine_from_env

pytestmark = [pytest.mark.postgres, pytest.mark.kafka]
LOGINS = ("INVESTIGATOR_DB_PASSWORD", "KAFKA_INVESTIGATOR_PASSWORD", "RECORDER_DB_PASSWORD")
PIPELINE_COUNTS = {
    "posting": ("posting", "outbox", "parked_event", "skipped_event"),
    "ledger": ("credits",),
    "ops": ("change_event", "member_question", "runbook_section"),  # logs and alert rows grow on their own
}


@pytest.fixture(scope="module")
def stack_env(effects) -> dict[str, str]:
    missing = [name for name in LOGINS if not os.environ.get(name)]
    if missing:
        pytest.skip(f"{', '.join(missing)} not set: the stack's read-only and recorder logins are needed")
    admin = make_url(os.environ["TEST_DATABASE_URL"])
    return {
        **{name: os.environ[name] for name in LOGINS},
        "POSTGRES_HOST": admin.host or "127.0.0.1",
        "POSTGRES_PORT": str(admin.port or 5432),
        "KAFKA_BOOTSTRAP_SERVERS": os.environ["TEST_KAFKA_BOOTSTRAP_SERVERS"],
        "SCHEMA_REGISTRY_URL": os.environ["TEST_SCHEMA_REGISTRY_URL"],
    }


def as_admin(database: str, query: str, *params: object) -> list[tuple]:
    with psycopg.connect(**conninfo(make_url(os.environ["TEST_DATABASE_URL"]), database), autocommit=True) as conn:
        return conn.execute(query, params).fetchall()


def pipeline_rows() -> dict[str, int]:
    return {
        f"{database}.{table}": as_admin(database, f"SELECT count(*) FROM {table}")[0][0]
        for database, names in PIPELINE_COUNTS.items()
        for table in names
    }


def test_the_command_investigates_live_evidence_stores_the_run_and_changes_nothing_else(stack_env, tmp_path, capsys):
    before = pipeline_rows()
    runs_before = as_admin("investigator", "SELECT count(*) FROM investigation_run")[0][0]
    out = tmp_path / "run.json"
    assert investigate.main(["--minutes", "30", "--record", "--out", str(out)], env=stack_env) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    run = report["run"]
    assert report["evidence"]["source"] == "live, read-only" and report["label"].startswith("mock provider")
    assert run["provider"] == "mock" and run["stop_reason"] in ("diagnosis", "insufficient_evidence")
    assert report["stored"] == {"recorded": True, "tool_rows": len(run["audit"])} and run["tool_calls"] >= 6
    assert pipeline_rows() == before, "the pipeline's tables are as they were"

    (row,) = as_admin(
        "investigator",
        "SELECT provider, model, prompt_version, stop_reason, steps, tool_calls, evidence_items, cost_usd"
        " FROM investigation_run WHERE run_id = %s",
        run["run_id"],
    )
    assert row == (
        "mock",
        run["model"],
        run["prompt_version"],
        run["stop_reason"],
        run["steps"],
        run["tool_calls"],
        report["evidence"]["items"],
        0.0,
    )
    calls = as_admin(
        "investigator", "SELECT tool, decision FROM tool_call WHERE run_id = %s ORDER BY position", run["run_id"]
    )
    assert calls == [(record["tool"], record["decision"]) for record in run["audit"]]
    assert as_admin("investigator", "SELECT count(*) FROM investigation_run")[0][0] == runs_before + 1
    for login in LOGINS:
        assert stack_env[login] not in out.read_text(encoding="utf-8") + "".join(capsys.readouterr())


def test_the_same_run_cannot_be_stored_twice_on_the_stack(stack_env):
    snapshot = investigate.live_snapshot(stack_env, 5)
    question = loop.Question(investigate.DEFAULT_QUESTION)
    recorder = RunRecorder(engine_from_env(stack_env))
    run_id = f"test-{uuid.uuid4().hex[:12]}"
    investigate.run(snapshot, question, recorder=recorder, run_id=run_id)
    with pytest.raises(investigate.AlreadyRecorded):
        investigate.run(snapshot, question, recorder=recorder, run_id=run_id)
    assert as_admin("investigator", "SELECT count(*) FROM investigation_run WHERE run_id = %s", run_id) == [(1,)]
    recorder.engine.dispose()
