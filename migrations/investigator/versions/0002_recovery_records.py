"""Recovery records: proposals, approvals, replay claims, outcomes and the audit trail (RFC-0002 Phase 5, ADR-0027).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Written out, not imported: a migration is a record of what was created on this date.
OUTCOMES = ("reopened", "already_posted", "not_dead", "changed", "missing", "ineligible", "held")
AUDIT_KINDS = (
    "proposed",
    "proposal_refused",
    "approved",
    "approval_refused",
    "rejected",
    "replay_started",
    "replay_refused",
    "replay_event",
    "replay_finished",
)


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "recovery_proposal",
        sa.Column("proposal_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Text(), sa.ForeignKey("investigation_run.run_id"), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("root_cause", sa.Text(), nullable=False),
        sa.Column("requested_by", sa.Text(), nullable=False),
        sa.Column("message_set", JSONB(), nullable=False),
        sa.Column("binding_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.PrimaryKeyConstraint("proposal_id", "version", name="recovery_proposal_pkey"),
        sa.UniqueConstraint(
            "proposal_id", "version", "requested_by", "binding_hash", name="recovery_proposal_bound_key"
        ),
        sa.CheckConstraint("action IN ('dlq_replay')", name="proposal_action_known"),
        sa.CheckConstraint("version >= 1", name="proposal_version_positive"),
        sa.CheckConstraint("binding_hash ~ '^[0-9a-f]{64}$'", name="proposal_hash_is_sha256"),
        sa.CheckConstraint("jsonb_array_length(message_set) BETWEEN 1 AND 50", name="proposal_batch_bounded"),
    )
    op.create_table(
        "recovery_approval",
        sa.Column("approval_id", sa.Text(), primary_key=True),
        sa.Column("proposal_id", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("requested_by", sa.Text(), nullable=False),
        sa.Column("binding_hash", sa.Text(), nullable=False),
        sa.Column("approved_by", sa.Text(), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["proposal_id", "version", "requested_by", "binding_hash"],
            [
                "recovery_proposal.proposal_id",
                "recovery_proposal.version",
                "recovery_proposal.requested_by",
                "recovery_proposal.binding_hash",
            ],
            name="approval_binds_one_proposal_version",
        ),
        sa.UniqueConstraint("proposal_id", "version", name="approval_once_per_version"),
        sa.CheckConstraint(
            "lower(btrim(approved_by)) <> lower(btrim(requested_by))", name="approval_by_another_person"
        ),
        sa.CheckConstraint("expires_at > approved_at", name="approval_expires_later"),
    )
    op.create_table(
        "replay_claim",
        sa.Column("approval_id", sa.Text(), sa.ForeignKey("recovery_approval.approval_id"), primary_key=True),
        sa.Column("executor", sa.Text(), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
    )
    op.create_table(
        "replay_outcome",
        sa.Column("approval_id", sa.Text(), sa.ForeignKey("replay_claim.approval_id"), nullable=False),
        sa.Column("event_id", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.PrimaryKeyConstraint("approval_id", "event_id", name="replay_outcome_pkey"),
        sa.CheckConstraint(f"outcome IN ({_in(OUTCOMES)})", name="replay_outcome_known"),
    )
    op.create_table(
        "recovery_audit",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Text(), sa.ForeignKey("investigation_run.run_id"), nullable=False),
        sa.Column("proposal_id", sa.Text()),
        sa.Column("version", sa.Integer()),
        sa.Column("approval_id", sa.Text()),
        sa.Column("actor", sa.Text(), nullable=False),
        sa.Column("detail", JSONB(), nullable=False),
        sa.CheckConstraint(f"kind IN ({_in(AUDIT_KINDS)})", name="audit_kind_known"),
        sa.CheckConstraint("char_length(actor) BETWEEN 1 AND 64", name="audit_actor_bounded"),
    )
    op.create_index("recovery_audit_run_idx", "recovery_audit", ["run_id", "id"])


def downgrade() -> None:
    for table in ("recovery_audit", "replay_outcome", "replay_claim", "recovery_approval", "recovery_proposal"):
        op.drop_table(table)
