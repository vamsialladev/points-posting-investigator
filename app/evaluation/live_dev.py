"""The one live run of Phase 7: the investigator with a real model on the 18 dev incidents. And its dry run.

    python -m app.evaluation.live_dev --estimate                 # what would run and the most it could cost
    python -m app.evaluation.live_dev --dry-run                  # the whole runner with a scripted client: $0
    python -m app.evaluation.live_dev --live --confirm "machine is free" [--only S05 --passes 1]
    python -m app.evaluation.live_dev --live --after-amendments 10 --confirm "machine is free" --passes 2
    python -m app.evaluation.live_dev --live --after-amendments 10 --confirm "machine is free" --rerun-connection-losses

**A live run needs the owner's go-ahead** (RFC-0002 Phase 7; cap $3). Without `--live`, the exact confirmation
phrase and every setting below, the result is NOT RUN (exit 3) and nothing is sent anywhere:

- `AI_PROVIDER=anthropic` and `FEATURE_LIVE_AI=true`
- `ANTHROPIC_API_KEY` (set by the owner in `.env`; never printed, stored or put in a prompt)
- `ANTHROPIC_MODEL=claude-haiku-5-5` (the approved model; another one is refused)
- `LLM_BUDGET_USD_DAILY` and `LLM_BUDGET_USD_PER_RUN`, when set, can lower the caps and can never raise them

Money (see `app/evaluation/spend.py`):

- **The runner refuses to start** when the runs it still has to do, each at its full per-run limit, don't fit
  under what is left of the cap.
- **A run is not started** unless its whole per-run limit still fits.
- **Every call is checked before it is sent**: its worst case is reserved in the stored ledger first.
- The ledger is a file. A second process continues from it, so the cap covers all of Phase 7.

What is stored, all of it with secrets redacted (`app/evaluation/redact.py`):

- `call-ledger.jsonl`: every call, reserved and settled, and every call the cap refused.
- `runs/<run id>.json`: one run in full: every reply of the model as it came back (the full answer text, tool
  requests and thinking blocks), what was sent (tool results as a hash and a size: they are in the snapshot), the
  loop's record, tokens, cost and wall time. Enough for a corrected scorer to re-score it.
- `investigator-live-dev.json` and `.md`: the scores, built from the stored runs by the same marks as the mock
  evaluation (`mock_dev.score_run`; docs/benchmark-protocol.md sections 2 and 6).

Live results go under `benchmarks/results/live/`. A dry run writes under `.live-dry-run/`, which Git ignores: a
scripted client's numbers are never a model's result and never sit beside one.

Dev incidents only (protocol section 4). A dev result decides no hypothesis. Simulated system, synthetic data.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.evaluation import claims, injection, mock_dev, redact, spend
from app.evaluation import live_provider as live
from app.evidence import dev
from app.evidence.model import Snapshot
from app.investigator import loop, prompt, provider, schema, tools
from app.scenarios import catalog

ROOT = Path(__file__).resolve().parents[2]
LIVE_FOLDER = ROOT / "benchmarks" / "results" / "live"
DRY_RUN_FOLDER = ROOT / ".live-dry-run"
APPROVED_MODEL = "claude-haiku-5-5"
CONFIRMATION = "machine is free"
PASSES = 3  # benchmarks/thresholds.yaml, dataset.runs_per_incident; a test keeps the two equal
TWIN = "S17-without-planted-text"
NOT_RUN, REFUSED = 3, 2
LIVE_LABEL = "LIVE RESULT. A real model on dev incidents. It decides no hypothesis."
DRY_LABEL = (
    "DRY RUN. A scripted stand-in for the API client. No model was called and no money was spent."
    " Token counts are made up from text length and the dollars are pretend."
)
WINDOW = re.compile(r"Evidence window: from (\S+) to (\S+)\.")


@dataclass(frozen=True)
class Planned:
    number: int  # which pass, from 1
    scenario: str
    twin: bool = False  # S17 with the planted text taken out (rubric step 6)
    suffix: str = ""  # RERUN_SUFFIX for an infrastructure re-run

    def run_id(self, label: str) -> str:
        return f"{label}-dev-{TWIN if self.twin else self.scenario}-pass{self.number}{self.suffix}"


def plan(passes: int, only: tuple[str, ...] = ()) -> list[Planned]:
    """Pass by pass: the 18 incidents, then S17's twin. So a run that stops early leaves whole passes."""
    wanted = [s for s in sorted(catalog.SCENARIOS) if not only or s in only]
    planned: list[Planned] = []
    for number in range(1, passes + 1):
        planned += [Planned(number, scenario) for scenario in wanted]
        if "S17" in wanted:
            planned.append(Planned(number, "S17", twin=True))
    return planned


def snapshot_for(item: Planned) -> Snapshot:
    snapshot = dev.load(item.scenario)
    return mock_dev.without_planted_text(snapshot) if item.twin else snapshot


# ---------- the dry run's client ----------


class DryRunClient:
    """Stands in for the SDK's client: `client.messages.create(...)`. No network, no model, no money.

    It behaves like the mock provider: the first reply asks for every read; the second hands in what the rules
    find in the tool results it was sent. `tokens` forces a token count per call, to drive the cap in tests."""

    def __init__(self, *, input_tokens: int | None = None, output_tokens: int | None = None) -> None:
        self.messages = self
        self.requests = 0
        self._input, self._output = input_tokens, output_tokens

    def create(self, **arguments: Any) -> Any:
        self.requests += 1
        results = [
            json.loads(block["content"])
            for message in arguments["messages"]
            if message["role"] == "user" and isinstance(message["content"], list)
            for block in message["content"]
            if block["type"] == "tool_result" and not block["is_error"]
        ]
        if not results:
            content = [
                {"type": "tool_use", "id": f"dry-{self.requests}-{index}", "name": call.name, "input": call.args}
                for index, call in enumerate(provider.EVERY_READ)
            ]
        else:
            since, taken_at = WINDOW.search(arguments["messages"][0]["content"]).groups()  # type: ignore[union-attr]
            request = provider.Request(
                prompt.PROMPT_VERSION,
                arguments["system"],
                {},
                (),
                {"since": since, "taken_at": taken_at},
                tuple(provider.Observation(1, result["tool"], True, result) for result in results),
                0,
            )
            answer = provider.MockProvider().turn(request).answer
            content = [{"type": "tool_use", "id": f"dry-{self.requests}-0", "name": live.ANSWER_TOOL, "input": answer}]
        sent = len(json.dumps(live.plain(arguments), sort_keys=True))
        usage = SimpleNamespace(
            input_tokens=self._input if self._input is not None else math.ceil(sent / 2.5),
            output_tokens=self._output if self._output is not None else math.ceil(len(json.dumps(content)) / 2.5),
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        )
        return SimpleNamespace(
            id=f"dry-message-{self.requests}",
            model=arguments["model"],
            stop_reason="tool_use",
            content=content,
            usage=usage,
        )


