"""The ledger's state in a proposal, and an audit kind for requests that name nothing stored (ADR-0028).

- `recovery_proposal.ledger_state`: the ledger's credits for the proposal's stays when it was written. It is part
  of the binding hash, so a proposal written before this revision no longer matches its stored hash and can't be
  approved or executed (`proposal_altered`). That is the safe direction: write a new proposal.
- `recovery_audit.run_id` may be null for one kind only, `not_found`.

The downgrade deletes nothing. It fails while a `not_found` row exists, because the old table can't hold one.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

# Written out, not imported: a migration is a record of what was created on this date.
KINDS_BEFORE = (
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
KINDS = (*KINDS_BEFORE, "not_found")


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.add_column(
        "recovery_proposal",
        sa.Column("ledger_state", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.alter_column("recovery_proposal", "ledger_state", server_default=None)  # every new row must state it
    op.alter_column("recovery_audit", "run_id", existing_type=sa.Text(), nullable=True)
    op.drop_constraint("audit_kind_known", "recovery_audit", type_="check")
    op.create_check_constraint("audit_kind_known", "recovery_audit", f"kind IN ({_in(KINDS)})")
    op.create_check_constraint(
        "audit_names_a_run_unless_not_found", "recovery_audit", "(run_id IS NULL) = (kind = 'not_found')"
    )


def downgrade() -> None:
    op.drop_constraint("audit_names_a_run_unless_not_found", "recovery_audit", type_="check")
    op.drop_constraint("audit_kind_known", "recovery_audit", type_="check")
    op.create_check_constraint("audit_kind_known", "recovery_audit", f"kind IN ({_in(KINDS_BEFORE)})")
    op.alter_column("recovery_audit", "run_id", existing_type=sa.Text(), nullable=False)
    op.drop_column("recovery_proposal", "ledger_state")
