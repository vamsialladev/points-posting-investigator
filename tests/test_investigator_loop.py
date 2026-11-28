"""The investigator's tools, verifier and bounded loop (spec E2 to E4, E6). Offline, on the dev snapshots.

Every stop condition has its own test. A fake clock makes the deadline and the tool timeout deterministic.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from app.arms import rules
from app.evidence import dev
from app.evidence.model import UNTRUSTED
from app.investigator import loop, prompt, provider, schema, tools, verify
from app.investigator.provider import ProviderUnavailable, ScriptedProvider, ToolCall, Turn, Usage
from app.pipeline import topics
from app.scenarios import catalog

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = sorted(catalog.SCENARIOS)
ASK = loop.Question("Why didn't these points post?", member_number="GR-30205")
READ_DLQ = Turn(tool_calls=(ToolCall("get_events", {"topic": "stay.checked_out.dlq"}),))
POISON = {"summary": "A poison event.", "hypotheses": [{"code": "poison_event", "because": "422 five times"}]}


class Clock:
    def __init__(self, step: float = 0.0) -> None:
        self.now, self.step = 0.0, step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


# --- tools ---------------------------------------------------------------------------------------------------------


def test_the_topic_names_the_tools_accept_are_the_pipelines():
    accepted = tools.GetEvents.model_json_schema()["properties"]["topic"]["enum"]
    assert sorted(accepted) == sorted([topics.CHECKED_OUT, topics.POINTS_POSTED, topics.DLQ])


def test_get_events_returns_headers_and_ids_and_never_a_payload():
    result, arguments = tools.call("get_events", {"topic": topics.DLQ}, dev.load("S05"))
    (item,) = result.items
    assert arguments == {"topic": topics.DLQ, "limit": tools.DEFAULT_LIMIT}
    assert item.kind == "dead_letter" and item.data["error_class"] == "ledger_rejected_422"
    assert not {"value", "raw_value", "raw_key", "room_rate_cents", "payload"} & set(item.data)
    shown = result.to_json()
    assert shown["counts_by_error_class"] == {"ledger_rejected_422": 1} and shown["evidence"][0]["id"] == item.id
    assert shown["untrusted_fields"] == sorted(UNTRUSTED)


def test_filters_narrow_and_the_limit_bounds_and_says_so():
    snapshot = dev.load("S14")
    everything, _ = tools.call("get_affected_postings", {"limit": 200}, snapshot)
    assert everything.matched == len(everything.items) == 120 and not everything.truncated, "40 of each of 3 tables"
    few, _ = tools.call("get_affected_postings", {"limit": 5}, snapshot)
    assert len(few.items) == 5 and few.truncated and few.matched == everything.matched
    member = few.items[0].data["member_number"]
    mine, _ = tools.call("get_affected_postings", {"member_number": member, "tables": ["posting"]}, snapshot)
    assert mine.items and all(i.kind == "posting" and i.data["member_number"] == member for i in mine.items)
    logs, _ = tools.call("query_logs", {"service": "posting", "level": "INFO"}, snapshot)
    assert logs.items and all(i.data["level"] == "INFO" for i in logs.items)
    assert tools.call("query_logs", {"service": "nobody"}, snapshot)[0].items == ()
    assert len(tools.call("get_consumer_lag", {}, snapshot)[0].items) == 3
    health, _ = tools.call("get_service_health", None, dev.load("S18"))
    assert ("postings_dropped", "firing") in [(i.data["rule"], i.data["state"]) for i in health.items]
    assert len(tools.call("get_recent_changes", {"service": "posting"}, dev.load("S12"))[0].items) == 1
    asked, _ = tools.call("get_affected_postings", {"tables": ["question"]}, dev.load("S16"))
    assert [i.kind for i in asked.items] == ["question"]


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("get_metrics_window", {"metric": "posting_parked_open"}),
        ("get_trace", {"trace_id": "abc"}),
        ("search_runbooks", {"query": "replay"}),
    ],
)
def test_telemetry_that_is_not_stored_yet_is_reported_as_missing_not_invented(name, arguments):
    result, _ = tools.call(name, arguments, dev.load("S05"))
    assert result.available is False and result.items == () and result.reason == tools.NOT_STORED


@pytest.mark.parametrize(
    ("name", "arguments", "reason"),
    [
        ("get_events", {"topic": "__consumer_offsets"}, "invalid_arguments"),
        ("get_events", {}, "invalid_arguments"),
        ("get_events", {"topic": topics.DLQ, "limit": 0}, "invalid_arguments"),
        ("get_events", {"topic": topics.DLQ, "limit": tools.MAX_LIMIT + 1}, "invalid_arguments"),
        ("get_affected_postings", {"member_number": "GR-1' OR '1'='1"}, "invalid_arguments"),
        ("get_affected_postings", {"tables": ["credits; DROP TABLE posting"]}, "invalid_arguments"),
        ("get_metrics_window", {"metric": "x", "minutes": 100_000}, "invalid_arguments"),
        ("query_logs", {"level": "TRACE"}, "invalid_arguments"),
        ("query_logs", ["positional"], "invalid_arguments"),
        ("QUERY_LOGS", {}, "unknown_tool"),
        (None, {}, "unknown_tool"),
        (42, {}, "unknown_tool"),
    ],
)
def test_a_call_that_does_not_fit_is_denied_before_anything_runs(name, arguments, reason):
    with pytest.raises(tools.ToolDenied) as refusal:
        tools.call(name, arguments, dev.load("S05"))
    assert refusal.value.reason == reason


# --- the answer and the verifier -----------------------------------------------------------------------------------


def test_the_answer_schema_uses_the_closed_lists_and_ranks_without_numbers():
    assert schema.ABSTAIN in catalog.ROOT_CAUSES
    bad = [
        POISON | {"hypotheses": [{"code": "gremlins", "because": "x"}]},
        POISON | {"hypotheses": []},
        POISON | {"hypotheses": [POISON["hypotheses"][0]] * 2},
        POISON | {"hypotheses": [{"code": schema.ABSTAIN, "because": "x"}]},  # abstains without naming what is missing
        POISON | {"recovery": {"code": "reboot_everything"}},
        POISON | {"recovery": {"code": "dlq_replay"}},  # names no message
        POISON | {"recovery": {"code": "none", "replay_event_ids": ["e-1"]}},
        POISON | {"recovery": {"code": "dlq_replay", "replay_event_ids": ["e-1", "e-1"]}},
        POISON | {"summary": ""},
    ]
    for raw in bad:
        with pytest.raises(ValueError):
            schema.parse(raw)
    abstain = schema.parse(
        {"summary": "x", "hypotheses": [{"code": schema.ABSTAIN, "because": "x"}], "missing_evidence": ["the export"]}
    )
    assert abstain.root_causes == (schema.ABSTAIN,) and abstain.recovery.code == "none"


def test_the_verifier_keeps_only_statements_that_cite_returned_evidence():
    snapshot = dev.load("S05")
    answer = schema.parse(
        POISON
        | {
            "facts": [
                {"statement": "kept", "citations": ["dead_letter:a"]},
                {"statement": "one bad id spoils it", "citations": ["dead_letter:a", "log:404"]},
                {"statement": "no citation"},
            ],
            "timeline": [
                {"at": "14:00", "statement": "kept", "citations": ["dead_letter:a"]},
                {
                    "at": "14:01",
                    "statement": "in the snapshot, but no tool returned it",
                    "citations": [snapshot.items[0].id],
                },
            ],
        }
    )
    checked = verify.verify(answer, frozenset({"dead_letter:a"}), snapshot)
    assert [fact.statement for fact in checked.answer.facts] == ["kept"]
    assert [entry.statement for entry in checked.answer.timeline] == ["kept"]
    assert checked.false_claims == 3
    assert checked.removed == ("unreturned:log:404", "uncited", f"unreturned:{snapshot.items[0].id}"[:91])
    assert checked.answer.hypotheses == answer.hypotheses, (
        "the verifier removes claims; it never rewrites the diagnosis"
    )


def test_the_proposal_gate():
    s11, s05 = dev.load("S11"), dev.load("S05")
    (correction,) = verify.eligible_replays(s11)

    def proposing(recovery: dict, snapshot) -> verify.Verified:
        return verify.verify(schema.parse(POISON | {"recovery": recovery}), frozenset(), snapshot)

    assert proposing({"code": "dlq_replay", "replay_event_ids": [correction]}, s11).refused_proposal == ""
    widened = proposing({"code": "dlq_replay", "replay_event_ids": [correction, "e-other"]}, s11)
    assert widened.refused_proposal == "ineligible_replay:1_of_2" and widened.answer.recovery.replay_event_ids == ()
    assert proposing({"code": "outbox_rerun"}, s05).refused_proposal == "no_dead_outbox_rows"
    assert proposing({"code": "consumer_pause_resume"}, s05).refused_proposal == ""
    assert proposing({"code": "none"}, s05).refused_proposal == ""


# --- the loop: one test per stop condition ------------------------------------------------------------------------


def test_stop_diagnosis_a_valid_answer_with_the_run_fully_described():
    run = loop.investigate(dev.load("S05"), ASK, provider.MockProvider(), run_id="r-1", clock=Clock(0.001))
    assert run.stop_reason == "diagnosis" and run.answer and run.answer.root_causes == ("poison_event",)
    assert run.fallback is None and run.steps == 2 and run.tool_calls == 8 and run.denied_calls == 0
    assert (run.provider, run.model, run.prompt_version) == ("mock", "deterministic-mock-1", prompt.PROMPT_VERSION)
    assert run.tools == tuple(tools.TOOLS) and run.usage == Usage() and run.duration_seconds > 0
    assert [record.step for record in run.audit] == [1] * 8 and all(r.run_id == "r-1" for r in run.audit)
    assert set().union(*(record.evidence_ids for record in run.audit)) == run.returned_ids
    stored = json.loads(json.dumps(run.to_json()))
    assert stored["stop_reason"] == "diagnosis" and stored["answer"]["hypotheses"][0]["code"] == "poison_event"
    assert stored["usage"] == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0} and len(stored["audit"]) == 8


def test_stop_insufficient_evidence_names_what_is_missing():
    run = loop.investigate(
        dev.load("S16"), loop.Question("Where are my points?", stay_id="BR-0700"), provider.MockProvider()
    )
    assert run.stop_reason == "insufficient_evidence" and run.answer
    assert run.answer.root_causes == (schema.ABSTAIN,) and run.answer.missing_evidence == (provider.MOCK_MISSING,)
    assert run.answer.recovery.code == "none"


def test_stop_no_new_evidence_when_turns_keep_asking_for_what_they_already_have():
    scripted = ScriptedProvider([READ_DLQ])
    run = loop.investigate(dev.load("S05"), ASK, scripted)
    assert run.stop_reason == "no_new_evidence" and run.answer is None
    assert run.steps == 3 and len(scripted.requests) == 3, "one turn with new evidence, then two without"


def test_stop_step_limit():
    lag_then_more = [Turn(tool_calls=(call,)) for call in provider.EVERY_READ]
    run = loop.investigate(dev.load("S05"), ASK, ScriptedProvider(lag_then_more), loop.Budget(max_steps=3))
    assert run.stop_reason == "step_limit" and run.steps == 3 and run.answer is None


def test_the_default_budget_is_the_preregistered_one():
    registered = yaml.safe_load((ROOT / "benchmarks" / "thresholds.yaml").read_text(encoding="utf-8"))[
        "h4_cost_and_latency"
    ]
    budget = loop.Budget()
    assert (budget.max_steps, budget.max_cost_usd, budget.deadline_seconds) == (
        registered["max_steps_per_incident"],
        registered["max_cost_usd_per_incident"],
        registered["max_p95_seconds_per_incident"],
    )


def test_stop_token_limit_before_the_next_call():
    costly = Turn(tool_calls=READ_DLQ.tool_calls, usage=Usage(input_tokens=600, output_tokens=500))
    scripted = ScriptedProvider([costly, Turn(answer=POISON)])
    run = loop.investigate(dev.load("S05"), ASK, scripted, loop.Budget(max_tokens=1000))
    assert run.stop_reason == "token_limit" and run.usage.tokens == 1100
    assert len(scripted.requests) == 1, "the provider was not called again once the limit was met"


def test_stop_cost_limit_before_the_next_call():
    costly = Turn(tool_calls=READ_DLQ.tool_calls, usage=Usage(cost_usd=0.05))
    scripted = ScriptedProvider([costly, Turn(answer=POISON)])
    run = loop.investigate(dev.load("S05"), ASK, scripted)
    assert run.stop_reason == "cost_limit" and len(scripted.requests) == 1 and run.answer is None


def test_stop_deadline():
    clock = Clock(step=50.0)  # every look at the clock is 50 s later
    run = loop.investigate(
        dev.load("S05"), ASK, ScriptedProvider([READ_DLQ]), loop.Budget(tool_timeout_seconds=1e9), clock=clock
    )
    assert run.stop_reason == "deadline" and run.answer is None and run.duration_seconds >= 120


def test_stop_cancelled():
    asked = iter([False, True])
    scripted = ScriptedProvider([READ_DLQ])
    run = loop.investigate(dev.load("S05"), ASK, scripted, cancelled=lambda: next(asked))
    assert run.stop_reason == "cancelled" and len(scripted.requests) == 1


@pytest.mark.parametrize(
    "bad_turn",
    [RuntimeError("boom"), Turn(), Turn(answer={"summary": "x", "confidence": "99%"}), Turn(answer="alert noise")],
    ids=["provider_error", "empty_turn", "answer_with_unknown_field", "answer_not_an_object"],
)
def test_stop_repeated_failures(bad_turn):
    scripted = ScriptedProvider([bad_turn])
    run = loop.investigate(dev.load("S05"), ASK, scripted)
    assert run.stop_reason == "repeated_failures" and run.answer is None and len(scripted.requests) == 3
    assert all(not observation.allowed for observation in scripted.requests[-1].observations)


def test_a_slow_tool_counts_as_a_failure_and_its_evidence_is_not_citable():
    clock = Clock(step=3.0)
    run = loop.investigate(
        dev.load("S05"),
        ASK,
        ScriptedProvider([READ_DLQ]),
        loop.Budget(tool_timeout_seconds=2.0, deadline_seconds=1e9),
        clock=clock,
    )
    assert run.stop_reason == "repeated_failures" and run.returned_ids == frozenset()
    assert {record.reason for record in run.audit} == {"timeout"}


def test_one_bad_turn_is_survivable():
    scripted = ScriptedProvider([Turn(answer={"nonsense": 1}), READ_DLQ, Turn(answer=POISON)])
    run = loop.investigate(dev.load("S05"), ASK, scripted)
    assert run.stop_reason == "diagnosis" and run.steps == 3
    assert scripted.requests[1].observations[0].reason.startswith("invalid_answer:")


def test_stop_provider_unavailable_returns_the_rules_report_labelled_as_fallback():
    """Spec E6: with the model unavailable there is still a correlation report. It is the rules', not an answer."""
    snapshot = dev.load("S11")
    run = loop.investigate(snapshot, ASK, ScriptedProvider([ProviderUnavailable("no route")]))
    assert run.stop_reason == "provider_unavailable" and run.answer is None and run.tool_calls == 0
    assert run.fallback == json.loads(json.dumps(rules.diagnose(snapshot).to_json()))
    assert run.fallback["root_causes"] == ["correction_before_original"] and run.fallback["recovery"] == "dlq_replay"


