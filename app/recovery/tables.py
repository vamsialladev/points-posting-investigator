"""The recovery records, in the `investigator` database beside the runs they refer to (RFC-0002 Phase 5, ADR-0027).

Every table is append-only for every runtime role: no role may UPDATE or DELETE here. State is never a column
that changes; it is which rows exist. That makes each transition a fence the database holds:

- `recovery_proposal`: one row per version of a proposal. A change is a new version, never an edit.
- `recovery_approval`: at most one per proposal version. Its foreign key carries the version, the requester and
  the binding hash, so an approval can't name a hash or a requester the proposal doesn't have, and a check
  refuses an approver who is the requester.
- `replay_claim`: at most one per approval. Whoever inserts it is the one executor; an approval is single use.
- `replay_outcome`: at most one per approval and event.
- `recovery_audit`: every proposal, approval, refusal and replay step. `run_id` must be a stored run. It is
  null for one kind only, `not_found`: a request that named nothing stored, kept so that probing is visible.

People's names here are simulated local principals; real sign-in is M8.
"""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.records.tables import metadata

ACTIONS = ("dlq_replay",)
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
    "not_found",  # a request that named nothing stored; the one kind with no run reference (ADR-0028)
)


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


recovery_proposal = Table(
    "recovery_proposal",
    metadata,
    Column("proposal_id", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("run_id", Text, ForeignKey("investigation_run.run_id"), nullable=False),
    Column("action", Text, nullable=False),
    Column("root_cause", Text, nullable=False),  # the stored run's diagnosis that supports this action
    Column("requested_by", Text, nullable=False),
    Column("message_set", JSONB, nullable=False),  # the exact events, each with its content digest
    Column("binding_hash", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    # The ledger's credits for these stays when the proposal was written; part of the binding hash (ADR-0028).
    Column("ledger_state", JSONB, nullable=False),
    PrimaryKeyConstraint("proposal_id", "version", name="recovery_proposal_pkey"),
    UniqueConstraint("proposal_id", "version", "requested_by", "binding_hash", name="recovery_proposal_bound_key"),
    CheckConstraint(f"action IN ({_in(ACTIONS)})", name="proposal_action_known"),
    CheckConstraint("version >= 1", name="proposal_version_positive"),
    CheckConstraint("binding_hash ~ '^[0-9a-f]{64}$'", name="proposal_hash_is_sha256"),
    CheckConstraint("jsonb_array_length(message_set) BETWEEN 1 AND 50", name="proposal_batch_bounded"),
    implicit_returning=False,
)

recovery_approval = Table(
    "recovery_approval",
    metadata,
    Column("approval_id", Text, primary_key=True),
    Column("proposal_id", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("requested_by", Text, nullable=False),
    Column("binding_hash", Text, nullable=False),
    Column("approved_by", Text, nullable=False),
    Column("approved_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["proposal_id", "version", "requested_by", "binding_hash"],
        [
            "recovery_proposal.proposal_id",
            "recovery_proposal.version",
            "recovery_proposal.requested_by",
            "recovery_proposal.binding_hash",
        ],
        name="approval_binds_one_proposal_version",
    ),
    UniqueConstraint("proposal_id", "version", name="approval_once_per_version"),
    CheckConstraint("lower(btrim(approved_by)) <> lower(btrim(requested_by))", name="approval_by_another_person"),
    CheckConstraint("expires_at > approved_at", name="approval_expires_later"),
    implicit_returning=False,
)

replay_claim = Table(
    "replay_claim",
    metadata,
    Column("approval_id", Text, ForeignKey("recovery_approval.approval_id"), primary_key=True),
    Column("executor", Text, nullable=False),
    Column("claimed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    implicit_returning=False,
)

replay_outcome = Table(
    "replay_outcome",
    metadata,
    Column("approval_id", Text, ForeignKey("replay_claim.approval_id"), nullable=False),
    Column("event_id", Text, nullable=False),
    Column("outcome", Text, nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    PrimaryKeyConstraint("approval_id", "event_id", name="replay_outcome_pkey"),
    CheckConstraint(f"outcome IN ({_in(OUTCOMES)})", name="replay_outcome_known"),
    implicit_returning=False,
)

recovery_audit = Table(
    "recovery_audit",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column("at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("kind", Text, nullable=False),
    Column("run_id", Text, ForeignKey("investigation_run.run_id")),
    Column("proposal_id", Text),
    Column("version", Integer),
    Column("approval_id", Text),
    Column("actor", Text, nullable=False),
    Column("detail", JSONB, nullable=False),
    CheckConstraint(f"kind IN ({_in(AUDIT_KINDS)})", name="audit_kind_known"),
    CheckConstraint("char_length(actor) BETWEEN 1 AND 64", name="audit_actor_bounded"),
    CheckConstraint("(run_id IS NULL) = (kind = 'not_found')", name="audit_names_a_run_unless_not_found"),
    Index("recovery_audit_run_idx", "run_id", "id"),
    implicit_returning=False,
)
