"""An approved replay through the real pipeline: Kafka, Karapace, Postgres, the retry worker and the real ledger app.

The incident is S11's: a correction arrives before its original, is retried to the maximum and dead-lettered;
the original then posts. An approved replay must credit the correction's difference **exactly once**, whatever
happens to the replay: run twice, run by several replayers at once, crashed and resumed, or forced a second time
with every replay guard bypassed. Each test ends by reading the ledger's own table (tests/ledger_checks.py):
one credit per idempotency key, and the points the stay should have.
"""

from __future__ import annotations

import threading
import uuid

import pytest
from sqlalchemy import text

from app.pipeline.posting import Outcome
from app.pipeline.retry import RetryCrash
from app.recovery.policy import Refusal
from app.recovery.replayer import ReplayCrash
from tests.ledger_checks import credit_problems
from tests.pipeline_fixtures import stay
from tests.posting_helpers import (
    checkout_producer,
    counts,
    drain_parked,
    first_claim,
    make_loop,
    make_service,
    make_worker,
    read_raw,
    run_until,
)

pytestmark = [pytest.mark.postgres, pytest.mark.kafka]
MEMBER = "GR-00001"


def refused(code: str):
    return pytest.raises(Refusal, match=f"^{code}$")


EXPECTED = {"BR-0001:1": 4_000, "BR-0001:2": 600}  # the original, then the correction's difference


@pytest.fixture
def incident(db, ledger, kafka, registry, scratch, recovery):
    """S11 on the real stack. Returns the correction's event ID; it is dead and its original has posted."""
    original = stay(MEMBER, 1, room_rate_cents=40_000)  # 4,000 points
    correction = stay(MEMBER, 1, room_rate_cents=46_000, revision=2)  # 4,600: +600
    producer = checkout_producer(kafka, registry, scratch["input"])
    url, token = ledger
    service = make_service(db["posting"], url, token, kafka, registry, scratch["output"], scratch["dlq"])
    loop = make_loop(service, kafka, "g-" + uuid.uuid4().hex[:6], scratch["input"])
    producer.send(correction)
    assert run_until(loop, 1) == [Outcome.PARKED]
    drain_parked(make_worker(db, ledger, kafka, registry, scratch), db)
    producer.send(original)
    assert run_until(loop, 1) == [Outcome.POSTED]
    assert recovery.parked(correction["event_id"])[:2] == ("dead", 5)
    with db["ledger"].connect() as conn:
        assert credit_problems(conn, {"BR-0001:1": 4_000}) == [], "only the original is credited so far"
    recovery.store_run("run-s11", (correction["event_id"],))
    return correction["event_id"]


def approved(recovery, run_id: str = "run-s11"):
    proposal = recovery.desk.propose(run_id, "ana")
    return recovery.desk.approve(proposal.proposal_id, proposal.version, "ben")


def assert_posted_exactly_once(db, event_id: str) -> None:
    with db["ledger"].connect() as conn:
        assert credit_problems(conn, EXPECTED) == []
        assert conn.execute(text("SELECT count(*), sum(points) FROM credits")).one() == (2, 4_600)
    assert counts(db["posting"]) == (2, 2), "one posting and one outbox row per event"
    with db["posting"].connect() as conn:
        rows = conn.execute(text("SELECT event_id, revision, credited_points FROM posting ORDER BY revision")).all()
        status = conn.execute(
            text("SELECT status FROM parked_event WHERE event_id = :event"), {"event": event_id}
        ).scalar_one()
    assert [tuple(row)[1:] for row in rows] == [(1, 4_000), (2, 600)] and rows[1][0] == event_id
    assert status == "done"


def test_an_approved_replay_posts_the_dead_lettered_correction_exactly_once(
    incident, recovery, db, ledger, kafka, registry, scratch
):
    approval = approved(recovery)
    assert counts(db["posting"]) == (1, 1), "an approval posts nothing"
    assert recovery.replayer().execute(approval.approval_id).outcomes == {incident: "reopened"}
    drain_parked(make_worker(db, ledger, kafka, registry, scratch), db)
    assert_posted_exactly_once(db, incident)
    assert len(read_raw(kafka, scratch["dlq"], at_least=1)) == 1, "the replay sent nothing new to the DLQ"
    assert [row[0] for row in recovery.trail()] == [
        "proposed", "approved", "replay_started", "replay_event", "replay_finished",
    ]  # fmt: skip


