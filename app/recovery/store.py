"""Postgres for the desk and the replayer. Each logs in as its own role; neither may UPDATE or DELETE a record.

A state row and its audit event are written in one transaction, so one can't exist without the other.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import IntegrityError

from app.db.roles import DESK, REPLAYER, Database, runtime_url
from app.recovery.model import Approval, ApprovalState, AuditEvent, Proposal, StoredRun, Target

PASSWORD_VARIABLES = {DESK: "DESK_DB_PASSWORD", REPLAYER: "REPLAYER_DB_PASSWORD"}

_AUDIT = text(
    "INSERT INTO recovery_audit (kind, run_id, proposal_id, version, approval_id, actor, detail)"
    " VALUES (:kind, :run_id, :proposal_id, :version, :approval_id, :actor, CAST(:detail AS jsonb))"
)
_PROPOSAL = text(
    "SELECT proposal_id, version, run_id, action, root_cause, requested_by, message_set, binding_hash"
    " FROM recovery_proposal WHERE proposal_id = :proposal_id AND version = :version"
)
_ADD_PROPOSAL = text(
    "INSERT INTO recovery_proposal"
    " (proposal_id, version, run_id, action, root_cause, requested_by, message_set, binding_hash)"
    " VALUES (:proposal_id, :version, :run_id, :action, :root_cause, :requested_by,"
    " CAST(:message_set AS jsonb), :binding_hash)"
)
_ADD_APPROVAL = text(
    "INSERT INTO recovery_approval"
    " (approval_id, proposal_id, version, requested_by, binding_hash, approved_by, approved_at, expires_at)"
    " VALUES (:approval_id, :proposal_id, :version, :requested_by, :binding_hash, :approved_by, now(),"
    " now() + make_interval(secs => :ttl))"
)
_APPROVAL = text(
    """
    SELECT a.approval_id, a.proposal_id, a.version, a.requested_by, a.binding_hash, a.approved_by,
           a.expires_at > now() AS live,
           EXISTS (SELECT 1 FROM recovery_proposal n
                   WHERE n.proposal_id = a.proposal_id AND n.version > a.version) AS superseded,
           EXISTS (SELECT 1 FROM replay_claim c WHERE c.approval_id = a.approval_id) AS claimed
    FROM recovery_approval a WHERE a.approval_id = :approval_id
    """
)
# The fence: the claim is written only while the approval is still live and still the latest version, and the
# approval is its primary key, so a second executor is refused by the database.
_CLAIM = text(
    """
    INSERT INTO replay_claim (approval_id, executor)
    SELECT a.approval_id, :executor FROM recovery_approval a
    WHERE a.approval_id = :approval_id AND a.expires_at > now()
      AND NOT EXISTS (SELECT 1 FROM recovery_proposal n
                      WHERE n.proposal_id = a.proposal_id AND n.version > a.version)
    """
)
_FINGERPRINT = text("SELECT * FROM replay_fingerprint(CAST(:ids AS text[]))")
_REOPEN = text("SELECT replayed_event, outcome FROM replay_reopen(CAST(:ids AS text[]), CAST(:digests AS text[]))")


def _write_audit(conn: Connection, event: AuditEvent) -> None:
    conn.execute(
        _AUDIT,
        {
            "kind": event.kind,
            "run_id": event.run_id,
            "proposal_id": event.proposal_id,
            "version": event.version,
            "approval_id": event.approval_id,
            "actor": event.actor,
            "detail": json.dumps(event.detail, sort_keys=True),
        },
    )


def _unique(error: IntegrityError) -> bool:
    return getattr(error.orig, "sqlstate", "") == "23505"


def _proposal(conn: Connection, proposal_id: str, version: int) -> Proposal | None:
    row = conn.execute(_PROPOSAL, {"proposal_id": proposal_id, "version": version}).one_or_none()
    if row is None:
        return None
    fields: dict[str, Any] = dict(row._mapping)
    fields["message_set"] = tuple(fields["message_set"])
    return Proposal(**fields)


class _Audited:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def audit(self, event: AuditEvent) -> None:
        with self.engine.begin() as conn:
            _write_audit(conn, event)

    def proposal(self, proposal_id: str, version: int) -> Proposal | None:
        with self.engine.connect() as conn:
            return _proposal(conn, proposal_id, version)


class DeskRecords(_Audited):
    """Runs as `investigator_desk`."""

    def run(self, run_id: str) -> StoredRun | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                text("SELECT run_id, answer FROM investigation_run WHERE run_id = :run_id"), {"run_id": run_id}
            ).one_or_none()
        return StoredRun(row.run_id, row.answer) if row else None

    def latest_version(self, proposal_id: str) -> int:
        with self.engine.connect() as conn:
            query = text("SELECT coalesce(max(version), 0) FROM recovery_proposal WHERE proposal_id = :proposal_id")
            return int(conn.execute(query, {"proposal_id": proposal_id}).scalar_one())

    def _exists(self, query: str, proposal_id: str, version: int) -> bool:
        with self.engine.connect() as conn:
            found = conn.execute(text(query), {"proposal_id": proposal_id, "version": version}).first()
        return found is not None

    def approved(self, proposal_id: str, version: int) -> bool:
        return self._exists(
            "SELECT 1 FROM recovery_approval WHERE proposal_id = :proposal_id AND version = :version",
            proposal_id,
            version,
        )

    def rejected(self, proposal_id: str, version: int) -> bool:
        return self._exists(
            "SELECT 1 FROM recovery_audit WHERE kind = 'rejected' AND proposal_id = :proposal_id"
            " AND version = :version",
            proposal_id,
            version,
        )

    def add_proposal(self, proposal: Proposal, audit: AuditEvent) -> None:
        values = {name: getattr(proposal, name) for name in proposal.__dataclass_fields__}
        values["message_set"] = json.dumps(list(proposal.message_set), sort_keys=True)
        with self.engine.begin() as conn:
            conn.execute(_ADD_PROPOSAL, values)
            _write_audit(conn, audit)

    def add_approval(self, approval: Approval, ttl_seconds: float, audit: AuditEvent) -> None:
        values = {name: getattr(approval, name) for name in approval.__dataclass_fields__}
        with self.engine.begin() as conn:
            conn.execute(_ADD_APPROVAL, values | {"ttl": ttl_seconds})
            _write_audit(conn, audit)

    def trail(self, run_id: str) -> list[dict[str, Any]]:
        """The audit events of one run, oldest first."""
        query = text(
            "SELECT id, at, kind, proposal_id, version, approval_id, actor, detail FROM recovery_audit"
            " WHERE run_id = :run_id ORDER BY id"
        )
        with self.engine.connect() as conn:
            return [dict(row._mapping) for row in conn.execute(query, {"run_id": run_id})]


class DeskPipeline:
    """Runs as `posting_desk`: it may call `replay_fingerprint` and nothing else."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def fingerprints(self, event_ids: tuple[str, ...]) -> list[Target]:
        with self.engine.connect() as conn:
            rows = conn.execute(_FINGERPRINT, {"ids": list(event_ids)}).all()
        return [
            Target(**{("event_id" if name == "found_event" else name): value for name, value in row._mapping.items()})
            for row in rows
        ]