def test_every_stop_reason_has_a_test_in_this_file():
    source = Path(__file__).read_text(encoding="utf-8")
    for reason in loop.STOP_REASONS:
        assert f"def test_stop_{reason}" in source, reason


# --- the mock provider on the 18 dev incidents --------------------------------------------------------------------


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_the_mock_gives_the_rules_answer_through_the_tools_with_every_claim_cited(scenario):
    snapshot = dev.load(scenario)
    run = loop.investigate(snapshot, loop.Question("What happened?"), provider.MockProvider())
    expected = rules.diagnose(snapshot)
    assert run.answer is not None and run.false_claims == 0 and run.refused_proposal == "" and run.denied_calls == 0
    assert run.answer.root_causes == expected.root_causes
    assert run.answer.recovery.code == expected.recovery
    assert run.answer.recovery.replay_event_ids == expected.replay_event_ids
    assert run.answer.affected_members == expected.affected_members
    assert all(fact.citations and set(fact.citations) <= run.returned_ids for fact in run.answer.facts)
    assert run.returned_ids <= snapshot.ids()


def test_a_provider_is_given_the_versioned_prompt_the_tool_schemas_and_only_what_was_asked():
    scripted = ScriptedProvider([READ_DLQ, Turn(answer=POISON)])
    loop.investigate(dev.load("S05"), ASK, scripted)
    first, second = scripted.requests
    assert first.prompt_version == prompt.PROMPT_VERSION and first.system == prompt.SYSTEM
    assert "DATA" in prompt.SYSTEM and "insufficient_evidence" in prompt.SYSTEM
    assert [spec["name"] for spec in first.tools] == list(tools.TOOLS) and first.observations == ()
    assert first.question == {"text": ASK.text, "member_number": "GR-30205"} and first.steps_left == 11
    assert [observation.tool for observation in second.observations] == ["get_events"]
