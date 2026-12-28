"""The hard cap of the real model run (`realruns/meter.py`, `realruns/driver.py`). No test here opens a connection."""

from __future__ import annotations

import json
import socket
import threading
from contextlib import suppress
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

anthropic = pytest.importorskip("anthropic")
httpx2 = pytest.importorskip("httpx2")

from realruns import driver, meter  # noqa: E402

HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-6"
FAKE = "sk-ant-" + "test-not-a-key"  # split, so no scanner takes it for a real one


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    connect = socket.socket.connect

    def local_only(self: socket.socket, address: Any) -> None:
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):  # Windows' event loop needs it
            raise AssertionError("a test tried to open a connection")
        connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)


def answer(tokens_in: int = 100, tokens_out: int = 10, code: int = 200, **more: Any) -> Any:
    body = {
        "id": "m",
        "type": "message",
        "role": "assistant",
        "model": HAIKU,
        "content": [{"type": "text", "text": "ok"}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out, **more},
    }
    if code != 200:
        body = {"type": "error", "error": {"type": "some_error", "message": f"no {FAKE}"}}
    return httpx2.Response(code, json=body)


def wired(tmp_path: Path, cap: int, *replies: Any) -> tuple[meter.Meter, Any, list[Any]]:
    """A meter on a fake connection that gives these replies in turn, the last one for ever."""
    sent: list[Any] = []

    def reply(request: Any) -> Any:
        sent.append(json.loads(request.content))
        got = replies[min(len(sent), len(replies)) - 1]
        if isinstance(got, Exception):
            raise got
        return httpx2.Response(got.status_code, content=got.content, headers=got.headers)

    m = meter.Meter(meter.Ledger(tmp_path / "l.sqlite", cap), httpx2.MockTransport(reply), sleep=lambda _s: None)
    return m, meter.client(m, key="none"), sent


def ask(sdk: Any, model: str = HAIKU, max_tokens: int = 100, **more: Any) -> Any:
    return sdk.messages.create(model=model, max_tokens=max_tokens, messages=[{"role": "user", "content": "hi"}], **more)


def test_a_call_is_counted_at_its_real_price(tmp_path: Path) -> None:
    m, sdk, _ = wired(tmp_path, 1_000_000, answer(1_000, 200))
    ask(sdk)
    assert m.ledger.used() == 200  # 1,000 x $0.10 + 200 x $0.50 per million
    ask(sdk, SONNET)
    assert m.ledger.used() == 200 + 4_000


def test_long_prompts_and_cache_writes_are_never_priced_too_low() -> None:
    assert meter.cost(HAIKU, 100_000, 0) == 10_000
    assert meter.cost(HAIKU, 100_001, 0) == 50_001
    assert meter.cost(HAIKU, 0, 0, cache_write=1_000) == 200
    body = {"model": HAIKU, "max_tokens": 10, "system": [{"cache_control": {"type": "ephemeral"}}]}
    assert meter.most(body, 1_000) > meter.most({"model": HAIKU, "max_tokens": 10}, 1_000)


def test_the_call_that_could_pass_the_cap_is_never_sent(tmp_path: Path) -> None:
    m, sdk, sent = wired(tmp_path, 3_000, answer(2_000, 100))
    with pytest.raises(meter.Stop, match="could pass the cap"):
        for _ in range(100):
            ask(sdk)
    before = len(sent)
    assert before > 1 and m.ledger.used() <= 3_000
    with pytest.raises(meter.Stop):
        ask(sdk)
    assert len(sent) == before


def test_code_that_swallows_errors_still_cannot_go_on(tmp_path: Path) -> None:
    """The stages catch `Exception` and fall back. `Stop` isn't one, so it reaches the runner."""
    _, sdk, sent = wired(tmp_path, 10, answer())
    with pytest.raises(meter.Stop), suppress(Exception):
        ask(sdk)
    assert sent == []


