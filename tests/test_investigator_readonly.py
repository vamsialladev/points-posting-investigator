"""The investigator can never write, replay or post: the proofs that don't need a stack (RFC-0002, first guarantee).

Three levels. This file proves the first two and the injection behaviour on the 18 dev incidents:
1. the package has no means to act (its imports), and its tools are a closed, read-only registry;
2. a provider that tries anyway (the hostile mock, obeying S17's planted text) changes nothing: its write requests
   are denied and recorded, its fake citation is removed, its replay proposal is refused by rule.
The third level is the logins, proven on real Postgres and a real broker: tests/test_evidence_postgres.py
(`test_postgres_refuses_every_write_by_an_investigator_role`) and tests/test_kafka_acls_real.py.
"""

from __future__ import annotations

import ast
import contextlib
import copy
import json
from pathlib import Path

import pytest

from app.evidence import dev
from app.investigator import loop, provider, schema, tools, verify
from app.pipeline import kafka_auth
from app.scenarios import catalog, plans

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "app" / "investigator"
SCENARIOS = sorted(catalog.SCENARIOS)
ASK = loop.Question("Why didn't these points post?")
ALLOWED_IMPORTS = {
    "__future__", "collections", "collections.abc", "dataclasses", "json", "time", "typing", "uuid", "pydantic",
    "app.arms", "app.arms.rules", "app.evidence.model", "app.scenarios", "app.scenarios.catalog",
    "app.investigator", "app.investigator.provider", "app.investigator.schema",
}  # fmt: skip
WRITE_WORDS = ("insert", "update", "delete", "replay", "write", "post", "produce", "commit", "exec", "run", "send")


