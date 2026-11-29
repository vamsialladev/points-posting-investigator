"""The span tree of a run, asserted with the in-memory exporter (RFC-0002 "Observability", OBS-07, ADR-0026).

The GenAI semantic conventions are in "Development" status, so the names below may change upstream. This file is
where a rename would show.
"""

from __future__ import annotations

import json
import re

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode

from app.evidence import dev
from app.investigator import loop, observe, provider, tools
from app.scenarios import catalog
from app.telemetry import genai

SCENARIOS = sorted(catalog.SCENARIOS)
ASK = loop.Question("Why didn't these points post?", member_number="GR-30201", stay_id="BR-0700")


def traced(scenario: str, source: provider.Provider, **kwargs):
    exporter = InMemorySpanExporter()
    tracing = TracerProvider()
    tracing.add_span_processor(SimpleSpanProcessor(exporter))
    run = loop.investigate(dev.load(scenario), ASK, source, observer=genai.SpanObserver(tracing), **kwargs)
    return run, list(exporter.get_finished_spans())


def by_operation(spans, operation: str):
    return [span for span in spans if span.attributes["gen_ai.operation.name"] == operation]


def test_one_run_is_one_trace_an_agent_span_with_a_chat_span_per_turn_and_a_tool_span_per_request():
    run, spans = traced("S05", provider.MockProvider(), run_id="r-span")
    (agent,) = by_operation(spans, "invoke_agent")
    chats, used = by_operation(spans, "chat"), by_operation(spans, "execute_tool")
    assert (len(chats), len(used), len(spans)) == (run.steps, run.tool_calls, 11) == (2, 8, 11)
    assert agent.parent is None and {span.context.trace_id for span in spans} == {agent.context.trace_id}
    assert all(span.parent.span_id == agent.context.span_id for span in (*chats, *used))
    assert spans[-1] is agent, "the run's span ends last"

    assert agent.name == "invoke_agent points-posting-investigator" and agent.kind == SpanKind.INTERNAL
    assert dict(agent.attributes) == {
        "gen_ai.operation.name": "invoke_agent",
        "gen_ai.agent.name": "points-posting-investigator",
        "gen_ai.provider.name": "mock",
        "gen_ai.request.model": "deterministic-mock-1",
        "gen_ai.usage.input_tokens": 0,
        "gen_ai.usage.output_tokens": 0,
        "investigator.run_id": "r-span",
        "investigator.prompt_version": run.prompt_version,
        "investigator.stop_reason": "diagnosis",
        "investigator.steps": 2,
        "investigator.tool_calls": 8,
        "investigator.denied_calls": 0,
        "investigator.answered": True,
    }
    assert {chat.name for chat in chats} == {"chat deterministic-mock-1"} and chats[0].kind == SpanKind.CLIENT
    assert [chat.attributes["investigator.tool_requests"] for chat in chats] == [8, 0]
    assert [chat.attributes["investigator.answered"] for chat in chats] == [False, True]
    assert all(chat.attributes["gen_ai.provider.name"] == "mock" for chat in chats)
    assert [span.name for span in used] == [f"execute_tool {record.tool}" for record in run.audit]
    for span, record in zip(used, run.audit, strict=True):
        assert span.kind == SpanKind.INTERNAL and span.attributes["gen_ai.tool.name"] == record.tool
        assert span.attributes["gen_ai.tool.type"] == "function"
        assert span.attributes["investigator.tool.decision"] == "allowed"
        assert span.attributes["investigator.tool.evidence_items"] == len(record.evidence_ids)
    assert all(span.status.status_code != StatusCode.ERROR for span in spans)


