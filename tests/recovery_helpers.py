"""The desk and the replayer on real Postgres, each as its own role (loaded by conftest.py).

`recovery` empties the recovery records, the posting tables and the ledger's credits of the `test_` databases,
then hands out a desk and replayers that log in as their six real roles: `test_investigator_desk`,
`test_posting_desk`, `test_ledger_desk`, `test_investigator_replayer`, `test_posting_replayer` and
`test_ledger_replayer`, each with its own password. Rows are planted and read back as the superuser.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL

from app.db.roles import DESK, RECORDER, REPLAYER, Database
from app.evidence import dev
from app.investigator import loop, provider
from app.investigator.schema import Hypothesis, Recovery
from app.records.store import RunRecorder
from app.recovery import store
from app.recovery.desk import Desk
from app.recovery.replayer import Replayer
from tests.infra import LEDGER, POSTING, PREFIX, admin_connect, role_url

RECORDS = Database("investigator", PREFIX)
ASK = loop.Question("Why didn't these points post?")
RECOVERY_TABLES = "recovery_audit, replay_outcome, replay_claim, recovery_approval, recovery_proposal"
SUPPORTED = ("correction_before_original",)


@dataclasses.dataclass
class Recovery_:
    admin: URL
    engines: dict[str, Engine]
    desk: Desk
    desk_records: store.DeskRecords
    replay_records: store.ReplayRecords
    replay_pipeline: store.ReplayPipeline
    replay_ledger: store.LedgerReader

    def replayer(
        self, executor: str = "replayer-1", fault: Callable[[str], None] | None = None, **kwargs: Any
    ) -> Replayer:
        return Replayer(self.replay_records, self.replay_pipeline, self.replay_ledger, executor, fault=fault, **kwargs)

    def records(self, query: str, *params: Any) -> list[tuple]:
        with admin_connect(self.admin, RECORDS) as conn:
            return conn.execute(query, params).fetchall()

    def posting(self, query: str, *params: Any) -> list[tuple]:
        with admin_connect(self.admin, POSTING) as conn:
            cursor = conn.execute(query, params)
            return cursor.fetchall() if cursor.description else []

    def credit(self, stay: str = "BR-0700", revision: int = 1, points: int = 4000, member: str = "GR-30201") -> None:
        """A credit in the ledger's own table, written as the superuser: what the ledger app would have stored."""
        with admin_connect(self.admin, LEDGER) as conn:
            conn.execute(
                "INSERT INTO credits (idempotency_key, request_hash, member_number, stay_id, points, correlation_id)"
                " VALUES (%s, %s, %s, %s, %s, 'corr-test')",
                (f"{stay}:{revision}", "0" * 64, member, stay, points),
            )

    def store_run(self, run_id: str, event_ids: tuple[str, ...], causes: tuple[str, ...] = SUPPORTED) -> None:
        """A stored run that proposes replaying `event_ids`: the mock's S11 answer with this test's event IDs."""
        snapshot = dev.load("S11")
        run = loop.investigate(snapshot, ASK, provider.MockProvider(), run_id=run_id)
        assert run.answer is not None
        answer = run.answer.model_copy(
            update={
                "recovery": Recovery(code="dlq_replay", replay_event_ids=event_ids),
                "hypotheses": tuple(Hypothesis(code=cause, because="set by the test") for cause in causes),
            }
        )
        RunRecorder(self.engines["recorder"]).save(dataclasses.replace(run, answer=answer), ASK, snapshot)

    def dead_event(
        self,
        event_id: str,
        stay: str = "BR-0700",
        member: str = "GR-30201",
        revision: int = 2,
        error_class: str = "original_missing",
        raw: bytes = b"\x00original-bytes",
    ) -> None:
        self.posting(
            "INSERT INTO parked_event (event_id, member_number, stay_id, revision, raw_key, raw_value, raw_headers,"
            " source_topic, source_partition, source_offset, status, attempts, error_class, last_error,"
            " first_failed_at, last_failed_at, claimed_by, dead_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, 'stay.checked_out', 0, 15, 'dead', 5, %s,"
            " 'no posting yet', now(), now(), 'w1', now())",
            event_id,
            member,
            stay,
            revision,
            member.encode(),
            raw,
            '{"event_id": "' + event_id + '", "schema_version": "1"}',
            error_class,
        )

    def posted(self, event_id: str, stay: str = "BR-0700", member: str = "GR-30201", revision: int = 1) -> None:
        self.posting(
            "INSERT INTO posting (event_id, stay_id, revision, member_number, stay_points, credited_points,"
            " ledger_entry_id, correlation_id) VALUES (%s, %s, %s, %s, 4000, 4000, %s, 'corr-test')",
            event_id,
            stay,
            revision,
            member,
            f"entry-{event_id}",
        )

    def parked(self, event_id: str) -> tuple:
        (row,) = self.posting(
            "SELECT status, attempts, dead_at IS NULL, claimed_by, raw_value FROM parked_event WHERE event_id = %s",
            event_id,
        )
        return (row[0], row[1], row[2], row[3], bytes(row[4]))

    def trail(self) -> list[tuple]:
        return self.records("SELECT kind, run_id, actor, detail ->> 'reason' FROM recovery_audit ORDER BY id")


@pytest.fixture
def recovery(admin, passwords, host) -> Iterator[Recovery_]:
    with admin_connect(admin, RECORDS) as conn:
        conn.execute(f"TRUNCATE {RECOVERY_TABLES}, tool_call, investigation_run RESTART IDENTITY")
    with admin_connect(admin, POSTING) as conn:
        conn.execute("TRUNCATE posting, outbox, parked_event, skipped_event RESTART IDENTITY")
    with admin_connect(admin, LEDGER) as conn:
        conn.execute("TRUNCATE credits")
    engines = {
        "desk_records": create_engine(role_url(RECORDS, passwords, host, DESK)),
        "desk_posting": create_engine(role_url(POSTING, passwords, host, DESK)),
        "replay_records": create_engine(role_url(RECORDS, passwords, host, REPLAYER), pool_size=10),
        "replay_posting": create_engine(role_url(POSTING, passwords, host, REPLAYER), pool_size=10),
        "desk_ledger": create_engine(role_url(LEDGER, passwords, host, DESK)),
        "replay_ledger": create_engine(role_url(LEDGER, passwords, host, REPLAYER), pool_size=10),
        "recorder": create_engine(role_url(RECORDS, passwords, host, RECORDER)),
    }
    desk_records = store.DeskRecords(engines["desk_records"])
    yield Recovery_(
        admin,
        engines,
        Desk(desk_records, store.DeskPipeline(engines["desk_posting"]), store.LedgerReader(engines["desk_ledger"])),
        desk_records,
        store.ReplayRecords(engines["replay_records"]),
        store.ReplayPipeline(engines["replay_posting"]),
        store.LedgerReader(engines["replay_ledger"]),
    )
    for engine in engines.values():
        engine.dispose()
