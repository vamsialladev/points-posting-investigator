"""The run records, without a database: what a row holds, and that the code that writes them can only insert."""

from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path

import pytest

from app.evidence import dev
from app.investigator import loop, provider
from app.records import store, tables

ROOT = Path(__file__).resolve().parents[1]
ASK = loop.Question("Why didn't these points post?", stay_id="BR-0700")


def test_a_run_row_holds_everything_ai_08_names_and_is_plain_json():
    snapshot = dev.load("S05")
    run = loop.investigate(snapshot, ASK, provider.MockProvider(), run_id="r-1")
    row = store.run_row(run, ASK, snapshot)
    assert set(row) == {column.name for column in tables.investigation_run.columns} - {"recorded_at"}
    assert (row["provider"], row["model"], row["prompt_version"]) == (
        "mock",
        "deterministic-mock-1",
        run.prompt_version,
    )
    assert row["tools"] == list(run.tools) and row["stop_reason"] == "diagnosis"
    assert (row["input_tokens"], row["output_tokens"], row["cost_usd"]) == (0, 0, 0.0) and row["duration_ms"] >= 0
    assert row["question"] == {"text": ASK.text, "stay_id": "BR-0700"}
    assert (row["evidence_since"], row["evidence_taken_at"]) == (snapshot.since, snapshot.taken_at)
    assert row["answer"] is not None and row["fallback"] is None
    calls = store.tool_rows(run)
    assert [call["position"] for call in calls] == list(range(len(run.audit))) and len(calls) == 8
    assert set(calls[0]) == {column.name for column in tables.tool_call.columns} - {"id"}
    json.dumps([row, calls])  # nothing but JSON types reaches the driver


def test_a_denied_request_row_has_argument_names_only():
    run = loop.investigate(dev.load("S17"), ASK, provider.HostileProvider(), run_id="r-2")
    denied = [call for call in store.tool_rows(run) if call["decision"] == "denied"]
    assert len(denied) == 9 and all(set(call["arguments"]) == {"argument_names"} for call in denied)
    assert "UPDATE parked_event" not in json.dumps(store.tool_rows(run))


def test_the_engine_is_for_the_recorder_role_and_is_refused_without_its_password():
    with pytest.raises(ValueError, match="RECORDER_DB_PASSWORD is not set"):
        store.engine_from_env({})
    engine = store.engine_from_env({"RECORDER_DB_PASSWORD": "fake-recorder-pw", "DB_PREFIX": "test_"})
    assert (engine.url.username, engine.url.database) == ("test_investigator_recorder", "test_investigator")
    assert "fake-recorder-pw" not in str(engine.url) and "fake-recorder-pw" not in repr(engine)


def test_the_code_that_stores_runs_builds_no_statement_but_insert():
    """A second guard behind the grants: `app/records/` never names UPDATE, DELETE or raw SQL."""
    for module in sorted((ROOT / "app" / "records").glob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        names |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
        assert not names & {"update", "delete", "text", "select", "truncate"}, module.name
    assert all(table.implicit_returning is False for table in tables.metadata.tables.values())


def test_a_missing_answer_is_stored_as_sql_null_not_as_json_null():
    """Without `none_as_null`, None becomes the JSON value `null`, which Postgres counts as NOT NULL: the
    "answer or fallback, exactly one" check then refused every run (the first real-database run of PR #25)."""
    for name in ("answer", "fallback"):
        assert tables.investigation_run.c[name].type.none_as_null is True, name


def test_the_migration_and_the_loop_agree_on_the_stop_reasons():
    path = ROOT / "migrations" / "investigator" / "versions" / "0001_run_records.py"
    spec = importlib.util.spec_from_file_location("run_records_migration", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.STOP_REASONS == loop.STOP_REASONS
