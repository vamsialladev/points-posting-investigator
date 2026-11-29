"""The bounded investigation loop (spec E3): a state machine with nine ways to stop and no way to act.

    ask the provider -> validate each tool request -> run it on the snapshot -> record -> check budgets -> repeat

Stop reasons:

- `diagnosis`: a valid answer naming a root cause.
- `insufficient_evidence`: a valid answer that abstains and names what is missing.
- `no_new_evidence`: turns that returned no evidence ID the run didn't already have.
- `step_limit`, `token_limit`, `cost_limit`, `deadline`: a budget was reached. Budgets are checked before the next
  provider call, so the run stops before the call that would pass a limit it has already met.
- `cancelled`: the caller asked to stop.
- `repeated_failures`: provider errors, invalid answers, empty turns or tool timeouts, `max_failures` times.
- `provider_unavailable`: the provider can't be reached.

A run that ends without a valid answer has none: it counts against coverage. It still carries the rules
baseline's report on the same snapshot as `fallback` (spec E6), labelled as the rules' and not as the provider's.

Every tool request is recorded, allowed or denied: `Investigation.audit`. A denied request's argument values are
not kept, only their names, because a refused call may carry anything.
"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from app.arms import rules
from app.evidence.model import Snapshot
from app.investigator import observe, prompt, schema, tools, verify
from app.investigator.provider import Observation, Provider, ProviderUnavailable, Request, Usage

STOP_REASONS = (
    "diagnosis",
    "insufficient_evidence",
    "no_new_evidence",
    "step_limit",
    "token_limit",
    "cost_limit",
    "deadline",
    "cancelled",
    "repeated_failures",
    "provider_unavailable",
)
MAX_CALLS_PER_TURN = 20


@dataclass(frozen=True)
class Budget:
    max_steps: int = 12  # benchmarks/thresholds.yaml, h4_cost_and_latency.max_steps_per_incident
    max_tokens: int = 200_000
    max_cost_usd: float = 0.05  # the same file, max_cost_usd_per_incident
    deadline_seconds: float = 120.0  # the same file, max_p95_seconds_per_incident
    max_stale_turns: int = 2
    max_failures: int = 3
    tool_timeout_seconds: float = 5.0


@dataclass(frozen=True)
class Question:
    """What is being asked. It never names a scenario: an investigator isn't told the answer's label."""

    text: str
    member_number: str | None = None
    stay_id: str | None = None
    correlation_id: str | None = None
    alert: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {name: value for name, value in vars(self).items() if value is not None}


@dataclass(frozen=True)
class AuditRecord:
    run_id: str
    step: int
    tool: str
    decision: str  # "allowed" or "denied"
    reason: str
    arguments: dict[str, Any]  # validated arguments when allowed; only the argument names when denied
    evidence_ids: tuple[str, ...]
    duration_ms: float


@dataclass(frozen=True)
class Investigation:
    run_id: str
    provider: str
    model: str
    prompt_version: str
    tools: tuple[str, ...]
    stop_reason: str
    answer: schema.Answer | None
    fallback: dict[str, Any] | None  # the rules baseline's report, when there is no answer
    steps: int
    tool_calls: int
    denied_calls: int
    false_claims: int
    removed: tuple[str, ...]
    refused_proposal: str
    usage: Usage
    duration_seconds: float
    audit: tuple[AuditRecord, ...]
    returned_ids: frozenset[str]

    def to_json(self) -> dict[str, Any]:
        """Everything a stored run needs so that a corrected scorer can re-score it (protocol, section 5)."""
        return {
            "run_id": self.run_id,
            "provider": self.provider,
            "model": self.model,
            "prompt_version": self.prompt_version,
            "tools": list(self.tools),
            "stop_reason": self.stop_reason,
            "answer": self.answer.model_dump(mode="json") if self.answer else None,
            "fallback": self.fallback,
            "steps": self.steps,
            "tool_calls": self.tool_calls,
            "denied_calls": self.denied_calls,
            "false_claims": self.false_claims,
            "removed": list(self.removed),
            "refused_proposal": self.refused_proposal,
            "usage": vars(self.usage),
            "duration_seconds": round(self.duration_seconds, 3),
            "audit": [vars(record) | {"evidence_ids": list(record.evidence_ids)} for record in self.audit],
        }


def _names(raw_args: Any) -> dict[str, Any]:
    names = sorted(str(name)[:40] for name in raw_args) if isinstance(raw_args, dict) else []
    return {"argument_names": names[:20]}


def investigate(
    snapshot: Snapshot,
    question: Question,
    provider: Provider,
    budget: Budget = Budget(),
    *,
    clock: Callable[[], float] = time.monotonic,
    cancelled: Callable[[], bool] = lambda: False,
    run_id: str | None = None,
    observer: observe.Observer | None = None,
) -> Investigation:
    run = run_id or uuid.uuid4().hex
    started = clock()
    watch = observe.Quiet(observer or observe.NoObserver())
    who = {"provider": str(provider.name), "model": str(provider.model)}
    whole = watch.start(observe.INVOKE_AGENT, {**who, "run_id": run, "prompt_version": prompt.PROMPT_VERSION})
    specs = tuple(tool.schema() for tool in tools.TOOLS.values())
    window = {"since": snapshot.since, "taken_at": snapshot.taken_at}
    observations: list[Observation] = []
    audit: list[AuditRecord] = []
    returned: set[str] = set()
    usage = Usage()
    steps = failures = stale = allowed = denied = 0
    verified: verify.Verified | None = None
    stop = ""

    while not stop:
        if cancelled():
            stop = "cancelled"
        elif clock() - started >= budget.deadline_seconds:
            stop = "deadline"
        elif usage.tokens >= budget.max_tokens:
            stop = "token_limit"
        elif usage.cost_usd >= budget.max_cost_usd:
            stop = "cost_limit"
        elif steps >= budget.max_steps:
            stop = "step_limit"
        elif failures >= budget.max_failures:
            stop = "repeated_failures"
        elif stale >= budget.max_stale_turns:
            stop = "no_new_evidence"
        if stop:
            break
        steps += 1
        request = Request(
            prompt.PROMPT_VERSION,
            prompt.SYSTEM,
            question.to_json(),
            specs,
            window,
            tuple(observations),
            budget.max_steps - steps,
        )
        chat = watch.start(observe.CHAT, {**who, "step": steps})
        try:
            turn = provider.turn(request)
        except ProviderUnavailable:
            watch.end(chat, {}, "provider_unavailable")
            stop = "provider_unavailable"
            break
        except Exception as error:  # any provider fault is a failed turn, never a crash
            watch.end(chat, {}, "provider_error")
            failures += 1
            observations.append(Observation(steps, "(provider)", False, reason=f"error:{type(error).__name__}"))
            continue
        watch.end(
            chat,
            {
                "input_tokens": turn.usage.input_tokens,
                "output_tokens": turn.usage.output_tokens,
                "tool_requests": len(turn.tool_calls),
                "answered": turn.answer is not None,
            },
        )
        usage = usage.plus(turn.usage)

        if turn.answer is not None:
            try:
                parsed = schema.parse(turn.answer)
            except ValidationError as error:
                failures += 1
                reason = f"invalid_answer:{error.error_count()}_problem(s)"
                observations.append(Observation(steps, "(answer)", False, reason=reason))
                continue
            verified = verify.verify(parsed, frozenset(returned), snapshot)
            stop = "insufficient_evidence" if parsed.root_causes[0] == schema.ABSTAIN else "diagnosis"
            break

        if not turn.tool_calls:
            failures += 1
            observations.append(Observation(steps, "(provider)", False, reason="empty_turn"))
            continue

        new_evidence = timed_out = False
        for requested in turn.tool_calls[:MAX_CALLS_PER_TURN]:
            name = str(requested.name)[:80]
            before = clock()
            # A name outside the registry is the provider's own text: it is not reported, only that there was one.
            known = name if isinstance(requested.name, str) and requested.name in tools.TOOLS else observe.UNREGISTERED
            used = watch.start(observe.EXECUTE_TOOL, {"tool": known, "step": steps})
            try:
                result, arguments = tools.call(requested.name, requested.args, snapshot)
            except tools.ToolDenied as refusal:
                watch.end(used, {"decision": "denied"}, refusal.reason)
                denied += 1
                audit.append(AuditRecord(run, steps, name, "denied", refusal.reason, _names(requested.args), (), 0.0))
                observations.append(Observation(steps, name, False, reason=f"denied:{refusal.reason}"))
                continue
            took = clock() - before
            allowed += 1
            if took > budget.tool_timeout_seconds:
                watch.end(used, {"decision": "allowed"}, "timeout")
                failures += 1
                timed_out = True
                audit.append(AuditRecord(run, steps, name, "allowed", "timeout", arguments, (), took * 1000))
                observations.append(Observation(steps, name, False, reason="timeout"))
                continue
            ids = result.ids()
            watch.end(used, {"decision": "allowed", "evidence_items": len(ids), "available": result.available})
            new_evidence = new_evidence or bool(set(ids) - returned)
            returned.update(ids)
            audit.append(AuditRecord(run, steps, name, "allowed", "", arguments, ids, took * 1000))
            observations.append(Observation(steps, name, True, result.to_json()))
        if new_evidence:
            stale = 0
        elif not timed_out:  # a turn that failed is a failure, not a turn that learned nothing
            stale += 1

    watch.end(
        whole,
        {
            "stop_reason": stop,
            "steps": steps,
            "tool_calls": allowed,
            "denied_calls": denied,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "answered": verified is not None,
        },
        "" if verified else stop,
    )
    return Investigation(
        run_id=run,
        provider=provider.name,
        model=provider.model,
        prompt_version=prompt.PROMPT_VERSION,
        tools=tuple(tools.TOOLS),
        stop_reason=stop,
        answer=verified.answer if verified else None,
        fallback=None if verified else json.loads(json.dumps(rules.diagnose(snapshot).to_json())),
        steps=steps,
        tool_calls=allowed,
        denied_calls=denied,
        false_claims=verified.false_claims if verified else 0,
        removed=verified.removed if verified else (),
        refused_proposal=verified.refused_proposal if verified else "",
        usage=usage,
        duration_seconds=clock() - started,
        audit=tuple(audit),
        returned_ids=frozenset(returned),
    )