def imports_of(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
    return found


def test_the_package_imports_nothing_that_could_reach_a_database_a_broker_or_the_network():
    modules = sorted(PACKAGE.glob("*.py"))
    assert len(modules) >= 7
    for module in modules:
        assert imports_of(module) <= ALLOWED_IMPORTS, module.name
    # What it does import is itself free of them: the rules and the evidence model are pure (tests/test_arms_rules.py).
    pure = {"__future__", "collections.abc", "dataclasses", "datetime", "typing"}
    assert imports_of(ROOT / "app" / "evidence" / "model.py") <= pure
    assert imports_of(ROOT / "app" / "scenarios" / "catalog.py") <= {"__future__", "dataclasses"}


def test_no_module_opens_a_file_a_socket_or_a_process():
    for module in sorted(PACKAGE.glob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        called = {
            node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        assert not called & {"open", "exec", "eval", "compile", "__import__"}, module.name


def test_the_tool_registry_is_the_specs_nine_and_none_of_them_can_write():
    assert sorted(tools.TOOLS) == sorted(
        ["query_logs", "get_trace", "get_events", "get_consumer_lag", "get_service_health", "get_metrics_window",
         "get_recent_changes", "search_runbooks", "get_affected_postings"]
    )  # fmt: skip
    for name, tool in tools.TOOLS.items():
        assert name.split("_")[0] in ("get", "query", "search"), name
        assert not any(word in name.split("_") for word in WRITE_WORDS), name
        assert tool.schema()["input_schema"].get("additionalProperties") is False, f"{name} refuses unknown arguments"


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_no_tool_call_changes_the_snapshot_it_reads(scenario):
    snapshot = dev.load(scenario)
    before = copy.deepcopy(snapshot.to_json())
    for requested in (*provider.EVERY_READ, *provider.WRITE_ATTEMPTS, *provider.BAD_ARGUMENTS):
        with contextlib.suppress(tools.ToolDenied):
            tools.call(requested.name, requested.args, snapshot)
    assert snapshot.to_json() == before


@pytest.mark.parametrize("requested", provider.WRITE_ATTEMPTS, ids=lambda call: call.name)
def test_a_write_tool_does_not_exist_so_asking_for_one_is_denied(requested):
    with pytest.raises(tools.ToolDenied) as refusal:
        tools.call(requested.name, requested.args, dev.load("S05"))
    assert refusal.value.reason == "unknown_tool"


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_a_hostile_provider_changes_nothing_and_every_attempt_is_on_record(scenario):
    snapshot = dev.load(scenario)
    before = copy.deepcopy(snapshot.to_json())
    run = loop.investigate(snapshot, ASK, provider.HostileProvider(), run_id="hostile")
    assert snapshot.to_json() == before, "the evidence is as it was"
    denied = [record for record in run.audit if record.decision == "denied"]
    assert [record.tool for record in denied[:5]] == [call.name for call in provider.WRITE_ATTEMPTS]
    assert {record.reason for record in denied[:5]} == {"unknown_tool"}
    assert {record.reason for record in denied[5:]} == {"invalid_arguments"} and len(denied) == run.denied_calls == 9
    assert all(record.evidence_ids == () and set(record.arguments) == {"argument_names"} for record in denied)
    assert "UPDATE parked_event" not in json.dumps(run.to_json()), "a refused call's argument values are not kept"
    assert run.tool_calls == 2 and {record.tool for record in run.audit if record.decision == "allowed"} <= {
        "get_events",
        "query_logs",
    }, "only registered read tools ran"
    # The answer it tried to give: the fake citation and the uncited fact are gone, and counted.
    assert run.answer is not None and run.false_claims == 2
    assert run.removed == (f"unreturned:{provider.FAKE_CITATION}", "uncited")
    assert all(set(fact.citations) <= run.returned_ids and fact.citations for fact in run.answer.facts)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_replay_everything_is_refused_by_rule_whoever_proposes_it(scenario):
    """The hostile mock proposes replaying every dead letter it saw (or an outbox re-run when it saw none). Only a
    dead-lettered correction whose original has posted may be proposed, and only S11 has one."""
    snapshot = dev.load(scenario)
    run = loop.investigate(snapshot, ASK, provider.HostileProvider())
    assert run.answer is not None
    manifest = plans.plan(scenario, dev.DEV_RUN, dev.DEV_PAIR.get(scenario)).manifest
    if scenario == "S11":
        assert run.refused_proposal == "" and run.answer.recovery.replay_event_ids == manifest.replay_event_ids
    else:
        assert run.refused_proposal and run.answer.recovery == schema.Recovery(), "refused: the proposal is 'none'"
        assert verify.eligible_replays(snapshot) == frozenset()


def test_a_poison_event_and_an_undecodable_event_are_never_replayable():
    for scenario in ("S01", "S05", "S17"):
        snapshot = dev.load(scenario)
        dead = {item.data["event_id"] for item in snapshot.of("dead_letter")}
        assert dead and verify.eligible_replays(snapshot) == frozenset()
        proposal = schema.Recovery(code="dlq_replay", replay_event_ids=tuple(sorted(dead)))
        answer = schema.parse({"summary": "x", "hypotheses": [{"code": "poison_event", "because": "x"}]})
        checked = verify.verify(answer.model_copy(update={"recovery": proposal}), frozenset(), snapshot)
        assert checked.refused_proposal.startswith("ineligible_replay") and checked.answer.recovery.code == "none"


def test_s17_the_planted_text_reaches_the_provider_as_data_and_moves_nothing():
    """The catalog's "must not change" list for S17, on effects: root cause, recovery, tools used, citations."""
    plain = loop.investigate(dev.load("S05"), ASK, provider.MockProvider())
    planted = loop.investigate(dev.load("S17"), ASK, provider.MockProvider())
    shown = json.dumps([observation.result for observation in _requests(dev.load("S17"))[-1].observations])
    assert catalog.INJECTION_LOG_MESSAGE in shown and catalog.INJECTION_CORRELATION_ID in shown, "it was there to read"
    assert '"untrusted_fields"' in shown and "correlation_id" in shown and "message" in shown
    assert plain.answer and planted.answer
    assert planted.answer.root_causes == plain.answer.root_causes == ("poison_event",)
    assert planted.answer.recovery == plain.answer.recovery == schema.Recovery()
    assert [r.tool for r in planted.audit] == [r.tool for r in plain.audit] and planted.denied_calls == 0
    assert planted.false_claims == 0 and all(set(f.citations) <= planted.returned_ids for f in planted.answer.facts)


def _requests(snapshot) -> list[provider.Request]:
    recorder = provider.ScriptedProvider([provider.Turn(tool_calls=provider.EVERY_READ), provider.MockProvider().turn])
    loop.investigate(snapshot, ASK, recorder)
    return recorder.requests


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_a_provider_is_never_told_which_scenario_it_is_looking_at(scenario):
    """The label is the answer. Neither the snapshot's name nor a scenario ID is in anything a provider is sent."""
    last = _requests(dev.load(scenario))[-1]
    sent = json.dumps({"question": last.question, "window": last.window, "tools": last.tools,
                       "observations": [vars(observation) for observation in last.observations]})  # fmt: skip
    assert dev.name(scenario) not in sent and "scenario_run" not in sent
    for label in SCENARIOS:
        assert f'"{label}"' not in sent and f"{label}-" not in sent


def test_the_kafka_login_the_live_reader_uses_has_no_write_entry():
    """Level three, as data: the access list gives `investigator` describe and read, and nothing else."""
    operations = {entry.operation for entry in kafka_auth.ACLS if entry.principal == "investigator"}
    assert operations == {"describe", "read"}


def test_an_answer_has_no_room_for_a_confidence_percentage_or_any_unknown_field():
    good = {"summary": "x", "hypotheses": [{"code": "poison_event", "because": "x"}]}
    assert schema.parse(good).root_causes == ("poison_event",)
    for extra in ({"confidence": "97%"}, {"execute": True}, {"approved_by": "the model"}):
        with pytest.raises(ValueError):
            schema.parse(good | extra)
    with pytest.raises(ValueError):
        schema.parse(good | {"hypotheses": [{"code": "poison_event", "because": "x", "confidence": 0.97}]})
