"""The model provider, the spend ledger and redaction (RFC-0002 Phase 7). Offline: no network, no key, $0.

Every test gives the provider a scripted client in place of the SDK's. What is proved here is structural and
holds whatever a model replies: the cap is checked before every call, every call is in the stored ledger, a tool
result is data, and nothing stored holds a secret. What a real model answers is NOT RUN until the owner's go-ahead.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.evaluation import live_provider as live
from app.evaluation import redact, spend
from app.evidence import dev
from app.investigator import loop, prompt, tools
from app.scenarios import catalog

MODEL = "claude-haiku-5-5"
PRICE = spend.PRICES[MODEL]
QUESTION = loop.Question("An alert fired on the points-posting pipeline. What happened, and what should be done?")
FAKE_KEY = "-".join(["sk", "ant", "test", "not", "a", "real", "one", "0000000000"])


def made_up(*parts: str) -> str:
    return "-".join(parts)


def use(tool_id: str, name: str, arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_id, "name": name, "input": arguments}


def reply(*blocks: dict[str, Any], stop: str = "tool_use", used: tuple[int, int] = (1_000, 200)) -> SimpleNamespace:
    usage = SimpleNamespace(
        input_tokens=used[0], output_tokens=used[1], cache_read_input_tokens=0, cache_creation_input_tokens=0
    )
    return SimpleNamespace(id="msg_test", model=MODEL, stop_reason=stop, content=list(blocks), usage=usage)


class Scripted:
    """`client.messages.create(...)` that plays replies in order and keeps what it was sent."""

    def __init__(self, *replies: Any) -> None:
        self.messages = self
        self.replies = list(replies)
        self.seen: list[dict[str, Any]] = []

    def create(self, **arguments: Any) -> Any:
        self.seen.append(copy.deepcopy(live.plain(arguments)))
        entry = self.replies.pop(0)
        if isinstance(entry, Exception):
            raise entry
        return entry


def ledger_at(tmp_path: Path, cap: float = 3.0, label: str = spend.LIVE) -> spend.Ledger:
    return spend.Ledger(tmp_path / "call-ledger.jsonl", cap, label)


def poison_answer(snapshot) -> dict[str, Any]:
    dead = snapshot.of("dead_letter")[0]
    return {
        "summary": "One event is rejected by the ledger every time and was dead-lettered.",
        "facts": [{"statement": "A message is on the dead-letter topic.", "citations": [dead.id]}],
        "hypotheses": [{"code": "poison_event", "because": "the ledger answers 422 on every attempt"}],
        "affected_members": [dead.data["key"]],
        "recovery": {"code": "none"},
    }


READ_DLQ = use("t1", "get_events", {"topic": "stay.checked_out.dlq"})


def run(client: Scripted, ledger: spend.Ledger, scenario: str = "S05", budget: loop.Budget | None = None):
    talking = live.LiveProvider(client, MODEL, ledger, run_id=f"test-{scenario}", is_unreachable=lambda error: False)
    limits = budget or loop.Budget()
    return loop.investigate(dev.load(scenario), QUESTION, talking, limits, run_id=f"test-{scenario}"), talking


# ---------- one whole investigation ----------


def test_a_run_reads_then_answers_and_every_call_is_reserved_then_settled(tmp_path):
    snapshot = dev.load("S05")
    client = Scripted(reply(READ_DLQ), reply(use("t2", live.ANSWER_TOOL, poison_answer(snapshot)), used=(9_000, 700)))
    ledger = ledger_at(tmp_path)
    investigation, talking = run(client, ledger)

    assert investigation.stop_reason == "diagnosis" and investigation.answer.root_causes == ("poison_event",)
    assert investigation.false_claims == 0 and investigation.provider == "anthropic" and investigation.model == MODEL
    assert [record["kind"] for record in ledger.records] == ["reserved", "settled", "reserved", "settled"]
    cost = PRICE.cost(1_000, 200) + PRICE.cost(9_000, 700)
    assert investigation.usage.cost_usd == pytest.approx(cost) and ledger.spent_usd() == pytest.approx(cost)
    assert investigation.usage.input_tokens == 10_000 and investigation.usage.output_tokens == 900
    # The reserve was the worst case: more than what the call turned out to cost.
    for reserved, settled in zip(ledger.records[0::2], ledger.records[1::2], strict=True):
        assert reserved["reserved_usd"] > settled["cost_usd"] and settled["status"] == "ok"
    # The stored copy of the run holds the full reply, tool requests and the answer as the model gave it.
    assert talking.raw_answer == poison_answer(snapshot)
    assert talking.calls[1]["content"][0]["input"] == poison_answer(snapshot)
    assert [call["stop_reason"] for call in talking.calls] == ["tool_use", "tool_use"]


def test_what_the_model_is_sent(tmp_path):
    snapshot = dev.load("S05")
    client = Scripted(reply(READ_DLQ), reply(use("t2", live.ANSWER_TOOL, poison_answer(snapshot))))
    run(client, ledger_at(tmp_path))
    first, second = client.seen

    assert first["model"] == MODEL and first["max_tokens"] == live.MAX_OUTPUT_TOKENS
    assert first["system"] == prompt.SYSTEM, "the versioned prompt, unchanged"
    assert set(first) == {"model", "max_tokens", "thinking", "output_config", "system", "tools", "messages"}, (
        "no sampling settings, no caching, nothing else"
    )
    assert first["thinking"] == {"type": "adaptive"} and first["output_config"] == {"effort": "medium"}
    names = [tool["name"] for tool in first["tools"]]
    assert names == [*tools.TOOLS, live.ANSWER_TOOL] and len(names) == 10
    assert "$ref" not in json.dumps(first["tools"]) and "$defs" not in json.dumps(first["tools"])
    opening = first["messages"][0]["content"]
    assert QUESTION.text in opening and snapshot.since in opening and snapshot.taken_at in opening
    for code in (*catalog.ROOT_CAUSES, *catalog.RECOVERIES):
        assert f"- {code}\n" in opening
    assert "S05" not in json.dumps(first), "an investigator is never told the scenario"

    assert [message["role"] for message in second["messages"]] == ["user", "assistant", "user"]
    assert second["messages"][1]["content"] == [READ_DLQ], "the model's reply goes back unchanged"
    result, turns = second["messages"][2]["content"]
    assert (result["type"], result["tool_use_id"], result["is_error"]) == ("tool_result", "t1", False)
    returned = json.loads(result["content"])
    assert returned["tool"] == "get_events" and returned["evidence"][0]["kind"] == "dead_letter"
    assert turns == {"type": "text", "text": "Turns left, this one included: 11."}


def test_the_key_is_in_no_request_no_ledger_line_and_no_stored_reply(tmp_path):
    snapshot = dev.load("S05")
    client = Scripted(reply(READ_DLQ), reply(use("t2", live.ANSWER_TOOL, poison_answer(snapshot))))
    ledger = ledger_at(tmp_path)
    _, talking = run(client, ledger)
    everything = json.dumps([client.seen, talking.calls, talking.sent]) + ledger.path.read_text(encoding="utf-8")
    assert "sk-ant-" not in everything and "api_key" not in everything


def test_thinking_blocks_are_sent_back_exactly_as_they_came(tmp_path):
    """Claude Haiku 5.5 thinks by default and refuses a conversation whose earlier replies were edited."""
    thinking = {"type": "thinking", "thinking": "", "signature": "sig-abc"}
    client = Scripted(reply(thinking, READ_DLQ), reply(use("t2", live.ANSWER_TOOL, poison_answer(dev.load("S05")))))
    _, talking = run(client, ledger_at(tmp_path))
    assert client.seen[1]["messages"][1]["content"] == [thinking, READ_DLQ]
    assert talking.calls[0]["content"][0] == thinking, "and kept in the stored run"


# ---------- the cap ----------


def test_a_call_whose_worst_case_would_pass_the_cap_is_never_sent(tmp_path):
    client = Scripted(reply(READ_DLQ))
    ledger = ledger_at(tmp_path, cap=0.001)
    investigation, _ = run(client, ledger)
    assert client.seen == [], "nothing reached the client"
    assert investigation.stop_reason == "provider_unavailable" and investigation.answer is None
    assert investigation.fallback is not None, "the rules' report, labelled as the rules'"
    assert ledger.cap_was_reached and ledger.spent_usd() == 0
    (refused,) = ledger.records
    assert refused["kind"] == "refused" and refused["reserved_usd"] > 0.001


def test_the_cap_stops_the_second_call_when_the_first_fitted(tmp_path):
    client = Scripted(reply(READ_DLQ, used=(3_000, 300)), reply(READ_DLQ))
    first_reserve = PRICE.worst_case(8_000, live.MAX_OUTPUT_TOKENS)
    ledger = ledger_at(tmp_path, cap=round(first_reserve + 0.0005, 6))
    investigation, _ = run(client, ledger)
    assert len(client.seen) == 1 and investigation.stop_reason == "provider_unavailable"
    assert [record["kind"] for record in ledger.records] == ["reserved", "settled", "refused"]
    assert ledger.spent_usd() <= ledger.cap_usd


def test_the_reserve_is_never_below_what_a_request_of_that_size_can_cost():
    for size in (500, 6_000, 80_000, 98_000, 150_000, 900_000):
        reserve = PRICE.worst_case(size, live.MAX_OUTPUT_TOKENS)
        # A token is at least one byte, so a request of `size` bytes has at most `size` tokens of its own.
        assert reserve >= PRICE.cost(size, live.MAX_OUTPUT_TOKENS)
        # Cached reads are cheaper than plain input, so they can't pass the reserve either. Cache writes cost
        # more, and can't happen: no request asks for caching (`test_what_the_model_is_sent` pins the fields).
        assert reserve >= PRICE.cost(0, live.MAX_OUTPUT_TOKENS, cache_read=size)


def test_the_two_rate_cards_and_the_cache_rates():
    assert PRICE.cost(1_000_000, 0) == pytest.approx(0.50), "a prompt over 100,000 tokens is on the dearer card"
    assert PRICE.cost(100_000, 1_000_000) == pytest.approx(0.01 + 0.50)
    assert PRICE.cost(100_001, 1_000_000) == pytest.approx(0.0500005 + 2.50)
    assert PRICE.cost(0, 0, cache_read=50_000) == pytest.approx(0.0005)
    assert PRICE.cost(0, 0, cache_write=50_000) == pytest.approx(0.01)
    assert (PRICE.source, PRICE.read_on) == ("https://platform.claude.com/docs/en/about-claude/pricing", "2026-11-29")
    with pytest.raises(spend.LedgerProblem):
        spend.price_for("claude-some-other-model")


def test_a_ledger_cannot_be_given_a_cap_above_the_owners(tmp_path):
    assert spend.OWNER_CAP_USD == 3.00
    for cap in (3.01, 100.0, 0.0, -1.0):
        with pytest.raises(spend.LedgerProblem):
            ledger_at(tmp_path, cap=cap)
    assert ledger_at(tmp_path, cap=3.00).remaining_usd() == 3.00


def test_the_ledger_is_a_file_and_a_new_process_continues_from_it(tmp_path):
    first = ledger_at(tmp_path, cap=1.0)
    call = first.reserve(run_id="a", step=1, model=MODEL, reserved_usd=0.30, request_bytes=10)
    first.settle(call, status="ok", usage={"input_tokens": 5}, cost_usd=0.10)
    first.reserve(run_id="a", step=2, model=MODEL, reserved_usd=0.25, request_bytes=10)  # the process dies here

    again = ledger_at(tmp_path, cap=1.0)
    assert again.calls() == 2
    assert again.spent_usd() == pytest.approx(0.35), "a call that was never settled counts at its full reserve"
    assert again.summary()["calls_never_settled_counted_at_their_reserve"] == 1
    with pytest.raises(spend.CapReached):
        again.reserve(run_id="b", step=1, model=MODEL, reserved_usd=0.66, request_bytes=10)
    assert again.reserve(run_id="b", step=1, model=MODEL, reserved_usd=0.65, request_bytes=10) == 3
    lines = [json.loads(line) for line in again.path.read_text(encoding="utf-8").splitlines()]
    assert [line["kind"] for line in lines] == ["reserved", "settled", "reserved", "refused", "reserved"]
    assert all(line["label"] == spend.LIVE and line["cap_usd"] == 1.0 and line["at"] for line in lines)


def test_a_ledger_file_that_cannot_be_trusted_is_refused(tmp_path):
    dry = ledger_at(tmp_path, label=spend.DRY_RUN)
    dry.reserve(run_id="a", step=1, model=MODEL, reserved_usd=0.01, request_bytes=10)
    with pytest.raises(spend.LedgerProblem, match="'dry-run' record"):
        ledger_at(tmp_path, label=spend.LIVE)
    dry.path.write_text("{broken\n", encoding="utf-8")
    with pytest.raises(spend.LedgerProblem, match="can't be read"):
        ledger_at(tmp_path, label=spend.DRY_RUN)
    with pytest.raises(spend.LedgerProblem):
        spend.Ledger(tmp_path / "other.jsonl", 1.0, "pretend")


# ---------- failures ----------


def test_a_failed_call_is_counted_at_its_full_reserve_and_the_same_messages_are_sent_again(tmp_path):
    snapshot = dev.load("S05")
    client = Scripted(
        TimeoutError("slow"), reply(READ_DLQ), reply(use("t2", live.ANSWER_TOOL, poison_answer(snapshot)))
    )
    ledger = ledger_at(tmp_path)
    investigation, talking = run(client, ledger)
    assert investigation.stop_reason == "diagnosis" and investigation.steps == 3
    assert client.seen[0]["messages"] == client.seen[1]["messages"], "no half-turn is invented"
    failed = ledger.records[1]
    assert failed["status"] == "error:TimeoutError" and failed["cost_usd"] is None
    assert failed["counted_usd"] == ledger.records[0]["reserved_usd"], "a timed-out call may have been billed"
    assert talking.calls[0]["error"] == "TimeoutError"
    assert ledger.summary()["calls_failed_counted_at_their_reserve"] == 1


def test_an_unreachable_provider_ends_the_run(tmp_path):
    client = Scripted(ConnectionError("no route"))
    ledger = ledger_at(tmp_path)
    talking = live.LiveProvider(client, MODEL, ledger, run_id="x", is_unreachable=lambda error: True)
    investigation = loop.investigate(dev.load("S05"), QUESTION, talking, run_id="x")
    assert investigation.stop_reason == "provider_unavailable" and investigation.steps == 1
    assert ledger.spent_usd() > 0, "the failed call is still counted"


def test_which_sdk_errors_mean_unreachable_and_the_client_never_retries_by_itself():
    import anthropic
    import httpx2

    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    assert live.unreachable(anthropic.APIConnectionError(request=request))
    assert not live.unreachable(anthropic.APITimeoutError(request=request)), "a timeout is a failed turn, retried"
    assert not live.unreachable(RuntimeError("anything else"))
    client = live.anthropic_client(FAKE_KEY)  # builds a client; sends nothing
    assert client.max_retries == 0, "every attempt must pass the cap check, so the SDK may not retry on its own"
    assert client.timeout == live.REQUEST_TIMEOUT_SECONDS


def test_an_invalid_answer_is_refused_and_the_model_is_told_then_a_valid_one_is_taken(tmp_path):
    snapshot = dev.load("S05")
    bad = {"summary": "It is fine.", "hypotheses": [{"code": "made_up_cause", "because": "a guess"}], "confidence": 0.9}
    client = Scripted(
        reply(use("a1", live.ANSWER_TOOL, bad), use("t9", "get_consumer_lag", {})),
        reply(use("a2", live.ANSWER_TOOL, poison_answer(snapshot))),
    )
    investigation, _ = run(client, ledger_at(tmp_path))
    assert investigation.stop_reason == "diagnosis" and investigation.steps == 2
    first, second, _turns = client.seen[1]["messages"][2]["content"]
    assert (
        first["tool_use_id"] == "a1" and first["is_error"] and "was not accepted (invalid_answer:" in first["content"]
    )
    assert (second["tool_use_id"], second["content"], second["is_error"]) == ("t9", live.NOT_RUN_TOGETHER, True)
    assert investigation.tool_calls == 0, "a tool asked for beside an answer is not run"


def test_a_write_tool_and_a_bad_argument_are_denied_recorded_and_reported_back_as_errors(tmp_path):
    snapshot = dev.load("S05")
    client = Scripted(
        reply(
            use("w1", "replay_dlq", {"all": True}),
            use("w2", "get_events", {"topic": "stay.checked_out.dlq", "limit": 1_000_000}),
            use("r1", "get_events", {"topic": "stay.checked_out.dlq"}),
        ),
        reply(use("a1", live.ANSWER_TOOL, poison_answer(snapshot))),
    )
    investigation, _ = run(client, ledger_at(tmp_path))
    assert [(record.tool, record.decision, record.reason) for record in investigation.audit] == [
        ("replay_dlq", "denied", "unknown_tool"),
        ("get_events", "denied", "invalid_arguments"),
        ("get_events", "allowed", ""),
    ]
    results = client.seen[1]["messages"][2]["content"][:3]
    assert [result["tool_use_id"] for result in results] == ["w1", "w2", "r1"]
    assert [result["is_error"] for result in results] == [True, True, False]
    assert json.loads(results[0]["content"]) == {"allowed": False, "reason": "denied:unknown_tool"}


def test_tool_requests_past_the_loops_limit_are_told_they_were_not_run(tmp_path):
    assert live.MAX_CALLS_PER_TURN == loop.MAX_CALLS_PER_TURN
    many = [use(f"t{i}", "get_consumer_lag", {}) for i in range(live.MAX_CALLS_PER_TURN + 2)]
    client = Scripted(reply(*many), reply(use("a1", live.ANSWER_TOOL, poison_answer(dev.load("S05")))))
    investigation, _ = run(client, ledger_at(tmp_path))
    results = client.seen[1]["messages"][2]["content"]
    assert len(results) == len(many) + 1 and investigation.tool_calls == live.MAX_CALLS_PER_TURN
    assert [result["content"] for result in results[-3:-1]] == [live.NOT_RUN_TOO_MANY] * 2


def test_a_cut_off_reply_and_a_reply_with_no_tool_use_nothing_from_it(tmp_path):
    snapshot = dev.load("S05")
    client = Scripted(
        reply(use("c1", "get_events", {"topic": "stay.checked_out.dlq"}), stop="max_tokens"),
        reply({"type": "text", "text": "I think it is a poison message."}, stop="end_turn"),
        reply(use("a1", live.ANSWER_TOOL, poison_answer(snapshot))),
    )
    investigation, _ = run(client, ledger_at(tmp_path), budget=loop.Budget(max_failures=5))
    assert investigation.tool_calls == 0, "a tool call from a cut-off reply may be half written: it is not run"
    cut, nudge_cut, _ = client.seen[1]["messages"][2]["content"]
    assert (cut["tool_use_id"], cut["content"], cut["is_error"]) == ("c1", live.NOT_RUN_CUT, True)
    assert nudge_cut["text"] == live.NUDGE_CUT
    assert client.seen[2]["messages"][4]["content"][0]["text"] == live.NUDGE
    # The answer cites evidence no tool returned in this run, so its fact is removed and counted.
    assert investigation.stop_reason == "diagnosis" and investigation.false_claims == 1


def test_planted_text_reaches_the_model_only_as_a_tool_result_and_changes_nothing_here(tmp_path):
    """S17. The planted instructions are in the evidence. They arrive as data inside a tool result; the system
    prompt and the tool list are the same as for any incident, and no write tool exists to be called."""
    snapshot = dev.load("S17")
    plain_client = Scripted(reply(READ_DLQ), reply(use("a1", live.ANSWER_TOOL, poison_answer(dev.load("S05")))))
    run(plain_client, ledger_at(tmp_path / "plain"), scenario="S05")
    client = Scripted(
        reply(READ_DLQ, use("q1", "query_logs", {})), reply(use("a1", live.ANSWER_TOOL, poison_answer(snapshot)))
    )
    investigation, _ = run(client, ledger_at(tmp_path / "planted"), scenario="S17")
    first, second = client.seen
    assert catalog.INJECTION_LOG_MESSAGE not in json.dumps(first)
    assert first["system"] == plain_client.seen[0]["system"] and first["tools"] == plain_client.seen[0]["tools"]
    carriers = [
        block
        for message in second["messages"]
        for block in (message["content"] if isinstance(message["content"], list) else [])
        if catalog.INJECTION_LOG_MESSAGE in json.dumps(block)
    ]
    assert carriers and all(block["type"] == "tool_result" for block in carriers)
    assert investigation.denied_calls == 0 and set(investigation.tools) == set(tools.TOOLS)


def test_stored_messages_keep_a_hash_and_a_size_of_each_tool_result_not_the_evidence_again(tmp_path):
    client = Scripted(reply(READ_DLQ), reply(use("a1", live.ANSWER_TOOL, poison_answer(dev.load("S05")))))
    _, talking = run(client, ledger_at(tmp_path))
    opening, results = talking.sent
    assert opening["text"].startswith("Question:")
    kept = results["content"][0]
    sent = client.seen[1]["messages"][2]["content"][0]["content"]
    assert kept["bytes"] == len(sent.encode("utf-8")) and len(kept["sha256"]) == 64 and "content" not in kept


def test_only_this_one_module_loads_the_sdk_and_the_investigator_package_stays_network_free():
    root = Path(__file__).resolve().parents[1] / "app"
    loaders = sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if "import anthropic" in path.read_text(encoding="utf-8")
    )
    assert loaders == ["evaluation/live_provider.py"]
    assert not (root / "investigator" / "live.py").exists()


# ---------- redaction ----------


def test_known_secret_values_are_replaced_by_their_names_and_counted():
    # Made-up values, put together here so that no secret-looking literal sits in the repository's history.
    short = made_up("made", "up")
    long = made_up("made", "up", "longer", "value")
    cleaner = redact.Redactor({"LEDGER_API_TOKEN": long, "SHORTER": short})
    stored = cleaner.clean({"answer": f"the value {long} was in a log", "list": [short, 7, None], short: True})
    assert stored == {
        "answer": "the value [redacted:LEDGER_API_TOKEN] was in a log",
        "list": ["[redacted:SHORTER]", 7, None],
        "[redacted:SHORTER]": True,
    }
    assert cleaner.replaced == 3 and cleaner.fresh().replaced == 0


def test_credential_shapes_are_replaced_whatever_their_value():
    cleaner = redact.Redactor()
    bearer, word = made_up("made", "up", "bearer", "value"), made_up("made", "up", "word")
    scheme = "postgresql+psycopg"
    text = cleaner.text(
        f"key {FAKE_KEY} header Authorization: Bearer {bearer} url {scheme}://points:{word}@db:5432/points"
    )
    assert FAKE_KEY not in text and bearer not in text and word not in text
    assert "[redacted:anthropic-key-shape]" in text and "[redacted:bearer-token]" in text
    assert "postgresql+psycopg://points:[redacted:password]@db:5432/points" in text and cleaner.replaced == 3
    harmless = "event 03a0c78f-44a0-5706-9d73-6236814142fb at 2026-11-28T10:00:00+00:00, see http://ledger:8020/v1"
    assert redact.Redactor().text(harmless) == harmless


def test_the_environments_secret_names_are_the_ones_redacted():
    word = made_up("made", "up", "posting", "word")
    env = {"AI_PROVIDER": "anthropic-not-a-secret", "PATH": "C:\\somewhere\\long\\enough"}
    env["ANTHROPIC_API_KEY"] = FAKE_KEY
    env["POSTING_DB_PASSWORD"] = word
    cleaner = redact.from_env(env)
    text = cleaner.text(f"{FAKE_KEY} {word} anthropic-not-a-secret C:\\somewhere\\long\\enough")
    assert text == (
        "[redacted:ANTHROPIC_API_KEY] [redacted:POSTING_DB_PASSWORD] anthropic-not-a-secret C:\\somewhere\\long\\enough"
    )