def test_a_second_replay_of_the_same_event_posts_nothing_more(incident, recovery, db, ledger, kafka, registry, scratch):
    """Three more attempts after the first: the same approval again, a fresh proposal while the event is open,
    and a fresh proposal after it has posted."""
    approval = approved(recovery)
    recovery.replayer().execute(approval.approval_id)
    with refused("already_executed"):
        recovery.replayer("replayer-2").execute(approval.approval_id)
    with refused("not_dead"):
        recovery.desk.propose("run-s11", "ana")
    drain_parked(make_worker(db, ledger, kafka, registry, scratch), db)
    with refused("already_posted"):
        recovery.desk.propose("run-s11", "ana")
    drain_parked(make_worker(db, ledger, kafka, registry, scratch, worker_id="w2"), db)
    assert_posted_exactly_once(db, incident)


def test_two_approvals_for_one_event_replay_it_once(incident, recovery, db, ledger, kafka, registry, scratch):
    """Both proposals are written and approved while the event is dead; both approvals are then executed."""
    recovery.store_run("run-again", (incident,))
    first, second = approved(recovery), approved(recovery, "run-again")
    assert recovery.replayer().execute(first.approval_id).outcomes == {incident: "reopened"}
    assert recovery.replayer().execute(second.approval_id).outcomes == {incident: "not_dead"}
    drain_parked(make_worker(db, ledger, kafka, registry, scratch), db)
    recovery.store_run("run-late", (incident,))
    with refused("already_posted"):
        recovery.desk.propose("run-late", "ana")
    assert_posted_exactly_once(db, incident)


def test_concurrent_replayers_and_two_retry_workers_post_once(incident, recovery, db, ledger, kafka, registry, scratch):
    approval = approved(recovery)
    workers = [make_worker(db, ledger, kafka, registry, scratch, worker_id=f"w{n}") for n in (1, 2)]
    start, results, lock = threading.Barrier(6), [], threading.Lock()

    def replay(n: int) -> None:
        start.wait(timeout=30)
        try:
            outcome = str(recovery.replayer(f"replayer-{n}").execute(approval.approval_id).outcomes)
        except Refusal as refusal:
            outcome = refusal.code
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=replay, args=(n,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert sorted(results) == sorted(["already_executed"] * 5 + [str({incident: "reopened"})])
    drain_parked(workers, db)
    assert_posted_exactly_once(db, incident)


@pytest.mark.parametrize("point", ["after_claim", "after_reopen"])
def test_a_replay_that_crashes_and_is_resumed_posts_once(
    incident, recovery, db, ledger, kafka, registry, scratch, point
):
    approval = approved(recovery)

    def crash(at: str) -> None:
        if at == point:
            raise ReplayCrash(at)

    with pytest.raises(ReplayCrash):
        recovery.replayer(fault=crash).execute(approval.approval_id)
    worker = make_worker(db, ledger, kafka, registry, scratch)
    drain_parked(worker, db)  # the worker runs between the crash and the resume
    report = recovery.replayer("replayer-2").execute(approval.approval_id, resume=True)
    assert report.outcomes == {incident: "reopened" if point == "after_claim" else "already_posted"}
    drain_parked(worker, db)
    assert_posted_exactly_once(db, incident)
    assert recovery.records("SELECT count(*) FROM replay_claim") == [(1,)]


@pytest.mark.parametrize("point", ["after_ledger_credit", "mid_transaction"])
def test_a_retry_worker_that_crashes_while_posting_the_replayed_event_still_posts_it_once(
    incident, recovery, db, ledger, kafka, registry, scratch, point
):
    """The crash is in the pipeline this time: after the ledger took the credit, or inside the posting
    transaction. Another worker takes the event when the lease runs out; the ledger returns the same entry."""
    approval = approved(recovery)
    recovery.replayer().execute(approval.approval_id)

    def crash(at: str) -> None:
        if at == point:
            raise RetryCrash(at)

    with pytest.raises(RetryCrash):
        first_claim(make_worker(db, ledger, kafka, registry, scratch, worker_id="dies", fault=crash, lease_seconds=0.3))
    drain_parked(make_worker(db, ledger, kafka, registry, scratch, worker_id="w2"), db)
    assert_posted_exactly_once(db, incident)


def test_with_every_replay_guard_bypassed_a_forced_second_replay_still_posts_once(
    incident, recovery, db, ledger, kafka, registry, scratch
):
    """A planted double replay. After the correction has posted, the superuser marks it dead again and re-opens it
    by hand: no proposal, no approval, no claim, no digest. The pipeline's own rules are what is left: the event
    is seen as posted, and the ledger has one credit per key."""
    approval = approved(recovery)
    recovery.replayer().execute(approval.approval_id)
    worker = make_worker(db, ledger, kafka, registry, scratch)
    drain_parked(worker, db)
    assert_posted_exactly_once(db, incident)
    for _ in range(2):
        recovery.posting(
            "UPDATE parked_event SET status = 'pending', done_at = NULL, dead_at = NULL, attempts = 0,"
            " next_attempt_at = now() WHERE event_id = %s",
            incident,
        )
        drain_parked(worker, db)
        assert_posted_exactly_once(db, incident)
