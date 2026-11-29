"""Investigate the evidence as it is now, or a stored snapshot. Mock provider only until Phase 7.

    python -m app.investigate --minutes 15 [--member GR-30001] [--stay BR-0001] [--record] [--out run.json]
    python -m app.investigate --snapshot benchmarks/snapshots/dev/S05-run0.json

What it does, in order:
1. takes one read-only snapshot of the evidence (the `*_investigator` database roles and the `investigator` Kafka
   login), or loads a stored one;
2. runs the bounded investigator on that snapshot with the deterministic mock provider;
3. with `--record`, stores the run and its tool requests through the insert-only `investigator_recorder` role;
4. prints the run as JSON.

It changes nothing in the pipeline: it can't post, replay or approve. The mock provider is the rules baseline
behind the tool interface; its output is labelled `mock` and says nothing about what a model would do. A live
provider is Phase 7 and is NOT RUN here.

Spans are exported only when OTEL_EXPORTER_OTLP_ENDPOINT is set (app/telemetry/genai.py).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.evidence.model import Snapshot
from app.investigator import loop, provider
from app.investigator.observe import Observer
from app.records.store import AlreadyRecorded, RunRecorder, engine_from_env
from app.telemetry import genai

DEFAULT_QUESTION = "Why didn't these points post?"
LABEL = "mock provider (the rules baseline behind the tool interface): not a model's result"
REFUSED, FAILED = 2, 1


def live_snapshot(env: Mapping[str, str], minutes: float) -> Snapshot:
    """One snapshot through the read-only logins. Raises ValueError (naming the variable) when a login is missing."""
    from app.evidence.snapshot import collect, reader_from_env
    from app.evidence.store import EvidenceStore, engines_from_env

    store = EvidenceStore(engines_from_env(env))
    return collect(store, reader_from_env(env), datetime.now(UTC) - timedelta(minutes=minutes))


def stored_snapshot(path: Path) -> Snapshot:
    return Snapshot.from_json(json.loads(path.read_text(encoding="utf-8")))


def run(
    snapshot: Snapshot,
    question: loop.Question,
    *,
    recorder: RunRecorder | None = None,
    observer: Observer | None = None,
    run_id: str | None = None,
) -> tuple[loop.Investigation, dict[str, Any]]:
    """Investigate and, when a recorder is given, store the run. Returns the run and what was stored."""
    investigation = loop.investigate(snapshot, question, provider.MockProvider(), run_id=run_id, observer=observer)
    stored: dict[str, Any] = {"recorded": False}
    if recorder is not None:
        stored = {"recorded": True, "tool_rows": recorder.save(investigation, question, snapshot)}
    return investigation, stored


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Investigate current or stored evidence with the mock provider")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--minutes", type=float, default=15.0, help="how far back to read live evidence")
    source.add_argument("--snapshot", type=Path, help="investigate this stored snapshot instead of the stack")
    parser.add_argument("--question", default=DEFAULT_QUESTION)
    parser.add_argument("--member", help="the member the question is about, e.g. GR-30001")
    parser.add_argument("--stay", help="the stay the question is about, e.g. BR-0001")
    parser.add_argument("--correlation-id", help="the correlation ID the question is about")
    parser.add_argument("--provider", default="mock", choices=["mock"], help="a live provider is Phase 7: NOT RUN")
    parser.add_argument("--record", action="store_true", help="store the run (insert-only role)")
    parser.add_argument("--out", type=Path, help="write the run here instead of printing it")
    args = parser.parse_args(argv)
    if env is None:
        from dotenv import load_dotenv

        load_dotenv(override=False)  # values stay in this process; nothing is printed
        env = os.environ
    if not 0 < args.minutes <= 24 * 60:
        raise SystemExit("--minutes must be above 0 and at most 1440")

    try:
        snapshot = stored_snapshot(args.snapshot) if args.snapshot else live_snapshot(env, args.minutes)
        recorder = RunRecorder(engine_from_env(env)) if args.record else None
        tracing = genai.provider_from_env(env)
    except ValueError as refusal:  # a missing login: named, never guessed around
        print(f"refused: {refusal}", file=sys.stderr)
        return REFUSED
    except OSError as error:
        print(f"refused: the snapshot can't be read ({type(error).__name__})", file=sys.stderr)
        return REFUSED

    question = loop.Question(
        args.question, member_number=args.member, stay_id=args.stay, correlation_id=args.correlation_id
    )
    observer = genai.SpanObserver(tracing) if tracing is not None else None
    try:
        investigation, stored = run(snapshot, question, recorder=recorder, observer=observer)
    except AlreadyRecorded as error:
        print(f"refused: run {error} is stored already", file=sys.stderr)
        return REFUSED
    finally:
        if tracing is not None:
            tracing.shutdown()  # flushes the batch; an unreachable collector is logged by the SDK, not raised

    report = {
        "label": LABEL,
        "evidence": {
            "source": "stored snapshot" if args.snapshot else "live, read-only",
            "since": snapshot.since,
            "taken_at": snapshot.taken_at,
            "items": len(snapshot.items),
            "truncated": list(snapshot.truncated),
        },
        "stored": stored,
        "spans_exported": tracing is not None,
        "run": investigation.to_json(),
    }
    text = json.dumps(report, indent=2, default=str)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"{investigation.stop_reason}: {investigation.steps} steps, {investigation.tool_calls} tool calls"
              f" -> {args.out}")  # fmt: skip
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