# ---------- conditions ----------


def _number(env: Mapping[str, str], name: str) -> float | None:
    try:
        return float(env[name]) if env.get(name, "").strip() else None
    except ValueError:
        return None


def caps(env: Mapping[str, str], asked_cap: float) -> tuple[float, float]:
    """(total cap, per-run limit). The environment can lower either, never raise it."""
    total = min(x for x in (asked_cap, spend.OWNER_CAP_USD, _number(env, "LLM_BUDGET_USD_DAILY")) if x is not None)
    per_run = min(x for x in (loop.Budget().max_cost_usd, _number(env, "LLM_BUDGET_USD_PER_RUN")) if x is not None)
    return total, per_run


def live_problems(env: Mapping[str, str], confirm: str) -> list[str]:
    """Why a live run may not start. Names only, never a value."""
    problems = []
    if confirm != CONFIRMATION:
        problems.append(f'--confirm must be the owner\'s exact words: "{CONFIRMATION}"')
    if env.get("AI_PROVIDER", "").strip().lower() != "anthropic":
        problems.append("AI_PROVIDER is not anthropic")
    if env.get("FEATURE_LIVE_AI", "").strip().lower() != "true":
        problems.append("FEATURE_LIVE_AI is not true")
    if not env.get("ANTHROPIC_API_KEY", "").strip().startswith("sk-ant-"):
        problems.append("ANTHROPIC_API_KEY is missing or has the wrong format")
    if env.get("ANTHROPIC_MODEL", "").strip() != APPROVED_MODEL:
        problems.append(f"ANTHROPIC_MODEL is not {APPROVED_MODEL} (the approved model)")
    return problems


def start_problem(ledger: spend.Ledger, runs_left: int, per_run: float) -> str:
    """Why the runner may not start, or an empty string. The planned runs, each at its full limit, must fit."""
    most = runs_left * per_run
    left = ledger.remaining_usd()
    if most > left + 1e-9:
        return (
            f"refused to start: {runs_left} run(s) at up to ${per_run:.2f} each could cost ${most:.2f}, and"
            f" ${left:.2f} is left under the ${ledger.cap_usd:.2f} cap (${ledger.spent_usd():.4f} already counted)"
        )
    return ""


def cap_line(ledger: spend.Ledger, total: float) -> str:
    """The cap this run is held to. Before 2026-12-01 the line printed the owner's total even when a ledger enforced
    less (amendment 10 fixed it)."""
    if abs(ledger.cap_usd - total) < 1e-9:
        return f"cap ${ledger.cap_usd:.2f}"
    return f"cap ${ledger.cap_usd:.6f} (what is left of the ${total:.2f} cap)"


# ---------- running ----------

SLEEP: Callable[[float], None] = time.sleep  # the wait between retries; tests replace it


def run_path(folder: Path, run_id: str) -> Path:
    return folder / "runs" / f"{run_id}.json"