def test_every_reported_key_has_an_attribute_name_and_the_operations_are_the_conventions_three():
    assert set(genai.KINDS) == set(observe.OPERATIONS) == {"invoke_agent", "chat", "execute_tool"}
    assert genai.CONVENTIONS_STATUS == "Development", "not stable: see app/telemetry/genai.py"
    names = set(genai.ATTRIBUTES.values())
    assert len(names) == len(genai.ATTRIBUTES)
    assert all(name.startswith(("gen_ai.", "investigator.")) for name in names)
    # The conventions' opt-in content attributes are never produced.
    assert not names & {
        "gen_ai.input.messages",
        "gen_ai.output.messages",
        "gen_ai.system_instructions",
        "gen_ai.tool.definitions",
        "gen_ai.tool.call.arguments",
        "gen_ai.tool.call.result",
        "gen_ai.tool.description",
    }


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_a_denied_request_is_an_error_span_that_never_carries_the_providers_text(scenario):
    run, spans = traced(scenario, provider.HostileProvider())
    used = by_operation(spans, "execute_tool")
    denied = [span for span in used if span.attributes["investigator.tool.decision"] == "denied"]
    assert len(used) == 11 and len(denied) == run.denied_calls == 9
    assert all(span.status.status_code == StatusCode.ERROR for span in denied)
    assert [span.attributes["error.type"] for span in denied] == ["unknown_tool"] * 5 + ["invalid_arguments"] * 4
    # A tool that isn't registered has no name on its span: the name is whatever the provider sent.
    assert {span.name for span in denied[:5]} == {"execute_tool (unregistered)"}
    assert {span.attributes["gen_ai.tool.name"] for span in denied[5:]} <= set(tools.TOOLS)
    exported = json.dumps([[span.name, dict(span.attributes)] for span in spans])
    for requested in provider.WRITE_ATTEMPTS:
        assert requested.name not in exported
    assert "UPDATE parked_event" not in exported and provider.FAKE_CITATION not in exported


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_no_span_carries_a_prompt_an_argument_evidence_or_an_answer(scenario):
    """Names, counts and outcomes only: no member or stay number, no evidence ID, no log text, no question."""
    snapshot = dev.load(scenario)
    run, spans = traced(scenario, provider.MockProvider())
    values = [span.name for span in spans]
    for span in spans:
        assert all(isinstance(value, str | bool | int | float) for value in span.attributes.values())
        values += [value for value in span.attributes.values() if isinstance(value, str)]
    allowed = re.compile(r"[A-Za-z0-9_.() -]{1,64}")
    assert all(allowed.fullmatch(value) for value in values), values
    exported = " ".join(values)
    assert not re.search(r"GR-\d{5}|(BR|ML)-\d{4}", exported) and ASK.text not in exported
    assert catalog.INJECTION_LOG_MESSAGE not in exported and catalog.INJECTION_CORRELATION_ID not in exported
    assert not any(item.id in values for item in snapshot.items)
    assert run.answer is None or run.answer.summary not in exported


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_watching_a_run_does_not_change_it_and_a_broken_observer_is_ignored(scenario):
    class Broken:
        def start(self, operation, attributes):
            raise RuntimeError("telemetry is down")

        def end(self, token, attributes, error=""):
            raise RuntimeError("telemetry is down")

    def comparable(run: loop.Investigation) -> dict:
        document = run.to_json()
        for key in ("duration_seconds", "audit"):
            document.pop(key)
        return document | {"audit": [(r.step, r.tool, r.decision, r.reason, r.evidence_ids) for r in run.audit]}

    snapshot = dev.load(scenario)
    plain = loop.investigate(snapshot, ASK, provider.HostileProvider(), run_id="same")
    watched, spans = traced(scenario, provider.HostileProvider(), run_id="same")
    broken = loop.investigate(snapshot, ASK, provider.HostileProvider(), run_id="same", observer=Broken())
    assert comparable(plain) == comparable(watched) == comparable(broken) and spans


def test_a_provider_that_is_gone_marks_the_chat_and_the_run_as_errors():
    class Gone:
        name, model = "scripted", "none"

        def turn(self, request):
            raise provider.ProviderUnavailable

    run, spans = traced("S05", Gone())
    (chat,), (agent,) = by_operation(spans, "chat"), by_operation(spans, "invoke_agent")
    assert run.stop_reason == "provider_unavailable" and len(spans) == 2
    assert chat.attributes["error.type"] == agent.attributes["error.type"] == "provider_unavailable"
    assert chat.status.status_code == agent.status.status_code == StatusCode.ERROR
    assert agent.attributes["investigator.answered"] is False


def test_nothing_is_exported_unless_the_endpoint_is_set():
    assert genai.provider_from_env({}) is None and genai.provider_from_env({genai.ENDPOINT_VARIABLE: "  "}) is None
    tracing = genai.provider_from_env({genai.ENDPOINT_VARIABLE: "http://127.0.0.1:4318"})
    try:
        assert isinstance(tracing, TracerProvider)
        assert tracing.resource.attributes["service.name"] == "points-posting-investigator"
    finally:
        assert tracing is not None
        tracing.shutdown()  # no span was started, so nothing is sent