class ReplayRecords(_Audited):
    """Runs as `investigator_replayer`: it can't write a proposal or an approval."""

    def approval(self, approval_id: str) -> ApprovalState | None:
        with self.engine.connect() as conn:
            row = conn.execute(_APPROVAL, {"approval_id": approval_id}).one_or_none()
        if row is None:
            return None
        approval = Approval(
            row.approval_id, row.proposal_id, row.version, row.requested_by, row.binding_hash, row.approved_by
        )
        return ApprovalState(approval, bool(row.live), bool(row.superseded), bool(row.claimed))

    def claim(self, approval_id: str, executor: str, audit: AuditEvent) -> str:
        """`claimed`, `taken` (another executor has it) or `stale` (expired or superseded meanwhile)."""
        try:
            with self.engine.begin() as conn:
                written = conn.execute(_CLAIM, {"approval_id": approval_id, "executor": executor}).rowcount
                if written != 1:
                    return "stale"
                _write_audit(conn, audit)
        except IntegrityError as error:
            if _unique(error):
                return "taken"
            raise
        return "claimed"

    def outcomes(self, approval_id: str) -> dict[str, str]:
        query = text("SELECT event_id, outcome FROM replay_outcome WHERE approval_id = :approval_id")
        with self.engine.connect() as conn:
            return {row.event_id: row.outcome for row in conn.execute(query, {"approval_id": approval_id})}

    def add_outcome(self, approval_id: str, event_id: str, outcome: str, audit: AuditEvent) -> bool:
        """False when this event's outcome is recorded already; nothing is written then."""
        insert = text(
            "INSERT INTO replay_outcome (approval_id, event_id, outcome) VALUES (:approval_id, :event_id, :outcome)"
        )
        try:
            with self.engine.begin() as conn:
                conn.execute(insert, {"approval_id": approval_id, "event_id": event_id, "outcome": outcome})
                _write_audit(conn, audit)
        except IntegrityError as error:
            if _unique(error):
                return False
            raise
        return True


class ReplayPipeline:
    """Runs as `posting_replayer`: it may call `replay_reopen` and nothing else. It can't read a row."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def reopen(self, event_ids: tuple[str, ...], digests: tuple[str, ...]) -> dict[str, str]:
        with self.engine.begin() as conn:
            rows = conn.execute(_REOPEN, {"ids": list(event_ids), "digests": list(digests)}).all()
        return {row.replayed_event: row.outcome for row in rows}


def engines_from_env(env: Mapping[str, str], role: str) -> tuple[Engine, Engine]:
    """(recovery records, posting database) engines for the desk or the replayer, from that role's password."""
    variable = PASSWORD_VARIABLES[role]
    password = env.get(variable, "")
    if not password:
        raise ValueError(f"{variable} is not set")
    host, port = env.get("POSTGRES_HOST", "localhost"), int(env.get("POSTGRES_PORT", "5432"))
    prefix = env.get("DB_PREFIX", "")
    records = create_engine(runtime_url(Database("investigator", prefix), password, host, port, role))
    posting = create_engine(runtime_url(Database("posting", prefix), password, host, port, role))
    return records, posting