def test_a_lost_call_is_charged_in_full(tmp_path: Path) -> None:
    m, sdk, _ = wired(tmp_path, 1_000_000, answer(code=500), httpx2.ReadTimeout("slow"))
    with m.case() as calls:
        for kind in (anthropic.APIStatusError, anthropic.APITimeoutError):
            with pytest.raises(kind):
                ask(sdk)
    assert m.ledger.used() == sum(c["cost_microusd"] for c in calls) > 2 * 200
    assert all(c["stop"].startswith("error") for c in calls)


def test_a_busy_api_is_asked_again_and_costs_nothing(tmp_path: Path) -> None:
    m, sdk, sent = wired(tmp_path, 1_000_000, answer(code=529), answer(code=429), answer(1_000, 200))
    ask(sdk)
    assert len(sent) == 3 and m.ledger.used() == 200


def test_a_refused_request_stops_the_run_and_shows_no_key(tmp_path: Path) -> None:
    m, sdk, sent = wired(tmp_path, 1_000_000, answer(code=401))
    with pytest.raises(meter.Stop) as why:
        ask(sdk)
    assert "401" in str(why.value) and "sk-ant" not in str(why.value) and m.ledger.used() == 0
    with pytest.raises(meter.Stop):
        ask(sdk)
    assert len(sent) == 1


@pytest.mark.parametrize(
    "more",
    [
        {"model": "claude-opus-5-6"},
        {"tools": [{"type": "web_search_20260209", "name": "web_search"}]},
        {"extra_body": {"inference_geo": "us"}},
    ],
)
def test_what_the_cap_cannot_price_is_refused(tmp_path: Path, more: dict[str, Any]) -> None:
    _, sdk, sent = wired(tmp_path, 1_000_000, answer())
    with pytest.raises(meter.Stop):
        ask(sdk, **more)
    assert sent == []


def test_another_address_is_refused(tmp_path: Path) -> None:
    m, _, sent = wired(tmp_path, 1_000_000, answer())
    with pytest.raises(meter.Stop), httpx2.Client(transport=m) as other:
        other.post("https://example.org/v1/messages", json={"model": HAIKU, "max_tokens": 1})
    assert sent == []


def test_a_real_run_needs_the_key_the_official_address_and_fresh_prices() -> None:
    read = date.fromisoformat(meter.PRICES_READ)
    assert meter.refusals({"ANTHROPIC_API_KEY": FAKE}, read) == []
    assert "not set" in meter.refusals({}, read)[0]
    why = meter.refusals({"ANTHROPIC_API_KEY": FAKE, "ANTHROPIC_BASE_URL": "https://x.test"}, read)
    assert len(why) == 1 and FAKE not in why[0] and "x.test" not in why[0]
    assert meter.refusals({"ANTHROPIC_API_KEY": FAKE}, read + timedelta(days=meter.PRICES_GOOD_FOR_DAYS + 1))


# ---------- the runner ----------


def toy(tmp_path: Path, cap: int = 1_000_000, expected: int = 1_000, count: int = 30) -> driver.Spec:
    def play(job: driver.Job, sdk: Any) -> dict[str, Any]:
        try:
            return {"said": ask(sdk).content[0].text, "key": FAKE}
        except anthropic.APIError:
            return {"said": "a fallback"}

    return driver.Spec(
        name="toy",
        what="a toy run",
        cap=cap,
        expected={HAIKU: expected},
        jobs=lambda: [driver.Job(f"j{i}", HAIKU) for i in range(count)],
        play=play,
        pretend=lambda job, body, rng: ([{"type": "text", "text": job.id}], "end_turn"),
        report=lambda rows, label: ({"n": len(rows)}, f"{len(rows)} answers"),
        out=tmp_path / "out",
    )


def quiet(_line: str) -> None:
    pass


