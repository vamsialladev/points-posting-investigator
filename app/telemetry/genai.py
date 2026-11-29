"""OpenTelemetry spans for an investigator run, named after the GenAI semantic conventions (OBS-07, ADR-0026).

One span tree per run:

    invoke_agent points-posting-investigator        INTERNAL   the whole run
      chat <model>                                  CLIENT     one provider turn
      execute_tool <tool>                           INTERNAL   one tool request, allowed or denied

**Stability, checked 2026-11-29:** the GenAI conventions are marked "Development" (not stable) in their official
repository, open-telemetry/semantic-conventions-genai, where they moved from the main semantic-conventions
repository. Attribute names may change. The names used here are in one place, `ATTRIBUTES` below, and a test pins
the span tree, so a rename is a one-file change.

**Nothing sensitive goes on a span:** no prompt, no argument value, no tool result, no answer text, no member
number. The conventions' content attributes (`gen_ai.input.messages`, `gen_ai.tool.call.arguments` and the like)
are opt-in there and are never set here. A tool name outside the registry arrives as "(unregistered)".

Export: nothing leaves the process unless `OTEL_EXPORTER_OTLP_ENDPOINT` is set (`provider_from_env`). The
Collector, Tempo and dashboards are Milestone 4.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

from app.investigator import observe

SERVICE_NAME = "points-posting-investigator"
CONVENTIONS_STATUS = "Development"  # as published on 2026-11-29; see the module text
ENDPOINT_VARIABLE = "OTEL_EXPORTER_OTLP_ENDPOINT"

# What the loop reports -> the attribute it becomes. `gen_ai.*` and `error.type` are the conventions' names;
# `investigator.*` are this application's own, for what the conventions have no name for.
ATTRIBUTES = {
    "provider": "gen_ai.provider.name",
    "model": "gen_ai.request.model",
    "input_tokens": "gen_ai.usage.input_tokens",
    "output_tokens": "gen_ai.usage.output_tokens",
    "tool": "gen_ai.tool.name",
    "run_id": "investigator.run_id",
    "prompt_version": "investigator.prompt_version",
    "step": "investigator.step",
    "stop_reason": "investigator.stop_reason",
    "steps": "investigator.steps",
    "tool_calls": "investigator.tool_calls",
    "denied_calls": "investigator.denied_calls",
    "tool_requests": "investigator.tool_requests",
    "answered": "investigator.answered",
    "decision": "investigator.tool.decision",
    "evidence_items": "investigator.tool.evidence_items",
    "available": "investigator.tool.available",
}
KINDS = {
    observe.INVOKE_AGENT: SpanKind.INTERNAL,
    observe.CHAT: SpanKind.CLIENT,
    observe.EXECUTE_TOOL: SpanKind.INTERNAL,
}


def _named(reported: Mapping[str, Any]) -> dict[str, Any]:
    """Only known keys, only scalars: anything else the loop might one day report is dropped, not exported."""
    return {
        ATTRIBUTES[key]: value
        for key, value in reported.items()
        if key in ATTRIBUTES and isinstance(value, str | bool | int | float)
    }


class SpanObserver:
    """Turns one run's reports into spans. Use one instance per run: it remembers the run's span as the parent."""

    def __init__(self, provider: TracerProvider) -> None:
        self.tracer = provider.get_tracer("app.telemetry.genai")
        self.run: Span | None = None

    def start(self, operation: str, attributes: Mapping[str, Any]) -> Any:
        if operation not in KINDS:
            return None
        if operation == observe.INVOKE_AGENT:
            name, extra = f"{operation} {observe.AGENT_NAME}", {"gen_ai.agent.name": observe.AGENT_NAME}
        elif operation == observe.CHAT:
            name, extra = f"{operation} {attributes.get('model', '')}".strip(), {}
        else:
            name, extra = f"{operation} {attributes.get('tool', '')}".strip(), {"gen_ai.tool.type": "function"}
        parent = trace.set_span_in_context(self.run) if self.run is not None else None
        span = self.tracer.start_span(
            name,
            context=parent,
            kind=KINDS[operation],
            attributes={"gen_ai.operation.name": operation, **extra, **_named(attributes)},
        )
        if operation == observe.INVOKE_AGENT:
            self.run = span
        return span

    def end(self, token: Any, attributes: Mapping[str, Any], error: str = "") -> None:
        if not isinstance(token, Span):
            return
        token.set_attributes(_named(attributes))
        if error:
            token.set_attribute("error.type", error)
            token.set_status(Status(StatusCode.ERROR, error))
        token.end()
        if token is self.run:
            self.run = None


def tracer_provider(exporter: SpanExporter | None = None) -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE_NAME}))
    if exporter is not None:
        provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def provider_from_env(env: Mapping[str, str]) -> TracerProvider | None:
    """A provider that exports over OTLP/HTTP when the endpoint is set, and None when it isn't: no endpoint, no
    export and no spans. The exporter reads the endpoint and headers from the standard variables itself."""
    if not env.get(ENDPOINT_VARIABLE, "").strip():
        return None
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    return tracer_provider(OTLPSpanExporter(endpoint=env[ENDPOINT_VARIABLE].rstrip("/") + "/v1/traces"))