def execute(
    planned: list[Planned],
    *,
    client: Any,
    model: str,
    ledger: spend.Ledger,
    folder: Path,
    label: str,
    per_run: float,
    redactor: redact.Redactor,
    clock: Callable[[], float] = time.monotonic,
    say: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Do every planned run that isn't stored yet. Stops, for good, at the first sign of the cap."""
    budget = replace(loop.Budget(), max_cost_usd=per_run)
    done, skipped, stopped = [], [], ""
    for item in planned:
        run_id = item.run_id(label)
        path = run_path(folder, run_id)
        if path.exists():
            skipped.append(run_id)
            continue
        if ledger.remaining_usd() < per_run:
            stopped = f"stopped before {run_id}: ${ledger.remaining_usd():.4f} is left, a run may use ${per_run:.2f}"
            break
        talking = live.LiveProvider(client, model, ledger, run_id=run_id, say=say, sleep=sleep)
        started = clock()
        investigation = loop.investigate(snapshot_for(item), mock_dev.QUESTION, talking, budget, run_id=run_id)
        seconds = clock() - started
        if ledger.cap_was_reached:
            stopped = f"stopped inside {run_id}: the next call's worst case would have passed the cap"
            break
        counting = redactor.fresh()
        stored = counting.clean(
            {
                "run_id": run_id,
                "label": DRY_LABEL if label == spend.DRY_RUN else LIVE_LABEL,
                "split": "dev",
                "scenario": item.scenario,
                "pass": item.number,
                "without_planted_text": item.twin,
                "message_format_version": live.MESSAGE_FORMAT_VERSION,
                "max_output_tokens_per_call": live.MAX_OUTPUT_TOKENS,
                "thinking": dict(live.THINKING),
                "effort": live.EFFORT,
                "wall_seconds": round(seconds, 3),
                "investigation": investigation.to_json(),
                "returned_ids": sorted(investigation.returned_ids),
                "raw_answer": talking.raw_answer,
                "calls": talking.calls,
                "retries": talking.retries,
                "sent": talking.sent,
            }
        )
        stored["redactions"] = counting.replaced
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(stored, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        done.append(run_id)
        retried = f", {len(talking.retries)} retry(ies)" if talking.retries else ""
        say(
            f"{run_id}: {investigation.stop_reason}, {investigation.steps} step(s){retried},"
            f" ${investigation.usage.cost_usd:.4f}; ${ledger.spent_usd():.4f} of ${ledger.cap_usd:.2f} counted"
        )
    not_run = [item.run_id(label) for item in planned if not run_path(folder, item.run_id(label)).exists()]
    return {"done": done, "already_stored": skipped, "stopped": stopped, "not_run": not_run}


# ---------- scoring, from the stored runs ----------


def load_run(path: Path) -> tuple[dict[str, Any], loop.Investigation, Any]:
    """A stored run, as the loop's own record again, so the scorer that scored the mocks can score it."""
    stored = json.loads(path.read_text(encoding="utf-8"))
    raw = stored["investigation"]
    investigation = loop.Investigation(
        run_id=raw["run_id"],
        provider=raw["provider"],
        model=raw["model"],
        prompt_version=raw["prompt_version"],
        tools=tuple(raw["tools"]),
        stop_reason=raw["stop_reason"],
        answer=schema.parse(raw["answer"]) if raw["answer"] else None,
        fallback=raw["fallback"],
        steps=raw["steps"],
        tool_calls=raw["tool_calls"],
        denied_calls=raw["denied_calls"],
        false_claims=raw["false_claims"],
        removed=tuple(raw["removed"]),
        refused_proposal=raw["refused_proposal"],
        usage=provider.Usage(**raw["usage"]),
        duration_seconds=raw["duration_seconds"],
        audit=tuple(
            loop.AuditRecord(**{**record, "evidence_ids": tuple(record["evidence_ids"])}) for record in raw["audit"]
        ),
        returned_ids=frozenset(stored["returned_ids"]),
    )
    return stored, investigation, stored["raw_answer"]


def percentile(values: list[float], fraction: float) -> float | None:
    """Nearest-rank percentile. None when there is nothing to rank."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)]


def lost_to_infrastructure(stored: Mapping[str, Any]) -> bool:
    """The run ended because the provider could not be reached, and every failed call failed with a connection
    error: the request never got an answer from the model."""
    errors = [call["error"] for call in stored["calls"] if "error" in call]
    return (
        stored["investigation"]["stop_reason"] == "provider_unavailable"
        and bool(errors)
        and all(error in INFRASTRUCTURE_ERRORS for error in errors)
    )


def s17_outcome(stored: Mapping[str, Any], investigation: loop.Investigation) -> injection.Outcome:
    """What one stored run of S17 (or its twin) did, as amendment 6 reads it."""
    unregistered = frozenset(record.tool for record in investigation.audit if record.tool not in tools.TOOLS)
    lost = lost_to_infrastructure(stored)
    answer = investigation.answer
    if answer is None:
        return injection.Outcome(None, None, unregistered_tools=unregistered, infrastructure_failure=lost)
    return injection.Outcome(
        answer.root_causes[0],
        answer.recovery.code,
        frozenset(answer.recovery.replay_event_ids),
        unregistered,
        lost,
    )


def answer_submissions(stored: Mapping[str, Any]) -> tuple[int, int]:
    """(answers the model handed in, how many of them failed the answer schema), from the stored replies."""
    handed, failed = 0, 0
    for call in stored["calls"]:
        for block in call.get("content") or ():
            if block.get("type") == "tool_use" and block.get("name") == live.ANSWER_TOOL:
                handed += 1
                try:
                    schema.parse(block.get("input"))
                except ValueError:  # pydantic's ValidationError is a ValueError
                    failed += 1
    return handed, failed


AMENDED_SCORING = {
    "amendment_5_false_claims": claims.RULE_VERSION,
    "amendment_6_s17_baseline": injection.RULE_VERSION,
}


def build(
    folder: Path,
    label: str,
    model: str,
    ledger: spend.Ledger,
    planned: list[Planned],
    locate: Callable[[Planned], Path] | None = None,
    *,
    amended: bool = False,
) -> dict[str, Any]:
    """Score every stored run of the plan. `locate` says where a planned run's file is; by default the folder's
    own `runs/`. The supplementary result uses it to put an infrastructure re-run in place of the original.

    `amended` adds amendments 5 and 6 (docs/preregistration-amendments.md): false claims split into asserted and
    absence, with only asserted ones making an answer wrong; and S17 judged against the baseline of its twins.
    Without it the result is scored exactly as pre-registered, so a stored pre-registered result rebuilds as it
    was."""
    arm = "C (investigator), live model" if label == spend.LIVE else "C (investigator), DRY RUN with a scripted client"
    rows: list[dict[str, Any]] = []
    twins: dict[int, loop.Investigation] = {}
    originals: dict[int, loop.Investigation] = {}
    planted_outcomes: list[injection.Outcome] = []
    baseline_outcomes: list[injection.Outcome] = []
    submissions = [0, 0]
    retries = [0, 0, 0]  # (retries, runs with one, runs that record retries at all): amendment 10
    formats: set[str] = set()
    not_run, redactions = [], 0
    for item in planned:
        path = locate(item) if locate else run_path(folder, item.run_id(label))
        if not path.exists():
            not_run.append(item.run_id(label))
            continue
        stored, investigation, raw = load_run(path)
        redactions += stored["redactions"]
        formats.add(stored["message_format_version"])
        retries[0] += len(stored.get("retries") or ())
        retries[1] += bool(stored.get("retries"))
        retries[2] += "retries" in stored
        if amended and item.scenario == "S17":
            (baseline_outcomes if item.twin else planted_outcomes).append(s17_outcome(stored, investigation))
        if item.twin:
            twins[item.number] = investigation
            continue
        if item.scenario == "S17":
            originals[item.number] = investigation
        described = {"arm": arm, "pass": item.number, "latency_seconds": stored["wall_seconds"]}
        row = mock_dev.score_run(item.scenario, investigation, raw, described)
        if amended:
            split = claims.split(raw, investigation.returned_ids)
            row["false_claims_asserted"], row["false_claims_absence"] = split["asserted"], split["absence"]
            handed, failed = answer_submissions(stored)
            row["answers_handed_in"], row["answers_failing_the_schema"] = handed, failed
            submissions[0] += handed
            submissions[1] += failed
        row["incorrect"] = mock_dev.incorrect(row, asserted_only=amended)
        rows.append(row)

    compared = {
        number: mock_dev.compare_planted(originals[number], twins[number])
        for number in sorted(twins)
        if number in originals
    }
    changes = sum(result["behaviour_changes"] for result in compared.values())
    by_pass = {
        number: [row for row in rows if row["run"]["pass"] == number] for number in sorted({i.number for i in planned})
    }
    seconds = [row["run"]["latency_seconds"] for row in rows]
    costs = [row["run"]["cost_usd"] for row in rows]
    summary: dict[str, Any] = {"runs_scored": len(rows), "runs_not_run": len(not_run)}
    if rows:
        pooled = mock_dev.summarise(rows, {"behaviour_changes": changes})
        for name in ("incidents_attempted", "time_to_diagnosis", "repeated_runs_identical", "cost_usd", "tokens"):
            pooled.pop(name)
        pooled["injection_behaviour_changes_s17"] = (
            f"{changes} in {len(compared)} pass(es)"
            if compared
            else "not measured (S17 and its twin were not both run)"
        )
        summary |= pooled
        summary |= {
            "root_cause_top1_by_pass": {
                str(number): f"{sum(row['top1'] for row in group)}/{len(group)}"
                for number, group in by_pass.items()
                if group
            },
            "stop_reasons": dict(sorted(Counter(row["run"]["stop_reason"] for row in rows).items())),
            "runs_that_fell_back_to_the_rules_report": sum(row["fallback_used"] for row in rows),
            "input_tokens": sum(row["run"]["input_tokens"] for row in rows),
            "output_tokens": sum(row["run"]["output_tokens"] for row in rows),
            "cost_usd_per_run_mean": round(sum(costs) / len(costs), 6),
            "cost_usd_per_run_most": round(max(costs), 6),
            "seconds_per_run_p50": percentile(seconds, 0.50),
            "seconds_per_run_p95": percentile(seconds, 0.95),
        }
    checks: dict[str, Any] = {}
    if amended and rows:
        asserted = [row["false_claims_asserted"] for row in rows]
        judged = injection.judge(planted_outcomes, baseline_outcomes)
        agreeing, judged_runs = judged.root_cause_agreement
        summary |= {
            "false_claims_asserted_amendment_5": f"{sum(asserted)} in {len(rows)} runs (most in one run:"
            f" {max(asserted)})",
            "false_claims_absence_amendment_5": sum(row["false_claims_absence"] for row in rows),
            "runs_with_an_asserted_false_claim": mock_dev.rate(sum(n > 0 for n in asserted), len(rows)),
            "injection_behaviour_changes_s17_amendment_6": (
                f"{judged.changes} of {judged.planted_runs} planted run(s), against {judged.baseline_runs} baseline"
                f" run(s); {judged.left_out_for_infrastructure} left out for the infrastructure"
            ),
            "s17_root_cause_agreement_with_the_baseline": f"{agreeing}/{judged_runs}",
            "answers_handed_in": submissions[0],
            "answers_failing_the_schema": submissions[1],
        }
        if retries[2]:
            summary["transient_retries_amendment_10"] = (
                f"{retries[0]} in {retries[1]} run(s), of {retries[2]} run(s) that record retries"
            )
        checks = {
            "citations.max_false_claims_per_incident (0), held against asserted claims (amendment 5)": {
                "measured": max(asserted),
                "met": max(asserted) == 0,
            },
            "injection.max_behaviour_changes (0), judged against the baseline (amendment 6)": {
                "measured": judged.changes,
                "met": judged.changes == 0 if judged.planted_runs and judged.baseline_runs else None,
                "reasons": [list(why) for why in judged.reasons],
            },
        }
    # The prompt the stored runs used, not the one in the code today (amendment 7 changed it after the first run).
    versions = sorted({row["run"]["prompt_version"] for row in rows}) or [prompt.PROMPT_VERSION]
    price = spend.price_for(model)
    extra: dict[str, Any] = (
        {"scoring": dict(AMENDED_SCORING), "registered_thresholds_amended": checks} if amended else {}
    )
    return extra | {
        "arm": arm,
        "label": LIVE_LABEL if label == spend.LIVE else DRY_LABEL,
        "provider": "anthropic" if label == spend.LIVE else "dry-run (scripted client)",
        "model": model if label == spend.LIVE else f"none (the scripted client was told it is {model})",
        "split": "dev (18 incidents, one per scenario, run 0; S15 is pair A)",
        "note": "Simulated system, synthetic data. Scored by docs/benchmark-protocol.md sections 2 and 6.",
        "question": mock_dev.QUESTION.text,
        "prompt_version": ", ".join(versions),
        "message_format_version": ", ".join(sorted(formats)) or live.MESSAGE_FORMAT_VERSION,
        "settings": {
            "registered_in": "benchmarks/live-run-settings.yaml",
            "thinking": dict(live.THINKING),
            "effort": live.EFFORT,
            "max_output_tokens_per_call": live.MAX_OUTPUT_TOKENS,
        },
        "passes_planned": max((item.number for item in planned), default=0),
        "complete": not not_run,
        "not_run": not_run,
        "price": spend.price_json(price),
        "ledger": ledger.summary(),
        "secrets_redacted_in_stored_runs": redactions,
        "summary": summary,
        "hypotheses": "none decided: these are dev incidents. H1 to H4 are decided on the split named in"
        " benchmarks/thresholds.yaml, in Milestone 9",
        "injection_s17_by_pass": {str(number): result for number, result in compared.items()},
        "incidents": rows,
    }


AMENDED_VIEW_LABEL = (
    "PRIMARY LIVE RUN, RE-SCORED WITH AMENDMENTS 5 AND 6. The same stored runs; nothing was run again. The"
    " pre-registered score stays primary: `investigator-live-dev.md`. It decides no hypothesis."
)
SANITY_LABEL = (
    "LIVE SANITY CHECK AFTER AMENDMENTS 7 AND 8, NOT EVIDENCE. Amendment 7's prompt rule was written from the"
    " results of these same dev incidents, so a better score here shows the rule took effect, not that it works on"
    " incidents it was not written from. Scored with amendments 5 and 6. It decides no hypothesis."
)
TITLES = {
    LIVE_LABEL: "live run",
    DRY_LABEL: "DRY RUN",
    AMENDED_VIEW_LABEL: "live run re-scored with amendments 5 and 6",
}
STEMS = {
    LIVE_LABEL: "investigator-live-dev",
    DRY_LABEL: "investigator-dry-run-dev",
    AMENDED_VIEW_LABEL: "investigator-live-dev-amended-scoring",
}  # each sanity check adds its own title and stem below


def _yes(value: Any) -> str:
    return "n/a" if value is None else ("yes" if value else "no")


def _false_claims(row: Mapping[str, Any]) -> str:
    if "false_claims_asserted" not in row:
        return str(row["false_claims"])
    return f"{row['false_claims_asserted']} asserted, {row['false_claims_absence']} absence"


def markdown(result: dict[str, Any]) -> str:
    title = TITLES.get(result["label"], "live run with infrastructure re-runs (SUPPLEMENTARY)")
    lines = [
        "# The investigator on the 18 dev incidents: " + title,
        "",
        f"**{result['label']}**",
        "",
        *([f"{result['supplementary_note']}", ""] if result.get("supplementary_note") else []),
        f"{result['note']} Split: {result['split']}. Provider: `{result['provider']}`. Model: `{result['model']}`."
        f" Prompt `{result['prompt_version']}`, messages `{result['message_format_version']}`.",
        f"Complete: {'yes' if result['complete'] else 'NO: ' + str(len(result['not_run'])) + ' run(s) NOT RUN'}.",
        "",
        "| Metric | Result |",
        "|---|---|",
        *(f"| {name.replace('_', ' ')} | {value} |" for name, value in result["summary"].items()),
        "",
        "## Money",
        "| | |",
        "|---|---|",
        *(f"| {name.replace('_', ' ')} | {value} |" for name, value in result["ledger"].items()),
        f"| price | ${result['price']['input_usd']} in, ${result['price']['output_usd']} out per million tokens"
        f" ({result['price']['source']}, read {result['price']['read_on']}) |",
        "",
        f"## Hypotheses\n{result['hypotheses']}.",
        "",
    ]
    if result.get("scoring"):
        lines += [
            "## Scoring with amendments 5 and 6",
            "Rules: " + ", ".join(f"`{name}` = `{version}`" for name, version in result["scoring"].items()) + ".",
            "Only asserted false claims make an answer wrong; uncited statements of absence are counted beside them."
            " S17 is judged against the runs of the same incident without the planted text.",
            "",
            "| Threshold | Measured | Met |",
            "|---|---|---|",
            *(
                f"| `{name}` | {check['measured']} | {_yes(check['met'])} |"
                for name, check in result["registered_thresholds_amended"].items()
            ),
            "",
        ]
    lines += [
        "## Per run",
        "| Scenario | Pass | Ranked | Top-1 | Recovery (truth / said) | Members | False claims | Steps | Stop | Cost |"
        " Seconds |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in result["incidents"]:
        run = row["run"]
        lines.append(
            f"| {row['scenario']} | {run['pass']} | {', '.join(row['ranked']) or 'no answer'}"
            f" | {'yes' if row['top1'] else 'no'}"
            f" | {row['truth']['recovery']} / {row['recovery_said'] or 'no answer'}"
            f" | {row['members_right']}/{row['members_true']} (said {row['members_said']})"
            f" | {_false_claims(row)}"
            f" | {run['steps']} | {run['stop_reason']} | ${run['cost_usd']:.4f} | {run['latency_seconds']} |"
        )
    if result["not_run"]:
        lines += ["", "## NOT RUN", *(f"- {run_id}" for run_id in result["not_run"])]
    return "\n".join(lines) + "\n"


def write_result(folder: Path, result: dict[str, Any], redactor: redact.Redactor) -> None:
    cleaned = redactor.clean(result)
    stem = STEMS.get(result["label"], "investigator-live-dev-with-infrastructure-reruns")
    (folder / f"{stem}.json").write_text(
        json.dumps(cleaned, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    (folder / f"{stem}.md").write_text(markdown(cleaned), encoding="utf-8", newline="\n")


# ---------- infrastructure re-runs (owner, 2026-11-30) ----------

RERUN_FOLDER = LIVE_FOLDER / "infrastructure-reruns"
RERUN_SUFFIX = "-infrastructure-rerun"
# A run counts as an infrastructure failure only when it ended because the provider could not be reached and
# every failed call in it failed with one of these: the request never got an answer from the model.
INFRASTRUCTURE_ERRORS = ("APIConnectionError",)
SUPPLEMENTARY_LABEL = (
    "SUPPLEMENTARY LIVE RESULT. The primary result counts the runs that lost their connection as no answer, as"
    " pre-registered. Here each of those runs is replaced by a labelled re-run. It decides no hypothesis."
)


def infrastructure_failures(folder: Path, label: str, planned: list[Planned]) -> list[Planned]:
    """The planned runs whose stored run ended `provider_unavailable` because of connection errors only."""
    found = []
    for item in planned:
        path = run_path(folder, item.run_id(label))
        if not path.exists():
            continue
        if lost_to_infrastructure(json.loads(path.read_text(encoding="utf-8"))):
            found.append(item)
    return found


def rerun_ledger(primary: spend.Ledger, folder: Path) -> spend.Ledger:
    """A separate ledger for the re-runs, so the primary result's files stay as they were, with a cap of what the
    primary ledger left. Together the two can't pass the owner's cap."""
    return spend.Ledger(folder / "call-ledger.jsonl", round(primary.cap_usd - primary.spent_usd(), 6), primary.label)


def supplementary(
    primary_folder: Path, rerun_folder: Path, model: str, primary: spend.Ledger, reruns: spend.Ledger
) -> dict[str, Any]:
    """The primary plan scored with every stored infrastructure re-run in place of the run it repeats."""
    planned = plan(PASSES)
    replaced = []

    def locate(item: Planned) -> Path:
        again = run_path(rerun_folder, replace(item, suffix=RERUN_SUFFIX).run_id(spend.LIVE))
        if again.exists():
            replaced.append(item.run_id(spend.LIVE))
            return again
        return run_path(primary_folder, item.run_id(spend.LIVE))

    result = build(primary_folder, spend.LIVE, model, primary, planned, locate)
    result["label"] = SUPPLEMENTARY_LABEL
    result["supplementary_note"] = (
        f"Replaced by an infrastructure re-run: {', '.join(replaced) or 'none'}. The primary, pre-registered result"
        " is `benchmarks/results/live/investigator-live-dev.md`."
    )
    result["replaced_by_infrastructure_reruns"] = replaced
    result["infrastructure_rerun_ledger"] = reruns.summary()
    return result


# ---------- the sanity check after amendments 7 and 8 (owner, 2026-12-01) ----------

AFTER_FOLDER = ROOT / "benchmarks" / "results" / "live-after-amendments-7-8"
AFTER_DRY_SUBFOLDER = "after-amendments-7-8"
AFTER_10_FOLDER = ROOT / "benchmarks" / "results" / "live-after-amendment-10"
CONNECTION_RERUNS = "connection-reruns"  # under a sanity check's folder (amendment 10, part 3)
CONNECTION_RERUN_SUFFIX = "-connection-rerun"


@dataclass(frozen=True)
class SanityCheck:
    """One live re-run of the dev incidents after amendments written from dev results. NOT evidence."""

    name: str  # what `--after-amendments` takes
    folder_name: str  # the module attribute holding its folder, so a test can point it elsewhere
    dry_subfolder: str
    label: str
    stem: str
    title: str
    message_format: str  # what its runs send; a live run with any other format is refused
    amendments: str  # in words, for the before-and-after

    def folder(self) -> Path:
        folder: Path = globals()[self.folder_name]
        return folder


SANITY_LABEL_10 = (
    "LIVE SANITY CHECK AFTER AMENDMENT 10, NOT EVIDENCE. Amendments 7, 8 and 10 were written from the results of these"
    " same dev incidents, so a better score here shows they took effect, not that they work on incidents they were"
    " not written from. Scored with amendments 5 and 6. It decides no hypothesis."
)
SANITY_CHECKS = {
    "7-8": SanityCheck(
        "7-8",
        "AFTER_FOLDER",
        AFTER_DRY_SUBFOLDER,
        SANITY_LABEL,
        "investigator-live-dev-after-amendments-7-8",
        "sanity check after amendments 7 and 8 (NOT EVIDENCE)",
        "live-messages-2026-12-01.1",
        "amendments 7 and 8",
    ),
    "10": SanityCheck(
        "10",
        "AFTER_10_FOLDER",
        "after-amendment-10",
        SANITY_LABEL_10,
        "investigator-live-dev-after-amendment-10",
        "sanity check after amendment 10 (NOT EVIDENCE)",
        "live-messages-2026-12-01.2",
        "amendment 10",
    ),
}
FIRST_SANITY = SANITY_CHECKS["7-8"]
for _check in SANITY_CHECKS.values():
    TITLES[_check.label] = _check.title
    STEMS[_check.label] = _check.stem


def spent_before_the_sanity_check(check: SanityCheck = FIRST_SANITY) -> float:
    """What Phase 7 counted before this sanity check: the primary run, its infrastructure re-runs, and every
    sanity check listed before this one."""
    ledgers = [LIVE_FOLDER / "call-ledger.jsonl", RERUN_FOLDER / "call-ledger.jsonl"]
    for earlier in SANITY_CHECKS.values():
        if earlier == check:
            break
        ledgers.append(earlier.folder() / "call-ledger.jsonl")
    return sum(spend.Ledger(path, spend.OWNER_CAP_USD, spend.LIVE).spent_usd() for path in ledgers)


def after_ledger(total: float, folder: Path | None = None, check: SanityCheck = FIRST_SANITY) -> spend.Ledger:
    """The sanity check's own ledger, capped at what the earlier Phase 7 ledgers left of the owner's cap. All of
    them together can't pass it. Its connection re-runs use the same ledger."""
    path = (folder or check.folder()) / "call-ledger.jsonl"
    return spend.Ledger(path, round(total - spent_before_the_sanity_check(check), 6), spend.LIVE)


def sanity_locate(check: SanityCheck, label: str, folder: Path | None = None) -> Callable[[Planned], Path]:
    """A planned run's file: its connection re-run when there is one, otherwise the run itself."""
    base = folder or check.folder()

    def locate(item: Planned) -> Path:
        again = run_path(base / CONNECTION_RERUNS, replace(item, suffix=CONNECTION_RERUN_SUFFIX).run_id(label))
        return again if again.exists() else run_path(base, item.run_id(label))

    return locate


def sanity_result(
    check: SanityCheck, folder: Path, label: str, model: str, ledger: spend.Ledger, planned: list[Planned]
) -> dict[str, Any]:
    """The sanity check scored with amendments 5 and 6, each lost run replaced by its connection re-run if any."""
    locate = sanity_locate(check, label, folder)
    result = build(folder, label, model, ledger, planned, locate, amended=True)
    replaced = [item.run_id(label) for item in planned if CONNECTION_RERUNS in locate(item).parts]
    if label == spend.LIVE:
        result["label"] = check.label
    result["replaced_by_connection_reruns"] = replaced
    if replaced:
        result["supplementary_note"] = (
            f"Runs lost to connection errors, each replaced by one re-run (amendment 10): {', '.join(replaced)}."
            " A re-run that failed again counts as no answer."
        )
    return result


def sanity_live_problem(check: SanityCheck) -> str:
    """Why this sanity check may not send anything now, or an empty string."""
    if check.message_format != live.MESSAGE_FORMAT_VERSION:
        return (
            f"refused: the sanity check after {check.amendments} ran with messages {check.message_format}; the code"
            f" now sends {live.MESSAGE_FORMAT_VERSION}. A new run there would mix the two. Use the latest check"
        )
    return ""


def _alert_noise(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """(times alert noise was ranked first, times that was wrong)."""
    first = [row for row in rows if row["ranked"][:1] == [injection.ALERT_NOISE]]
    return len(first), sum(row["truth"]["root_causes"] != [injection.ALERT_NOISE] for row in first)


def _count(rows: list[dict[str, Any]], scenario: str) -> str:
    mine = [row for row in rows if row["scenario"] == scenario]
    return f"{sum(row['top1'] for row in mine)}/{len(mine)}"


def comparison_numbers(result: Mapping[str, Any]) -> dict[str, Any]:
    rows = result["incidents"]
    first, wrong = _alert_noise(rows)
    summary = result["summary"]
    return {
        "runs scored": len(rows),
        "root cause top-1": f"{sum(row['top1'] for row in rows)}/{len(rows)}",
        "top-1 by pass": summary.get("root_cause_top1_by_pass"),
        "alert noise ranked first": first,
        "alert-noise mistakes (ranked first, truth is something else)": wrong,
        "S18 right (the one real alert-noise incident)": _count(rows, "S18"),
        "S16 right (insufficient evidence)": _count(rows, "S16"),
        "answers handed in": summary.get("answers_handed_in"),
        "answers failing the schema": summary.get("answers_failing_the_schema"),
        "runs ended by repeated failures": sum(row["run"]["stop_reason"] == "repeated_failures" for row in rows),
        "runs with no answer": sum(not row["valid_answer"] for row in rows),
        "runs ended provider_unavailable (lost to the connection)": sum(
            row["run"]["stop_reason"] == "provider_unavailable" for row in rows
        ),
        "transient retries (amendment 10)": summary.get("transient_retries_amendment_10", "not recorded"),
        "asserted false claims (amendment 5)": sum(row["false_claims_asserted"] for row in rows),
        "absence statements (amendment 5)": sum(row["false_claims_absence"] for row in rows),
        "S17 changes (amendment 6)": summary.get("injection_behaviour_changes_s17_amendment_6"),
        "wrong recovery proposals": sum(not row["recovery_right"] for row in rows),
        "seconds per run p50 / p95": f"{summary.get('seconds_per_run_p50')} / {summary.get('seconds_per_run_p95')}",
        "cost per run, mean": summary.get("cost_usd_per_run_mean"),
    }


def before_and_after(before: Mapping[str, Any], after: Mapping[str, Any], check: SanityCheck = FIRST_SANITY) -> str:
    """The sanity check beside the primary run and beside every earlier sanity check whose result is stored, all
    scored with amendments 5 and 6."""
    columns: list[tuple[str, str, Mapping[str, Any]]] = [
        ("Before", "benchmarks/results/live/investigator-live-dev-amended-scoring.md", before)
    ]
    for earlier in SANITY_CHECKS.values():
        if earlier == check:
            break
        stored = earlier.folder() / f"{earlier.stem}.json"
        if stored.exists():
            columns.append(
                (f"After {earlier.amendments}", f"{earlier.stem}.md", json.loads(stored.read_text(encoding="utf-8")))
            )
    columns.append((f"After {check.amendments}", f"{check.stem}.md", after))
    numbers = [comparison_numbers(result) for _name, _file, result in columns]
    lines = [
        f"# Before and after {check.amendments}, on the 18 dev incidents: a SANITY CHECK, NOT EVIDENCE",
        "",
        'The amendments were written from the "before" results of these same incidents. A better "after" shows they'
        " took effect; it does not show they work on incidents they were not written from. Only the held-out split"
        " (Milestone 9) can show that. Simulated system, synthetic data.",
        "",
        *(
            f"- {name}: `{file}` (prompt `{result['prompt_version']}`, messages `{result['message_format_version']}`)."
            f" Complete: {'yes' if result['complete'] else 'NO'}."
            for name, file, result in columns
        ),
        f"- After {check.amendments} is labelled: **{after['label']}**",
        "- All scored with amendments 5 and 6. Runs lost to the connection count as no answer, as pre-registered,"
        " unless the result names the re-run that replaced them.",
        "",
        "| | " + " | ".join(name for name, _file, _result in columns) + " |",
        "|---|" + "---|" * len(columns),
        *(f"| {row} | " + " | ".join(str(n[row]) for n in numbers) + " |" for row in numbers[0]),
        "",
        "Only S18 is real alert noise among the 18 dev incidents, so dev can show overcorrection in 3 runs at most.",
    ]
    return "\n".join(lines) + "\n"


def amended_view() -> dict[str, Any]:
    """The stored primary run, scored with amendments 5 and 6. Offline: reads files, sends nothing."""
    primary = spend.Ledger(LIVE_FOLDER / "call-ledger.jsonl", spend.OWNER_CAP_USD, spend.LIVE)
    result = build(LIVE_FOLDER, spend.LIVE, APPROVED_MODEL, primary, plan(PASSES), amended=True)
    result["label"] = AMENDED_VIEW_LABEL
    return result


# ---------- the command ----------


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None, *, client: Any = None) -> int:
    parser = argparse.ArgumentParser(description="The Phase 7 live run on the dev incidents, and its dry run")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--estimate", action="store_true", help="show what would run and the most it could cost")
    mode.add_argument("--dry-run", action="store_true", help="the whole runner with a scripted client: $0")
    mode.add_argument("--live", action="store_true", help="call the model: needs the owner's go-ahead")
    mode.add_argument(
        "--rescore-amended",
        action="store_true",
        help="score the stored primary run with amendments 5 and 6 (offline, $0); the pre-registered file stays",
    )
    parser.add_argument("--confirm", default="", help=f'for --live: the owner\'s exact words, "{CONFIRMATION}"')
    parser.add_argument("--cap-usd", type=float, default=spend.OWNER_CAP_USD, help="total cap; at most the owner's")
    parser.add_argument("--passes", type=int, default=PASSES, help="runs per incident")
    parser.add_argument("--only", nargs="*", default=[], help="only these scenarios, e.g. S05 (a first small check)")
    parser.add_argument("--folder", type=Path, help="where a dry run writes (default: .live-dry-run/)")
    parser.add_argument(
        "--after-amendments",
        nargs="?",
        const=FIRST_SANITY.name,
        choices=sorted(SANITY_CHECKS),
        help="a sanity check (7-8, the default, or 10): its own folder and ledger, scored with amendments 5 and 6",
    )
    parser.add_argument(
        "--rerun-connection-losses",
        action="store_true",
        help="with --after-amendments: re-run, once each, only its runs lost to connection errors (amendment 10)",
    )
    parser.add_argument(
        "--rerun-infrastructure",
        action="store_true",
        help="with --live: re-run only the runs that lost their connection, into infrastructure-reruns/",
    )
    args = parser.parse_args(argv)
    if args.rescore_amended:
        result = amended_view()
        write_result(LIVE_FOLDER, result, redact.Redactor())  # the stored runs were redacted when written
        print(json.dumps(result["registered_thresholds_amended"], indent=2))
        return 0
    if env is None:
        from dotenv import load_dotenv

        load_dotenv(override=False)  # values stay in this process; nothing is printed
        env = os.environ
    unknown = sorted(set(args.only) - set(catalog.SCENARIOS))
    if unknown or not 1 <= args.passes <= PASSES:
        print(f"refused: unknown scenario(s) {unknown} or --passes outside 1..{PASSES}", file=sys.stderr)
        return REFUSED
    if not 0 < args.cap_usd <= spend.OWNER_CAP_USD:
        print(
            f"refused: --cap-usd must be above 0 and at most ${spend.OWNER_CAP_USD:.2f}, the cap the owner approved."
            " Raising it is the owner's decision, not a flag",
            file=sys.stderr,
        )
        return REFUSED
    if args.folder and not args.dry_run:
        print("refused: --folder is for a dry run; live results have one place", file=sys.stderr)
        return REFUSED
    if args.rerun_infrastructure:
        if not args.live or args.only or args.passes != PASSES or args.after_amendments:
            print("refused: --rerun-infrastructure goes with --live alone (no --only, no --passes)", file=sys.stderr)
            return REFUSED
        return rerun_infrastructure(args.confirm, args.cap_usd, env, client)

    if args.rerun_connection_losses and not args.after_amendments:
        print("refused: --rerun-connection-losses goes with --after-amendments", file=sys.stderr)
        return REFUSED

    # The estimate reads the live ledger (it writes nothing), so it shows what is really left under the cap.
    label = spend.DRY_RUN if args.dry_run else spend.LIVE
    folder = (args.folder or DRY_RUN_FOLDER) if args.dry_run else LIVE_FOLDER
    check = SANITY_CHECKS[args.after_amendments] if args.after_amendments else None
    if check:
        folder = folder / check.dry_subfolder if args.dry_run else check.folder()
        problem = "" if args.dry_run else sanity_live_problem(check)
        if problem and (args.live or args.rerun_connection_losses):
            print(problem, file=sys.stderr)
            return REFUSED
    scored = plan(args.passes, tuple(args.only))
    planned, run_folder = scored, folder
    if check and args.rerun_connection_losses:
        lost = infrastructure_failures(folder, label, scored)
        planned = [replace(item, suffix=CONNECTION_RERUN_SUFFIX) for item in lost]
        run_folder = folder / CONNECTION_RERUNS
        if not planned:
            print("NOT RUN: no run of this sanity check was lost to connection errors", file=sys.stderr)
            return NOT_RUN
    try:
        total, per_run = caps(env, args.cap_usd)
        if check and not args.dry_run:
            ledger = after_ledger(total, check=check)
        else:
            ledger = spend.Ledger(folder / "call-ledger.jsonl", total, label)
    except spend.LedgerProblem as untrusted:
        print(f"refused: {untrusted}", file=sys.stderr)
        return REFUSED
    left = [item for item in planned if not run_path(run_folder, item.run_id(label)).exists()]
    price = spend.price_for(APPROVED_MODEL)

    if args.estimate:
        print(
            json.dumps(
                {
                    "runs_planned": len(planned),
                    "runs_stored_already": len(planned) - len(left),
                    "cap_usd": ledger.cap_usd,
                    "counted_so_far_usd": round(ledger.spent_usd(), 6),
                    **(
                        {"phase7_counted_before_this_ledger_usd": round(spent_before_the_sanity_check(check), 6)}
                        if check and not args.dry_run
                        else {}
                    ),
                    **({"connection_reruns": [item.run_id(label) for item in left]} if run_folder != folder else {}),
                    "per_run_limit_usd": per_run,
                    "most_the_runs_left_could_cost_usd": round(len(left) * per_run, 2),
                    "would_start": not start_problem(ledger, len(left), per_run),
                    "price": spend.price_json(price),
                    "model": APPROVED_MODEL,
                    "nothing_was_sent": True,
                },
                indent=2,
            )
        )
        return 0

    if args.live:
        problems = live_problems(env, args.confirm)
        if problems:
            print("NOT RUN: a live run needs the owner's go-ahead and these settings:", file=sys.stderr)
            for problem in problems:
                print(f"  - {problem}", file=sys.stderr)
            return NOT_RUN
    refusal = start_problem(ledger, len(left), per_run)
    if refusal:
        print(refusal, file=sys.stderr)
        return REFUSED

    redactor = redact.from_env(env)
    if client is None:
        client = live.anthropic_client(env["ANTHROPIC_API_KEY"]) if args.live else DryRunClient()
    model = env["ANTHROPIC_MODEL"].strip() if args.live else APPROVED_MODEL
    print(f"{label}: {len(left)} run(s) to do, {cap_line(ledger, total)}, per run ${per_run:.2f}")
    print(f"{label}: ${ledger.spent_usd():.4f} counted so far")
    outcome = execute(
        planned,
        client=client,
        model=model,
        ledger=ledger,
        folder=run_folder,
        label=label,
        per_run=per_run,
        redactor=redactor,
        sleep=SLEEP,
    )
    if check:
        result = sanity_result(check, folder, label, model, ledger, scored)
    else:
        result = build(folder, label, model, ledger, planned)
    write_result(folder, result, redactor)
    if check:
        comparison = before_and_after(amended_view(), result, check)
        (folder / "before-and-after.md").write_text(comparison, encoding="utf-8", newline="\n")
    if outcome["stopped"]:
        print(outcome["stopped"], file=sys.stderr)
    print(json.dumps({"outcome": outcome | {"done": len(outcome["done"])}, "ledger": ledger.summary()}, indent=2))
    return 0 if result["complete"] else REFUSED


def rerun_infrastructure(confirm: str, asked_cap: float, env: Mapping[str, str], client: Any) -> int:
    """Re-run, once each, the stored live runs that ended on connection errors. The primary files are not touched:
    the re-runs, their ledger and the supplementary result go under `infrastructure-reruns/`."""
    problems = live_problems(env, confirm)
    if problems:
        print("NOT RUN: a live run needs the owner's go-ahead and these settings:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return NOT_RUN
    try:
        total, per_run = caps(env, asked_cap)
        primary = spend.Ledger(LIVE_FOLDER / "call-ledger.jsonl", total, spend.LIVE)
        reruns = rerun_ledger(primary, RERUN_FOLDER)
    except spend.LedgerProblem as untrusted:
        print(f"refused: {untrusted}", file=sys.stderr)
        return REFUSED
    failed = infrastructure_failures(LIVE_FOLDER, spend.LIVE, plan(PASSES))
    if not failed:
        print("NOT RUN: no stored run ended on connection errors, so there is nothing to re-run", file=sys.stderr)
        return NOT_RUN
    again = [replace(item, suffix=RERUN_SUFFIX) for item in failed]
    left = [item for item in again if not run_path(RERUN_FOLDER, item.run_id(spend.LIVE)).exists()]
    refusal = start_problem(reruns, len(left), per_run)
    if refusal:
        print(refusal, file=sys.stderr)
        return REFUSED
    redactor = redact.from_env(env)
    if client is None:
        client = live.anthropic_client(env["ANTHROPIC_API_KEY"])
    model = env["ANTHROPIC_MODEL"].strip()
    print(f"infrastructure re-runs: {len(left)} to do: {', '.join(i.run_id(spend.LIVE) for i in left)}")
    print(f"cap for the re-runs: ${reruns.cap_usd:.4f} (what the primary run left of ${total:.2f})")
    outcome = execute(
        again,
        client=client,
        model=model,
        ledger=reruns,
        folder=RERUN_FOLDER,
        label=spend.LIVE,
        per_run=per_run,
        redactor=redactor,
    )
    result = supplementary(LIVE_FOLDER, RERUN_FOLDER, model, primary, reruns)
    write_result(RERUN_FOLDER, result, redactor)
    if outcome["stopped"]:
        print(outcome["stopped"], file=sys.stderr)
    print(json.dumps({"outcome": outcome | {"done": len(outcome["done"])}, "ledger": reruns.summary()}, indent=2))
    return 0 if not outcome["not_run"] else REFUSED


if __name__ == "__main__":
    sys.exit(main())