def test_a_finished_case_is_never_sent_again(tmp_path: Path) -> None:
    spec = toy(tmp_path)
    m, sdk, sent = wired(tmp_path, spec.cap, answer())
    assert driver.go(spec, m, sdk, driver.LABEL, tell=quiet) == ""
    assert driver.go(spec, m, sdk, driver.LABEL, tell=quiet) == "" and len(sent) == 30
    saved = (tmp_path / "out/real/answers.jsonl").read_text(encoding="utf-8")
    assert "sk-ant" not in saved and "[key removed]" in saved


def test_the_run_stops_at_the_cap_and_keeps_only_whole_cases(tmp_path: Path) -> None:
    spec = toy(tmp_path, cap=1_500)
    m, sdk, sent = wired(tmp_path, spec.cap, answer(1_000, 50))
    why = driver.go(spec, m, sdk, driver.LABEL, tell=quiet)
    rows = driver.read(tmp_path / "out/real/answers.jsonl", driver.LABEL)
    assert "could pass the cap" in why and 0 < len(rows) == len(sent) < 30 and m.ledger.used() <= 1_500
    assert all(r["answer"]["said"] == "ok" for r in rows)


def test_a_dear_sample_stops_the_run_until_the_owner_accepts_it(tmp_path: Path) -> None:
    spec = toy(tmp_path, expected=10)
    m, sdk, sent = wired(tmp_path, spec.cap, answer(1_000, 50))
    assert "1.5 times" in driver.go(spec, m, sdk, driver.LABEL, tell=quiet) and len(sent) == driver.SAMPLE
    assert driver.go(spec, m, sdk, driver.LABEL, tell=quiet, go_on=True) == "" and len(sent) == 30


def test_a_case_lost_to_an_error_is_tried_once_more(tmp_path: Path) -> None:
    spec = toy(tmp_path, count=1, expected=100_000)
    m, sdk, sent = wired(tmp_path, spec.cap, answer(code=500))
    for tries in (1, 2, 2):
        assert "lost" in driver.go(spec, m, sdk, driver.LABEL, tell=quiet) and len(sent) == tries


def test_a_finished_case_is_kept_when_another_one_meets_the_cap(tmp_path: Path) -> None:
    paid, refused = threading.Event(), threading.Event()

    def play(job: driver.Job, sdk: Any) -> dict[str, Any]:
        if job.id == "j1":
            paid.wait(10)
            try:
                ask(sdk)
            finally:
                refused.set()
        said = ask(sdk).content[0].text
        paid.set()
        assert refused.wait(10)  # the cap is met between this case's last call and its end
        return {"said": said}

    spec = driver.Spec(**{**toy(tmp_path, count=2).__dict__, "play": play})
    m, sdk, sent = wired(tmp_path, 300, answer(1_000, 50))
    assert "could pass the cap" in driver.go(spec, m, sdk, driver.LABEL, tell=quiet)
    rows = driver.read(tmp_path / "out/real/answers.jsonl", driver.LABEL)
    assert [r["job"] for r in rows] == ["j0"] and len(sent) == 1


def test_a_stop_the_stage_swallowed_still_drops_the_case(tmp_path: Path) -> None:
    def play(job: driver.Job, sdk: Any) -> dict[str, Any]:
        with suppress(BaseException):
            ask(sdk)
        return {"said": "a fallback"}

    spec = driver.Spec(**{**toy(tmp_path, count=1).__dict__, "play": play})
    m, sdk, sent = wired(tmp_path, 10, answer())
    assert "could pass the cap" in driver.go(spec, m, sdk, driver.LABEL, tell=quiet) and sent == []
    assert not (tmp_path / "out/real/answers.jsonl").exists()


