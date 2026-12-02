"""Amendment 10, part 2 (2026-12-01, before M9): a call that got no reply is retried. Offline: scripted client, $0.

The errors here are the SDK's own classes, so the provider's default `transient` check is what decides. Waiting is
recorded, not done.
"""

from __future__ import annotations

from pathlib import Path

import anthropic
import httpx2
import pytest
import yaml

from app.evaluation import live_provider as live
from app.evaluation import spend
from app.evidence import dev
from app.investigator import loop
from tests.test_live_provider import MODEL, QUESTION, READ_DLQ, Scripted, ledger_at, poison_answer, reply, use

ROOT = Path(__file__).resolve().parents[1]
REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def connection() -> anthropic.APIConnectionError:
    return anthropic.APIConnectionError(request=REQUEST)


def timeout() -> anthropic.APITimeoutError:
    return anthropic.APITimeoutError(request=REQUEST)


def run(client: Scripted, ledger: spend.Ledger) -> tuple[loop.Investigation, live.LiveProvider, list[float], list[str]]:
    waited: list[float] = []
    said: list[str] = []
    talking = live.LiveProvider(client, MODEL, ledger, run_id="test-S05", sleep=waited.append, say=said.append)
    investigation = loop.investigate(dev.load("S05"), QUESTION, talking, run_id="test-S05")
    return investigation, talking, waited, said


def answer() -> object:
    return reply(use("a1", live.ANSWER_TOOL, poison_answer(dev.load("S05"))))


def test_connection_errors_are_retried_with_backoff_and_the_run_goes_on(tmp_path):
    client = Scripted(connection(), timeout(), reply(READ_DLQ), answer())
    ledger = ledger_at(tmp_path)
    investigation, talking, waited, said = run(client, ledger)
    assert investigation.stop_reason == "diagnosis"
    assert investigation.steps == 2, "retries happen inside one turn and use up none of the investigator's turns"
    assert waited == [2.0, 4.0]
    assert [r["error"] for r in talking.retries] == ["APIConnectionError", "APITimeoutError"]
    assert [r["attempt"] for r in talking.retries] == [1, 2]
    assert len(said) == 2 and "retry 1 of 3" in said[0] and "retry 2 of 3" in said[1]
    assert client.seen[0]["messages"] == client.seen[1]["messages"] == client.seen[2]["messages"]
    assert ledger.summary()["calls_failed_counted_at_their_reserve"] == 2, "every attempt is reserved and counted"


def test_after_three_retries_a_connection_error_ends_the_run_with_no_answer_as_before(tmp_path):
    client = Scripted(connection(), connection(), connection(), connection())
    investigation, talking, waited, _ = run(client, ledger_at(tmp_path))
    assert investigation.stop_reason == "provider_unavailable" and investigation.answer is None
    assert waited == [2.0, 4.0, 8.0] and len(client.seen) == 1 + live.TRANSIENT_RETRIES
    assert [call["attempt"] for call in talking.calls] == [1, 2, 3, 4]


def test_after_three_retries_a_timeout_is_a_failed_turn_as_before(tmp_path):
    client = Scripted(timeout(), timeout(), timeout(), timeout(), reply(READ_DLQ), answer())
    investigation, talking, waited, _ = run(client, ledger_at(tmp_path))
    assert waited == [2.0, 4.0, 8.0] and len(talking.retries) == 3
    assert investigation.stop_reason == "diagnosis" and investigation.steps == 3


@pytest.mark.parametrize(
    "error",
    [
        anthropic.RateLimitError("slow down", response=httpx2.Response(429, request=REQUEST), body=None),
        anthropic.InternalServerError("oops", response=httpx2.Response(500, request=REQUEST), body=None),
        RuntimeError("anything else"),
    ],
)
def test_nothing_else_is_retried(tmp_path, error):
    client = Scripted(error, reply(READ_DLQ), answer())
    _, talking, waited, _ = run(client, ledger_at(tmp_path))
    assert waited == [] and talking.retries == []


def test_a_reply_that_came_back_is_never_sent_again_even_a_bad_one(tmp_path):
    """An invalid answer is a reply: the model is told, on the next turn, and nothing is retried."""
    bad = {"summary": "x" * 700, "hypotheses": [{"code": "poison_event", "because": "y"}]}
    client = Scripted(reply(use("a0", live.ANSWER_TOOL, bad)), answer())
    _, talking, waited, _ = run(client, ledger_at(tmp_path))
    assert waited == [] and talking.retries == []
    assert len(client.seen[1]["messages"]) == len(client.seen[0]["messages"]) + 2


class FlakyDryRun:
    """The dry run's scripted client, with the first call failing on the connection."""

    def __init__(self) -> None:
        from app.evaluation import live_dev

        self.messages = self
        self.inner = live_dev.DryRunClient()
        self.failed = False

    def create(self, **arguments: object) -> object:
        if not self.failed:
            self.failed = True
            raise connection()
        return self.inner.create(**arguments)


def test_the_runner_stores_every_retry_prints_it_and_counts_it_in_the_result(tmp_path):
    from app.evaluation import live_dev, redact

    said: list[str] = []
    waited: list[float] = []
    planned = live_dev.plan(1, ("S05",))
    ledger = spend.Ledger(tmp_path / "call-ledger.jsonl", 1.0, spend.DRY_RUN)
    live_dev.execute(
        planned,
        client=FlakyDryRun(),
        model=MODEL,
        ledger=ledger,
        folder=tmp_path,
        label=spend.DRY_RUN,
        per_run=0.05,
        redactor=redact.Redactor(),
        say=said.append,
        sleep=waited.append,
    )
    stored = live_dev.run_path(tmp_path, planned[0].run_id(spend.DRY_RUN)).read_text(encoding="utf-8")
    assert '"retries": [' in stored and '"error": "APIConnectionError"' in stored
    assert waited == [2.0] and any("retry 1 of 3" in line for line in said) and "1 retry(ies)" in said[-1]
    result = live_dev.build(tmp_path, spend.DRY_RUN, MODEL, ledger, planned, amended=True)
    assert result["summary"]["transient_retries_amendment_10"] == "1 in 1 run(s), of 1 run(s) that record retries"


def test_the_retry_policy_is_registered_and_the_sdk_still_never_retries_by_itself():
    settings = yaml.safe_load((ROOT / "benchmarks" / "live-run-settings.yaml").read_text(encoding="utf-8"))
    assert settings["transient_retries"] == live.TRANSIENT_RETRIES == 3
    assert settings["retry_wait_seconds"] == list(live.RETRY_WAIT_SECONDS) == [2.0, 4.0, 8.0]
    assert settings["retry_on"] == ["APIConnectionError", "APITimeoutError"]
    assert settings["sdk_retries"] == 0
