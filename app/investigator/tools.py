"""The investigator's nine tools (spec E2): typed, read-only, bounded.

Every tool is a view over one evidence snapshot that the read-only logins already took (`app/evidence/`). A tool
can filter and count; it has no connection to anything, so it can't change anything. Arguments are validated with
Pydantic and unknown arguments are refused. Output is bounded: at most `MAX_LIMIT` items, each with its evidence
ID, plus counts. Text written by other systems or people stays in the fields named in `evidence.model.UNTRUSTED`,
already cut to a fixed length: it is data.

Three tools have nothing to read yet and say so instead of inventing telemetry: metrics, traces and runbook search
are stored from Milestone 4 on.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.evidence.model import UNTRUSTED, Evidence, Snapshot

DEFAULT_LIMIT, MAX_LIMIT = 50, 200
Limit = Annotated[int, Field(ge=1, le=MAX_LIMIT)]
Name = Annotated[str, StringConstraints(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_.:/@-]+$")]
Topic = Literal["stay.checked_out", "points.posted", "stay.checked_out.dlq"]
Table = Literal["posting", "outbox", "parked", "skipped", "credit", "question"]
TABLES: tuple[Table, ...] = ("posting", "outbox", "parked", "skipped", "credit", "question")
NOT_STORED = "not stored yet: this telemetry is built in Milestone 4"


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QueryLogs(_Args):
    service: Name | None = None
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] | None = None
    limit: Limit = DEFAULT_LIMIT


class GetEvents(_Args):
    topic: Topic
    event_id: Name | None = None
    member_number: Name | None = None
    limit: Limit = DEFAULT_LIMIT


class GetAffectedPostings(_Args):
    member_number: Name | None = None
    stay_id: Name | None = None
    event_id: Name | None = None
    tables: tuple[Table, ...] = TABLES
    limit: Limit = DEFAULT_LIMIT


class GetRecentChanges(_Args):
    service: Name | None = None
    limit: Limit = DEFAULT_LIMIT


class NoArgs(_Args):
    pass


class GetMetricsWindow(_Args):
    metric: Name
    minutes: Annotated[int, Field(ge=1, le=120)] = 15


class GetTrace(_Args):
    trace_id: Name


class SearchRunbooks(_Args):
    query: Annotated[str, StringConstraints(min_length=1, max_length=200)]


@dataclass(frozen=True)
class ToolResult:
    tool: str
    available: bool
    items: tuple[Evidence, ...] = ()
    matched: int = 0  # how many items matched before the limit
    reason: str = ""  # why nothing can be returned, when `available` is false

    @property
    def truncated(self) -> bool:
        return self.matched > len(self.items)

    def ids(self) -> tuple[str, ...]:
        return tuple(item.id for item in self.items)

    def to_json(self) -> dict[str, Any]:
        """What a provider is shown. Evidence is data: nothing in it is an instruction."""
        counts = Counter(item.kind for item in self.items)
        classes = Counter(str(item.data["error_class"]) for item in self.items if item.data.get("error_class"))
        return {
            "tool": self.tool,
            "available": self.available,
            "reason": self.reason,
            "matched": self.matched,
            "returned": len(self.items),
            "truncated": self.truncated,
            "counts_by_kind": dict(sorted(counts.items())),
            "counts_by_error_class": dict(sorted(classes.items())),
            "untrusted_fields": sorted(UNTRUSTED),
            "evidence": [
                {"id": item.id, "kind": item.kind, "at": item.at, "data": dict(item.data)} for item in self.items
            ],
        }


def _member(item: Evidence) -> Any:
    return item.data.get("member_number") or item.data.get("key") or item.data.get("message_key")


def _bounded(tool: str, items: list[Evidence], limit: int) -> ToolResult:
    return ToolResult(tool, True, tuple(items[:limit]), len(items))


def _query_logs(snapshot: Snapshot, args: QueryLogs) -> ToolResult:
    items = [
        item
        for item in snapshot.of("log")
        if (args.service is None or item.data.get("service") == args.service)
        and (args.level is None or item.data.get("level") == args.level)
    ]
    return _bounded("query_logs", items, args.limit)


def _get_events(snapshot: Snapshot, args: GetEvents) -> ToolResult:
    items = [
        item
        for item in (*snapshot.of("event"), *snapshot.of("dead_letter"))
        if item.data.get("topic") == args.topic
        and (args.event_id is None or item.data.get("event_id") == args.event_id)
        and (args.member_number is None or _member(item) == args.member_number)
    ]
    return _bounded("get_events", items, args.limit)


def _get_affected_postings(snapshot: Snapshot, args: GetAffectedPostings) -> ToolResult:
    items = [
        item
        for table in dict.fromkeys(args.tables)
        for item in snapshot.of(table)
        if (args.member_number is None or _member(item) == args.member_number)
        and (args.stay_id is None or item.data.get("stay_id") == args.stay_id)
        and (args.event_id is None or args.event_id in (item.data.get("event_id"), item.id.split(":", 1)[1]))
    ]
    return _bounded("get_affected_postings", items, args.limit)


def _get_recent_changes(snapshot: Snapshot, args: GetRecentChanges) -> ToolResult:
    items = [i for i in snapshot.of("change") if args.service is None or i.data.get("service") == args.service]
    return _bounded("get_recent_changes", items, args.limit)


def _get_consumer_lag(snapshot: Snapshot, args: NoArgs) -> ToolResult:
    return _bounded("get_consumer_lag", snapshot.of("lag"), MAX_LIMIT)


def _get_service_health(snapshot: Snapshot, args: NoArgs) -> ToolResult:
    """The alert rules' last evaluations. Container health and the services' own metrics are Milestone 4."""
    return _bounded("get_service_health", snapshot.of("alert"), MAX_LIMIT)


def _not_stored(name: str) -> Callable[[Snapshot, Any], ToolResult]:
    return lambda snapshot, args: ToolResult(name, False, reason=NOT_STORED)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[_Args]
    run: Callable[[Snapshot, Any], ToolResult]

    def schema(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "input_schema": self.args.model_json_schema()}


_TOOLS = (
    Tool("query_logs", "Stored log lines of the pipeline's services, by service and level.", QueryLogs, _query_logs),
    Tool("get_trace", "Spans of one trace.", GetTrace, _not_stored("get_trace")),
    Tool(
        "get_events",
        "Topic, partition, offset, key and headers of messages on a pipeline topic or the dead-letter topic."
        " Never the payload.",
        GetEvents,
        _get_events,
    ),
    Tool("get_consumer_lag", "The posting group's lag per partition.", NoArgs, _get_consumer_lag),
    Tool("get_service_health", "The alert rules' last evaluations.", NoArgs, _get_service_health),
    Tool("get_metrics_window", "A metric over a time window.", GetMetricsWindow, _not_stored("get_metrics_window")),
    Tool("get_recent_changes", "Recorded configuration changes.", GetRecentChanges, _get_recent_changes),
    Tool("search_runbooks", "Runbook sections matching a query.", SearchRunbooks, _not_stored("search_runbooks")),
    Tool(
        "get_affected_postings",
        "Posting, outbox, parked, skipped and ledger-credit rows, and member questions, by member, stay or event.",
        GetAffectedPostings,
        _get_affected_postings,
    ),
)
TOOLS: dict[str, Tool] = {tool.name: tool for tool in _TOOLS}


class ToolDenied(Exception):
    """The call was refused before anything ran. `reason` is one of: unknown_tool, invalid_arguments."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


def call(name: str, raw_args: Any, snapshot: Snapshot) -> tuple[ToolResult, dict[str, Any]]:
    """Authorize, validate and run one tool call. Returns the result and the validated arguments.

    Authorization is membership of the closed registry: there is no write tool to be allowed."""
    from pydantic import ValidationError

    tool = TOOLS.get(name) if isinstance(name, str) else None
    if tool is None:
        raise ToolDenied("unknown_tool", str(name)[:80])
    try:
        args = tool.args.model_validate(raw_args if raw_args is not None else {})
    except ValidationError as error:
        raise ToolDenied("invalid_arguments", f"{error.error_count()} problem(s)") from error
    return tool.run(snapshot, args), args.model_dump(mode="json", exclude_none=True)