def test_a_server_error_the_stage_passes_on_loses_the_case_and_not_the_run(tmp_path: Path) -> None:
    def play(job: driver.Job, sdk: Any) -> dict[str, Any]:
        try:
            return {"said": ask(sdk).content[0].text}
        except anthropic.APIError as e:
            raise RuntimeError("the stage's own error") from e

    spec = driver.Spec(**{**toy(tmp_path, count=2, expected=100_000).__dict__, "play": play})
    m, sdk, sent = wired(tmp_path, spec.cap, answer(code=500))
    assert "2 case(s) were lost" in driver.go(spec, m, sdk, driver.LABEL, tell=quiet) and len(sent) == 2


def test_a_fault_in_the_program_stops_the_run(tmp_path: Path) -> None:
    spec = driver.Spec(**{**toy(tmp_path).__dict__, "play": lambda job, sdk: {}["missing"]})
    m, sdk, _ = wired(tmp_path, spec.cap, answer())
    assert "the program failed" in driver.go(spec, m, sdk, driver.LABEL, tell=quiet)


def test_real_and_dry_answers_never_mix_and_answers_need_their_ledger(tmp_path: Path) -> None:
    spec = toy(tmp_path)
    m, sdk, _ = wired(tmp_path, spec.cap, answer())
    driver.go(spec, m, sdk, driver.LABEL, tell=quiet)
    path = tmp_path / "out/real/answers.jsonl"
    with pytest.raises(meter.Stop, match="mix"):
        driver.read(path, driver.DRY)
    other, sdk2, _ = wired(tmp_path / "new", spec.cap, answer())
    with pytest.raises(meter.Stop, match="no ledger"):
        driver.go(spec, other, sdk2, driver.LABEL, tell=quiet)


def test_a_dry_run_opens_no_connection_and_needs_no_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert driver.main(toy(tmp_path), ["dry"], {}) == 0
    result = json.loads((tmp_path / "out/dry/results.json").read_text(encoding="utf-8"))
    assert result["label"] == driver.DRY and result["complete"] and result["cases_answered"] == 30
    assert not (tmp_path / "out/real").exists() and "Finished" in capsys.readouterr().out


def test_a_run_that_is_not_ready_sends_nothing_and_a_dry_run_never_asks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = driver.Spec(**{**toy(tmp_path).__dict__, "ready": lambda: ["the set is missing"]})
    assert driver.main(spec, ["run"], {"ANTHROPIC_API_KEY": FAKE}) == driver.REFUSED
    assert "the set is missing" in capsys.readouterr().out and not (tmp_path / "out/real/answers.jsonl").exists()
    assert driver.main(spec, ["dry"], {}) == 0


def test_a_stage_can_say_which_errors_lose_a_case(tmp_path: Path) -> None:
    spec = driver.Spec(**{**toy(tmp_path, count=1, expected=100_000).__dict__, "lost": lambda answer, calls: False})
    m, sdk, _ = wired(tmp_path, spec.cap, answer(code=500))
    assert driver.go(spec, m, sdk, driver.LABEL, tell=quiet) == ""


def test_a_real_run_without_a_key_or_a_seal_sends_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert driver.main(toy(tmp_path), ["run"], {}) == driver.REFUSED
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().out and not (tmp_path / "out").exists()


# ---------- this repository's own run ----------


def test_this_run_is_sealed_and_its_estimate_fits_its_cap() -> None:
    from realruns.run import SPEC

    jobs = SPEC.jobs()
    assert driver.seal_problems(SPEC) == []
    assert SPEC.sealed and sum(SPEC.expected[j.group] for j in jobs) <= SPEC.cap


def test_every_dry_case_can_be_played_and_reported(tmp_path: Path) -> None:
    """The whole run on the stand-in, on a sample of the cases: no key, no connection, no money."""
    from realruns.run import SPEC

    jobs = SPEC.jobs()
    few = jobs[:: max(1, len(jobs) // 8)]
    small = driver.Spec(**{**SPEC.__dict__, "jobs": lambda: few, "out": tmp_path})
    assert driver.main(small, ["dry", "--go-on"], {}) == 0
    assert (tmp_path / "dry/report.md").read_text(encoding="utf-8").count(driver.DRY) == 1
