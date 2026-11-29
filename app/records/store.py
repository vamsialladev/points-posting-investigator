"""Store a finished run: one transaction, insert only, once per run ID.

    recorder = RunRecorder(engine_from_env(os.environ))
    recorder.save(investigation, question, snapshot)

The engine logs in as `investigator_recorder`, which may only INSERT. A second save of the same run is refused by
the primary key and reported as `AlreadyRecorded`; it changes nothing.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import Engine, create_engine, insert
from sqlalchemy.exc import IntegrityError

from app.db.roles import RECORDER, Database, runtime_url
from app.evidence.model import Snapshot
from app.investigator.loop import Investigation, Question
from app.records.tables import investigation_run, tool_call

PASSWORD_VARIABLE = "RECORDER_DB_PASSWORD"  # noqa: S105 (the variable's name, not a value)


class AlreadyRecorded(Exception):
    """This run ID is stored already. Records are written once and never replaced."""


def run_row(investigation: Investigation, question: Question, snapshot: Snapshot) -> dict[str, Any]:
    return {
        "run_id": investigation.run_id,
        "provider": investigation.provider,
        "model": investigation.model,
        "prompt_version": investigation.prompt_version,
        "tools": list(investigation.tools),
        "question": question.to_json(),
        "evidence_since": snapshot.since,
        "evidence_taken_at": snapshot.taken_at,
        "evidence_items": len(snapshot.items),
        "stop_reason": investigation.stop_reason,
        "steps": investigation.steps,
        "tool_calls": investigation.tool_calls,
        "denied_calls": investigation.denied_calls,
        "false_claims": investigation.false_claims,
        "removed": list(investigation.removed),
        "refused_proposal": investigation.refused_proposal,
        "input_tokens": investigation.usage.input_tokens,
        "output_tokens": investigation.usage.output_tokens,
        "cost_usd": investigation.usage.cost_usd,
        "duration_ms": round(investigation.duration_seconds * 1000, 3),
        "answer": investigation.answer.model_dump(mode="json") if investigation.answer else None,
        "fallback": investigation.fallback,
    }


def tool_rows(investigation: Investigation) -> list[dict[str, Any]]:
    return [
        {
            "run_id": investigation.run_id,
            "position": position,
            "step": record.step,
            "tool": record.tool,
            "decision": record.decision,
            "reason": record.reason,
            "arguments": record.arguments,
            "evidence_ids": list(record.evidence_ids),
            "duration_ms": round(record.duration_ms, 3),
        }
        for position, record in enumerate(investigation.audit)
    ]


class RunRecorder:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def save(self, investigation: Investigation, question: Question, snapshot: Snapshot) -> int:
        """Store the run and its tool requests together, or neither. Returns the number of tool rows."""
        calls = tool_rows(investigation)
        try:
            with self.engine.begin() as conn:
                conn.execute(insert(investigation_run), [run_row(investigation, question, snapshot)])
                # One statement per row: a single-row insert is the shape that once lost log lines to RETURNING.
                for row in calls:
                    conn.execute(insert(tool_call), [row])
        except IntegrityError as error:
            if getattr(error.orig, "sqlstate", "") == "23505":  # unique_violation
                raise AlreadyRecorded(investigation.run_id) from None
            raise
        return len(calls)


def engine_from_env(env: Mapping[str, str]) -> Engine:
    """An engine for the insert-only role, from RECORDER_DB_PASSWORD. Never an owner or a reading role."""
    password = env.get(PASSWORD_VARIABLE, "")
    if not password:
        raise ValueError(f"{PASSWORD_VARIABLE} is not set")
    database = Database("investigator", env.get("DB_PREFIX", ""))
    url = runtime_url(
        database,
        password,
        host=env.get("POSTGRES_HOST", "localhost"),
        port=int(env.get("POSTGRES_PORT", "5432")),
        role=RECORDER,
    )
    return create_engine(url, pool_pre_ping=True)
