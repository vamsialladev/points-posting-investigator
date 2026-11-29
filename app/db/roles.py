"""Who may connect to which database, and with which rights (RFC-0001 D9, Stage 9's owner/runtime lesson).

Each database has:
- an **owner** that owns the tables and runs migrations. It has NOLOGIN: the bootstrap connects as the Postgres
  superuser and runs migrations under `SET ROLE <owner>`, so no service ever holds an owner password.
- one or more **runtime** roles, each with only the rights its service needs:
  - `ledger_app`: the ledger mock. It can't UPDATE or DELETE a credit, so a second credit or an edited one is
    refused by Postgres even if application code is wrong.
  - `posting_app`: the posting service. It inserts postings and outbox rows, and never changes an outbox row.
  - `posting_relay`: the outbox relay (approved 2026-11-22, ADR-0014). It reads the outbox and may change only the
    delivery columns. It can't add, delete or rewrite a message, and can't read the posting table.

A prefix (`test_`, `ci_`) gives tests and local CI their own roles and databases, so they never touch the stack's.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.engine import URL

_PREFIX = re.compile(r"[a-z_]{0,16}")


@dataclass(frozen=True)
class RuntimeRole:
    suffix: str  # the role is <prefix><database>_<suffix>
    password_variable: str  # where the password comes from (.env, CI's masked value); never printed
    grants: dict[str, str]  # "KIND name" -> privileges; anything not listed is refused
    read_only: bool = False  # every transaction of this role starts read-only (a second guard behind the grants)


INVESTIGATOR = "investigator"
RECORDER = "recorder"
DESK = "desk"  # the approval desk: proposals and approvals (RFC-0002 Phase 5, ADR-0027)
REPLAYER = "replayer"  # executes an approved replay; a different login from the desk and from the investigator
# The only two things the recovery components may do in the posting database. Both are functions owned by the
# database owner (migration 0005). Neither role has any right on any table there.
FINGERPRINT_FUNCTION = "FUNCTION replay_fingerprint(text[])"
REOPEN_FUNCTION = "FUNCTION replay_reopen(text[], text[])"
# What the desk and the replayer may read in the ledger's database: which keys are credited for a stay, and with
# how many points. Never the member, the request hash or the correlation ID, and never a write (ADR-0028).
LEDGER_STATE_COLUMNS = "entry_id, idempotency_key, stay_id, points"
_LEDGER_STATE = {"TABLE credits": f"SELECT ({LEDGER_STATE_COLUMNS})"}
# Every role of the two recovery components has its own password: one role, one credential (owner, 2026-11-29).
RECOVERY_PASSWORD_VARIABLES = {
    (DESK, "investigator"): "DESK_RECORDS_DB_PASSWORD",
    (DESK, "posting"): "DESK_POSTING_DB_PASSWORD",
    (DESK, "ledger"): "DESK_LEDGER_DB_PASSWORD",
    (REPLAYER, "investigator"): "REPLAYER_RECORDS_DB_PASSWORD",
    (REPLAYER, "posting"): "REPLAYER_POSTING_DB_PASSWORD",
    (REPLAYER, "ledger"): "REPLAYER_LEDGER_DB_PASSWORD",
}


def _recovery(component: str, base: str, grants: dict[str, str], read_only: bool = False) -> RuntimeRole:
    return RuntimeRole(component, RECOVERY_PASSWORD_VARIABLES[(component, base)], grants, read_only=read_only)


# RFC-0002: the investigator and the rules baseline read stored evidence through these roles. SELECT only, on
# every database; never the raw bytes of a parked event (`raw_key`, `raw_value`), which they have no use for.
_PARKED_READABLE = (
    "id, event_id, member_number, stay_id, revision, raw_headers, source_topic, source_partition, source_offset,"
    " status, attempts, transient_failures, next_attempt_at, claimed_by, lease_until, error_class, last_error,"
    " first_failed_at, last_failed_at, parked_at, done_at, dead_at"
)


def _reader(grants: dict[str, str]) -> RuntimeRole:
    return RuntimeRole(INVESTIGATOR, "INVESTIGATOR_DB_PASSWORD", grants, read_only=True)


# tests/test_ledger_postgres.py and tests/test_relay_postgres.py check each grant against the real database, both
# what is allowed and what is not.
RUNTIME_ROLES: dict[str, tuple[RuntimeRole, ...]] = {
    "ledger": (
        RuntimeRole(
            "app",
            "LEDGER_DB_PASSWORD",
            {"TABLE credits": "SELECT, INSERT", "SEQUENCE credit_entry_seq": "USAGE"},
        ),
        # ADR-0028: the desk records the ledger's state for a proposal's stays, and the replayer reads it again
        # before it executes. Both are read-only here, twice over: a column-level SELECT and read-only sessions.
        _recovery(DESK, "ledger", _LEDGER_STATE, read_only=True),
        _recovery(REPLAYER, "ledger", _LEDGER_STATE, read_only=True),
        # The investigator reads the ledger's table, never its API: it holds no token that could credit.
        _reader({"TABLE credits": "SELECT"}),
    ),
    "posting": (
        RuntimeRole(
            "app",
            "POSTING_DB_PASSWORD",
            {
                "TABLE posting": "SELECT, INSERT",
                "TABLE outbox": "SELECT, INSERT",
                "SEQUENCE outbox_id_seq": "USAGE",
                # ADR-0016: the posting service parks events and the retry worker moves them on. Neither can
                # delete a parked event or rewrite its original bytes.
                "TABLE parked_event": "SELECT, INSERT, UPDATE (status, attempts, transient_failures, next_attempt_at,"
                " claimed_by, lease_until, error_class, last_error, first_failed_at, last_failed_at, done_at, dead_at)",
                "SEQUENCE parked_event_id_seq": "USAGE",
                "TABLE skipped_event": "SELECT, INSERT",  # D10: stale revisions, recorded once, never changed
            },
        ),
        RuntimeRole(
            "relay",
            "RELAY_DB_PASSWORD",
            {
                "TABLE outbox": "SELECT, UPDATE (status, attempts, last_error, next_attempt_at, claimed_by,"
                " lease_until, published_at, dead_at)"
            },
        ),
        # ADR-0027: the desk may ask what a parked event is (fields and a content hash, never its bytes). The
        # replayer may ask for approved dead events to be re-opened, and nothing else: it can't read a row.
        _recovery(DESK, "posting", {FINGERPRINT_FUNCTION: "EXECUTE"}),
        _recovery(REPLAYER, "posting", {REOPEN_FUNCTION: "EXECUTE"}),
        _reader(
            {
                "TABLE posting": "SELECT",
                "TABLE outbox": "SELECT",
                "TABLE parked_event": f"SELECT ({_PARKED_READABLE})",
                "TABLE skipped_event": "SELECT",
            }
        ),
    ),
    # RFC-0002, ADR-0019: stored evidence. The services may only add log lines and alert evaluations. They can't
    # read them back, change them or delete them, and can't touch the change feed, questions or runbooks.
    "ops": (
        RuntimeRole(
            "app",
            "OPS_DB_PASSWORD",
            {
                "TABLE log_event": "INSERT",
                "SEQUENCE log_event_id_seq": "USAGE",
                "TABLE alert_evaluation": "INSERT",
                "SEQUENCE alert_evaluation_id_seq": "USAGE",
            },
        ),
        _reader(
            {
                "TABLE log_event": "SELECT",
                "TABLE change_event": "SELECT",
                "TABLE member_question": "SELECT",
                "TABLE alert_evaluation": "SELECT",
                "TABLE runbook_section": "SELECT",
            }
        ),
    ),
    # RFC-0002 Phase 4, ADR-0026: the investigator's own records (runs and tool calls). One role, which may only add
    # rows: it can't read them back, change them or delete them, so a record can't be edited after the fact by the
    # process that wrote it. No `*_investigator` role exists here: the investigator can't read its own records.
    "investigator": (
        RuntimeRole(
            RECORDER,
            "RECORDER_DB_PASSWORD",
            {
                "TABLE investigation_run": "INSERT",
                "TABLE tool_call": "INSERT",
                "SEQUENCE tool_call_id_seq": "USAGE",
            },
        ),
        # RFC-0002 Phase 5, ADR-0027: recovery records are append-only for every role. The desk writes proposals
        # and approvals and can't claim or record a replay. The replayer claims an approval and records outcomes
        # and can't write a proposal or an approval, so it can never approve its own work.
        _recovery(
            DESK,
            "investigator",
            {
                "TABLE investigation_run": "SELECT",
                "TABLE recovery_proposal": "SELECT, INSERT",
                "TABLE recovery_approval": "SELECT, INSERT",
                "TABLE replay_claim": "SELECT",
                "TABLE replay_outcome": "SELECT",
                "TABLE recovery_audit": "SELECT, INSERT",
                "SEQUENCE recovery_audit_id_seq": "USAGE",
            },
        ),
        _recovery(
            REPLAYER,
            "investigator",
            {
                "TABLE recovery_proposal": "SELECT",
                "TABLE recovery_approval": "SELECT",
                "TABLE replay_claim": "SELECT, INSERT",
                "TABLE replay_outcome": "SELECT, INSERT",
                "TABLE recovery_audit": "INSERT",
                "SEQUENCE recovery_audit_id_seq": "USAGE",
            },
        ),
    ),
}
EVIDENCE_DATABASES = ("ledger", "posting", "ops")  # where the read-only roles exist; `investigator` holds records

# In order, without repeats: the three read-only investigator roles share one variable; no other role shares.
PASSWORD_VARIABLES = tuple(dict.fromkeys(role.password_variable for roles in RUNTIME_ROLES.values() for role in roles))


@dataclass(frozen=True)
class Database:
    base: str  # ledger | posting | ops | investigator
    prefix: str = ""

    def __post_init__(self) -> None:
        if not _PREFIX.fullmatch(self.prefix):
            raise ValueError("prefix must be lowercase letters and underscores, at most 16")
        if self.base not in RUNTIME_ROLES:
            raise ValueError(f"unknown database {self.base!r}")

    @property
    def name(self) -> str:
        return f"{self.prefix}{self.base}"

    @property
    def owner(self) -> str:
        return f"{self.prefix}{self.base}_owner"

    @property
    def roles(self) -> tuple[RuntimeRole, ...]:
        return RUNTIME_ROLES[self.base]

    def role_name(self, suffix: str = "app") -> str:
        if suffix not in {role.suffix for role in self.roles}:
            raise ValueError(f"{self.base} has no {suffix!r} role")
        return f"{self.prefix}{self.base}_{suffix}"

    @property
    def runtime(self) -> str:
        """The main service's role (`<db>_app`)."""
        return self.role_name("app")

    @property
    def password_variable(self) -> str:
        return self.roles[0].password_variable


CONNECT_TIMEOUT_SECONDS = 10


def loopback(host: str | None) -> str:
    """`localhost` becomes 127.0.0.1. On Windows `localhost` resolves to ::1 first, and Docker Desktop accepts ::1
    and then never answers, so libpq waited forever (found in M2: the first integration run hung). The stack binds
    127.0.0.1 only, so the IPv4 address is the one that works."""
    return "127.0.0.1" if host in (None, "", "localhost") else host


def runtime_url(database: Database, password: str, host: str = "localhost", port: int = 5432, role: str = "app") -> URL:
    """A connection URL for a runtime role. A URL object, so the password never sits in a string we might log."""
    return URL.create(
        "postgresql+psycopg",
        username=database.role_name(role),
        password=password,
        host=loopback(host),
        port=port,
        database=database.name,
        query={"connect_timeout": str(CONNECT_TIMEOUT_SECONDS)},
    )
