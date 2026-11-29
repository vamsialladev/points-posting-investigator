"""The investigator database: one row per run and one per tool request (RFC-0002 Phase 4, ADR-0026).

Revision ID: 0001
Revises:
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Written out, not imported: a migration is a record of what was created on this date.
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


def upgrade() -> None:
    stops = ", ".join(f"'{reason}'" for reason in STOP_REASONS)
    op.create_table(
        "investigation_run",
        sa.Column("run_id", sa.Text(), primary_key=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("tools", JSONB(), nullable=False),
        sa.Column("question", JSONB(), nullable=False),
        sa.Column("evidence_since", sa.Text(), nullable=False),
        sa.Column("evidence_taken_at", sa.Text(), nullable=False),
        sa.Column("evidence_items", sa.Integer(), nullable=False),
        sa.Column("stop_reason", sa.Text(), nullable=False),
        sa.Column("steps", sa.Integer(), nullable=False),
        sa.Column("tool_calls", sa.Integer(), nullable=False),
        sa.Column("denied_calls", sa.Integer(), nullable=False),
        sa.Column("false_claims", sa.Integer(), nullable=False),
        sa.Column("removed", JSONB(), nullable=False),
        sa.Column("refused_proposal", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.Column("answer", JSONB()),
        sa.Column("fallback", JSONB()),
        sa.CheckConstraint(f"stop_reason IN ({stops})", name="run_stop_reason_known"),
        sa.CheckConstraint("char_length(run_id) BETWEEN 1 AND 64", name="run_id_bounded"),
        sa.CheckConstraint("(answer IS NULL) <> (fallback IS NULL)", name="run_answer_or_fallback"),
        sa.CheckConstraint(
            "steps >= 0 AND tool_calls >= 0 AND denied_calls >= 0 AND false_claims >= 0 AND input_tokens >= 0"
            " AND output_tokens >= 0 AND cost_usd >= 0 AND duration_ms >= 0",
            name="run_counts_not_negative",
        ),
    )
    op.create_index("investigation_run_recorded_at_idx", "investigation_run", ["recorded_at"])
    op.create_table(
        "tool_call",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("run_id", sa.Text(), sa.ForeignKey("investigation_run.run_id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("tool", sa.Text(), nullable=False),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("arguments", JSONB(), nullable=False),
        sa.Column("evidence_ids", JSONB(), nullable=False),
        sa.Column("duration_ms", sa.Float(), nullable=False),
        sa.CheckConstraint("decision IN ('allowed', 'denied')", name="tool_call_decision_known"),
        sa.CheckConstraint("char_length(tool) <= 80", name="tool_call_name_bounded"),
        sa.UniqueConstraint("run_id", "position", name="tool_call_once_per_position"),
    )


def downgrade() -> None:
    for table in ("tool_call", "investigation_run"):
        op.drop_table(table)
