"""The `investigator` database: what each run was, did and concluded (spec E6, AI-08; RFC-0002 "Its own records").

- `investigation_run`: one row per run. Provider, model, prompt version, tools offered, token counts, cost,
  duration and stop reason, plus the verified answer (or the rules baseline's fallback report) as JSON, so a
  corrected scorer can re-score a stored run.
- `tool_call`: one row per tool request, allowed or denied, in order. A denied request keeps its argument names
  only, never their values.

Proposals and approvals are Phase 5 and get their own tables then.

A run made by a mock provider says so in `provider` and `model`; nothing here can present it as a live run.
Member and stay numbers inside `question` and `answer` are synthetic.
"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.investigator.loop import STOP_REASONS

metadata = MetaData()

_STOPS = ", ".join(f"'{reason}'" for reason in STOP_REASONS)

investigation_run = Table(
    "investigation_run",
    metadata,
    Column("run_id", Text, primary_key=True),
    Column("recorded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("provider", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("prompt_version", Text, nullable=False),
    Column("tools", JSONB, nullable=False),
    Column("question", JSONB, nullable=False),
    Column("evidence_since", Text, nullable=False),  # the snapshot's window, as the snapshot states it
    Column("evidence_taken_at", Text, nullable=False),
    Column("evidence_items", Integer, nullable=False),
    Column("stop_reason", Text, nullable=False),
    Column("steps", Integer, nullable=False),
    Column("tool_calls", Integer, nullable=False),
    Column("denied_calls", Integer, nullable=False),
    Column("false_claims", Integer, nullable=False),
    Column("removed", JSONB, nullable=False),
    Column("refused_proposal", Text, nullable=False),
    Column("input_tokens", BigInteger, nullable=False),
    Column("output_tokens", BigInteger, nullable=False),
    Column("cost_usd", Float, nullable=False),
    Column("duration_ms", Float, nullable=False),
    # `none_as_null`: Python None is stored as SQL NULL. The default stores the JSON value `null`, which is NOT
    # NULL to Postgres, so the check below refused every run (found by the first real-database run, PR #25).
    Column("answer", JSONB(none_as_null=True)),
    Column("fallback", JSONB(none_as_null=True)),
    CheckConstraint(f"stop_reason IN ({_STOPS})", name="run_stop_reason_known"),
    CheckConstraint("char_length(run_id) BETWEEN 1 AND 64", name="run_id_bounded"),
    # Exactly one of the two: a run either has a verified answer or carries the rules' report, labelled as such.
    CheckConstraint("(answer IS NULL) <> (fallback IS NULL)", name="run_answer_or_fallback"),
    CheckConstraint(
        "steps >= 0 AND tool_calls >= 0 AND denied_calls >= 0 AND false_claims >= 0 AND input_tokens >= 0"
        " AND output_tokens >= 0 AND cost_usd >= 0 AND duration_ms >= 0",
        name="run_counts_not_negative",
    ),
    Index("investigation_run_recorded_at_idx", "recorded_at"),
    # No `RETURNING` on insert: it needs SELECT, and the recorder role has INSERT only (the lesson of `log_event`).
    implicit_returning=False,
)

tool_call = Table(
    "tool_call",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("run_id", Text, ForeignKey("investigation_run.run_id"), nullable=False),
    Column("position", Integer, nullable=False),  # order within the run, from 0
    Column("step", Integer, nullable=False),
    Column("tool", Text, nullable=False),
    Column("decision", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("arguments", JSONB, nullable=False),
    Column("evidence_ids", JSONB, nullable=False),
    Column("duration_ms", Float, nullable=False),
    CheckConstraint("decision IN ('allowed', 'denied')", name="tool_call_decision_known"),
    CheckConstraint("char_length(tool) <= 80", name="tool_call_name_bounded"),
    UniqueConstraint("run_id", "position", name="tool_call_once_per_position"),
    implicit_returning=False,
)
