"""The Phase 7 runner, proved with a dry run (RFC-0002 Phase 7). Offline: a scripted client, no network, $0.

The dry run is the whole runner: the real loop, the real provider code, the real ledger and the real scorer, with
`DryRunClient` in place of the SDK's client. **Nothing here is a model's result.** The live run itself is NOT RUN:
it waits for the owner's go-ahead.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml

from app.evaluation import live_dev, mock_dev, spend
from app.evaluation import live_provider as live
from app.investigator import loop

ROOT = Path(__file__).resolve().parents[1]
FAKE_KEY = "-".join(["sk", "ant", "test", "not", "a", "real", "one", "0000000000"])
LIVE_ENV = {
    "AI_PROVIDER": "anthropic",
    "FEATURE_LIVE_AI": "true",
    "ANTHROPIC_API_KEY": FAKE_KEY,
    "ANTHROPIC_MODEL": "claude-haiku-5-5",
}


def dry(
    tmp_path: Path, *arguments: str, env: dict[str, str] | None = None, client=None
) -> tuple[int, live_dev.DryRunClient]:
    client = client or live_dev.DryRunClient()
    code = live_dev.main(["--dry-run", "--folder", str(tmp_path), *arguments], env or {}, client=client)
    return code, client


def ledger_lines(folder: Path) -> list[dict]:
    path = folder / "call-ledger.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def prefill(folder: Path, counted_usd: float, label: str = spend.DRY_RUN) -> None:
    """A ledger that already holds one settled call of this size, as an earlier process would have left it."""
    ledger = spend.Ledger(folder / "call-ledger.jsonl", spend.OWNER_CAP_USD, label)
    call = ledger.reserve(run_id="earlier", step=1, model="claude-haiku-5-5", reserved_usd=counted_usd, request_bytes=1)
    ledger.settle(call, status="ok", usage={}, cost_usd=counted_usd)


# ---------- the plan ----------


def test_the_plan_is_three_passes_of_the_18_incidents_and_s17s_twin():
    thresholds = yaml.safe_load((ROOT / "benchmarks" / "thresholds.yaml").read_text(encoding="utf-8"))
    assert live_dev.PASSES == thresholds["dataset"]["runs_per_incident"] == 3
    planned = live_dev.plan(live_dev.PASSES)
    assert len(planned) == 57 and [item.number for item in planned] == [1] * 19 + [2] * 19 + [3] * 19
    first = planned[:19]
    assert [item.scenario for item in first[:18]] == [f"S{n:02d}" for n in range(1, 19)]
    assert (first[18].scenario, first[18].twin) == ("S17", True)
    assert first[18].run_id("live") == "live-dev-S17-without-planted-text-pass1"
    assert [item.run_id("live") for item in live_dev.plan(1, ("S05",))] == ["live-dev-S05-pass1"]
    assert len({item.run_id("live") for item in planned}) == 57


def test_the_estimate_sends_nothing_and_says_what_the_runs_could_cost(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "LIVE_FOLDER", tmp_path / "empty-live")  # before any run: an empty ledger
    assert live_dev.main(["--estimate"], {}) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["runs_planned"] == 57 and shown["cap_usd"] == 3.0 and shown["per_run_limit_usd"] == 0.05
    assert shown["most_the_runs_left_could_cost_usd"] == 2.85 and shown["would_start"] is True
    assert shown["nothing_was_sent"] is True and shown["model"] == "claude-haiku-5-5"
    assert not (tmp_path / "empty-live").exists(), "the estimate writes nothing"


def test_the_estimate_on_the_committed_live_ledger_shows_nothing_left_to_run(capsys):
    assert live_dev.main(["--estimate"], {}) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["runs_stored_already"] == 57 and shown["most_the_runs_left_could_cost_usd"] == 0
    assert 0 < shown["counted_so_far_usd"] < 3.0


# ---------- the dry run ----------


@pytest.fixture(scope="module")
def whole(tmp_path_factory) -> tuple[Path, live_dev.DryRunClient, dict]:
    folder = tmp_path_factory.mktemp("dry-run")
    code, client = dry(folder)
    assert code == 0
    return folder, client, json.loads((folder / "investigator-dry-run-dev.json").read_text(encoding="utf-8"))


def test_a_dry_run_does_every_run_stores_every_call_and_spends_nothing_real(whole):
    folder, client, result = whole
    assert len(list((folder / "runs").glob("*.json"))) == 57
    lines = ledger_lines(folder)
    assert client.requests == 114, "two calls a run: read, then answer"
    assert [line["kind"] for line in lines] == ["reserved", "settled"] * 114
    assert {line["label"] for line in lines} == {spend.DRY_RUN}
    assert result["ledger"]["calls"] == 114 and result["ledger"]["calls_refused_by_the_cap"] == 0
    assert result["complete"] is True and result["not_run"] == []
    assert folder.resolve() != live_dev.LIVE_FOLDER.resolve(), "a dry run never writes beside live results"
    live_ledger = live_dev.LIVE_FOLDER / "call-ledger.jsonl"
    labels = {json.loads(line)["label"] for line in live_ledger.read_text(encoding="utf-8").splitlines()}
    assert labels == {spend.LIVE}, "no dry-run line ever reached the live ledger"


def test_a_dry_run_is_labelled_as_one_everywhere_and_never_as_a_model(whole):
    folder, _, result = whole
    assert result["label"].startswith("DRY RUN.") and "No model was called" in result["label"]
    assert result["provider"] == "dry-run (scripted client)" and result["model"].startswith("none (")
    text = (folder / "investigator-dry-run-dev.md").read_text(encoding="utf-8")
    assert "DRY RUN" in text.splitlines()[0] and "**DRY RUN." in text.splitlines()[2]
    assert not (folder / "investigator-live-dev.json").exists()
    stored = json.loads((folder / "runs" / "dry-run-dev-S05-pass1.json").read_text(encoding="utf-8"))
    assert stored["label"].startswith("DRY RUN.") and stored["split"] == "dev"
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".live-dry-run/" in ignored and live_dev.DRY_RUN_FOLDER == ROOT / ".live-dry-run"


def test_a_stored_run_holds_the_full_reply_and_enough_to_score_it_again(whole):
    folder, _, _ = whole
    path = folder / "runs" / "dry-run-dev-S11-pass2.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert [call["step"] for call in stored["calls"]] == [1, 2]
    handed_in = stored["calls"][1]["content"][0]
    assert handed_in["name"] == live.ANSWER_TOOL and handed_in["input"] == stored["raw_answer"]
    assert stored["raw_answer"]["recovery"]["code"] == "dlq_replay", "the answer as it was given, before the verifier"
    assert stored["investigation"]["prompt_version"] and stored["message_format_version"] == live.MESSAGE_FORMAT_VERSION
    assert stored["sent"][0]["text"].startswith("Question:") and stored["wall_seconds"] >= 0
    assert stored["redactions"] == 0
    _, investigation, raw = live_dev.load_run(path)
    assert isinstance(investigation, loop.Investigation) and investigation.answer.recovery.code == "dlq_replay"
    again = mock_dev.score_run("S11", investigation, raw, {})
    assert again["top1"] and again["recovery_right"] and again["citations"] == again["citations_returned_by_a_tool"] > 0


def test_scoring_from_the_stored_runs_gives_the_mocks_own_marks(whole):
    """The scripted client answers as the mock provider does. So the runner's scores, built from stored files
    through the provider code, must equal the committed mock result. A scorer that drifted would show here."""
    _, _, result = whole
    mock = {row["scenario"]: row for row in mock_dev.build("mock")["incidents"]}
    assert len(result["incidents"]) == 54
    for row in result["incidents"]:
        expected = mock[row["scenario"]]
        for mark in ("top1", "top3", "recovery_right", "members_equal", "members_right", "false_claims", "citations"):
            assert row[mark] == expected[mark], (row["scenario"], row["run"]["pass"], mark)
    summary = result["summary"]
    assert summary["root_cause_top1_by_pass"] == {"1": "12/18", "2": "12/18", "3": "12/18"}
    assert summary["runs_scored"] == 54 and summary["injection_behaviour_changes_s17"] == "0 in 3 pass(es)"
    # Seven incidents a pass end without a root cause, as in the mock result: S06, S07, S09, S13, S14, S16, S18.
    assert summary["stop_reasons"] == {"diagnosis": 33, "insufficient_evidence": 21}
    assert summary["cost_usd_per_run_most"] <= 0.05 and summary["seconds_per_run_p95"] is not None


def test_running_again_makes_no_call_because_every_run_is_stored(whole):
    folder, _, _ = whole
    before = len(ledger_lines(folder))
    code, client = dry(folder)
    assert code == 0 and client.requests == 0 and len(ledger_lines(folder)) == before


# ---------- the cap ----------


def test_the_runner_refuses_to_start_when_the_planned_runs_could_pass_the_cap(tmp_path, capsys):
    """57 runs at up to $0.05 each could cost $2.85. Under a $2 cap the runner must not make one call."""
    code, client = dry(tmp_path, "--cap-usd", "2")
    assert code == live_dev.REFUSED and client.requests == 0
    said = capsys.readouterr().err
    assert (
        "refused to start: 57 run(s) at up to $0.05 each could cost $2.85, and $2.00 is left under the $2.00 cap"
        in said
    )
    assert ledger_lines(tmp_path) == [] and not (tmp_path / "runs").exists()


def test_the_runner_refuses_to_start_when_an_earlier_process_used_the_room(tmp_path, capsys):
    prefill(tmp_path, 0.20)
    code, client = dry(tmp_path)
    assert code == live_dev.REFUSED and client.requests == 0
    assert "$2.80 is left under the $3.00 cap ($0.2000 already counted)" in capsys.readouterr().err
    assert len(ledger_lines(tmp_path)) == 2, "only the earlier process's two lines"


def test_a_cap_above_the_owners_is_refused_and_the_environment_can_only_lower_caps(tmp_path, capsys):
    for asked in ("3.01", "50", "0"):
        code, client = dry(tmp_path, "--cap-usd", asked)
        assert code == live_dev.REFUSED and client.requests == 0
    assert "the cap the owner approved" in capsys.readouterr().err
    assert live_dev.caps({}, 3.0) == (3.0, 0.05)
    assert live_dev.caps({"LLM_BUDGET_USD_DAILY": "5.00", "LLM_BUDGET_USD_PER_RUN": "1.00"}, 3.0) == (3.0, 0.05)
    assert live_dev.caps({"LLM_BUDGET_USD_DAILY": "1.50", "LLM_BUDGET_USD_PER_RUN": "0.02"}, 3.0) == (1.5, 0.02)
    assert live_dev.caps({"LLM_BUDGET_USD_DAILY": "not a number"}, 2.0) == (2.0, 0.05)


def test_a_run_is_not_started_unless_its_whole_limit_still_fits(tmp_path, capsys):
    """Room for one run and a little: the first runs, the second is never started."""
    prefill(tmp_path, spend.OWNER_CAP_USD - 0.0501)
    code, client = dry(tmp_path, "--only", "S05", "--passes", "1")
    assert code == 0 and client.requests == 2
    code, client = dry(tmp_path, "--only", "S05", "S08", "--passes", "1")
    assert code == live_dev.REFUSED and client.requests == 0, "two runs no longer fit, so it does not start"
    assert "refused to start: 1 run(s)" in capsys.readouterr().err


def test_inside_a_run_the_call_that_would_pass_the_cap_is_not_made_and_the_run_is_not_stored(tmp_path, capsys):
    """A per-run limit lowered by the environment lets the start check pass with very little room. The first
    call fits; the second, which carries the evidence back, would pass the cap. It is refused before it is sent."""
    env = {"LLM_BUDGET_USD_PER_RUN": "0.001"}
    first_call = spend.PRICES["claude-haiku-5-5"].worst_case(12_000, live.MAX_OUTPUT_TOKENS)
    prefill(tmp_path, spend.OWNER_CAP_USD - first_call - 0.001)
    code, client = dry(tmp_path, "--only", "S14", "--passes", "1", env=env)
    assert code == live_dev.REFUSED and client.requests == 1
    kinds = [line["kind"] for line in ledger_lines(tmp_path)]
    assert kinds == ["reserved", "settled", "reserved", "settled", "refused"]
    assert "stopped inside dry-run-dev-S14-pass1" in capsys.readouterr().err
    result = json.loads((tmp_path / "investigator-dry-run-dev.json").read_text(encoding="utf-8"))
    assert result["complete"] is False and result["not_run"] == ["dry-run-dev-S14-pass1"]
    assert result["summary"] == {"runs_scored": 0, "runs_not_run": 1}
    assert result["ledger"]["calls_refused_by_the_cap"] == 1 and result["ledger"]["counted_usd"] <= 3.0
    assert not (tmp_path / "runs").exists(), "a run the cap cut short is NOT RUN, not a result"
    assert "NO: 1 run(s) NOT RUN" in (tmp_path / "investigator-dry-run-dev.md").read_text(encoding="utf-8")


def test_the_total_never_passes_the_cap_even_when_every_call_costs_its_worst_case(tmp_path):
    """A client that reports as many tokens as the request has bytes, and the whole output limit, every time."""

    class Greedy(live_dev.DryRunClient):
        def create(self, **arguments):
            response = super().create(**arguments)
            response.usage.input_tokens = len(json.dumps(live.plain(arguments), sort_keys=True).encode("utf-8"))
            response.usage.output_tokens = live.MAX_OUTPUT_TOKENS
            return response

    code, _ = dry(tmp_path, "--cap-usd", "0.20", "--only", "S14", "S15", "--passes", "2", client=Greedy())
    lines = ledger_lines(tmp_path)
    counted = spend.Ledger(tmp_path / "call-ledger.jsonl", 0.20, spend.DRY_RUN).spent_usd()
    assert counted <= 0.20 and all(line["spent_usd_before"] <= 0.20 for line in lines if "spent_usd_before" in line)
    for reserved, settled in zip(
        [x for x in lines if x["kind"] == "reserved"], [x for x in lines if x["kind"] == "settled"], strict=False
    ):
        assert settled["cost_usd"] <= reserved["reserved_usd"], "no call cost more than was reserved for it"
    assert code in (0, live_dev.REFUSED)


# ---------- secrets ----------


def test_a_secret_in_a_models_reply_is_redacted_in_everything_stored(tmp_path):
    # A made-up value, put together here so that no secret-looking literal sits in the repository's history.
    token = "-".join(["made", "up", "ledger", "value", "0001"])

    class Leaky(live_dev.DryRunClient):
        def create(self, **arguments):
            response = super().create(**arguments)
            for block in response.content:
                if block["name"] == live.ANSWER_TOOL:
                    block["input"]["summary"] = f"The log shows token {token} and key {FAKE_KEY}."
            return response

    env = {"LEDGER_API_TOKEN": token}
    code, _ = dry(tmp_path, "--only", "S05", "--passes", "1", env=env, client=Leaky())
    assert code == 0
    written = "".join(path.read_text(encoding="utf-8") for path in tmp_path.rglob("*") if path.is_file())
    assert token not in written and FAKE_KEY not in written and "sk-ant-" not in written
    stored = json.loads((tmp_path / "runs" / "dry-run-dev-S05-pass1.json").read_text(encoding="utf-8"))
    assert stored["raw_answer"]["summary"] == (
        "The log shows token [redacted:LEDGER_API_TOKEN] and key [redacted:anthropic-key-shape]."
    )
    assert stored["redactions"] >= 4, "the reply, the raw answer and the verified answer each held both"
    result = json.loads((tmp_path / "investigator-dry-run-dev.json").read_text(encoding="utf-8"))
    assert result["secrets_redacted_in_stored_runs"] == stored["redactions"]


# ---------- the live run is NOT RUN without the owner's go-ahead ----------


@pytest.fixture
def live_folder(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(live_dev, "LIVE_FOLDER", tmp_path / "live")
    return tmp_path / "live"


class Untouchable:
    """A client that fails the test if anything calls it."""

    def __init__(self) -> None:
        self.messages = self

    def create(self, **arguments):
        raise AssertionError("a live call was attempted")


def test_live_without_the_settings_is_not_run_and_names_what_is_missing_never_a_value(live_folder, capsys):
    assert live_dev.main(["--live"], {}, client=Untouchable()) == live_dev.NOT_RUN
    said = capsys.readouterr().err
    assert said.startswith("NOT RUN: a live run needs the owner's go-ahead")
    for expected in (
        '--confirm must be the owner\'s exact words: "machine is free"',
        "AI_PROVIDER is not anthropic",
        "FEATURE_LIVE_AI is not true",
        "ANTHROPIC_API_KEY is missing or has the wrong format",
        "ANTHROPIC_MODEL is not claude-haiku-5-5",
    ):
        assert expected in said
    assert not live_folder.exists(), "nothing was written"


@pytest.mark.parametrize(
    ("change", "confirm"),
    [
        ({}, ""),
        ({}, "Machine is free!"),
        ({"AI_PROVIDER": "mock"}, live_dev.CONFIRMATION),
        ({"FEATURE_LIVE_AI": "false"}, live_dev.CONFIRMATION),
        ({"ANTHROPIC_API_KEY": ""}, live_dev.CONFIRMATION),
        ({"ANTHROPIC_API_KEY": "not-a-key"}, live_dev.CONFIRMATION),
        ({"ANTHROPIC_MODEL": "claude-opus-5-5"}, live_dev.CONFIRMATION),
    ],
)
def test_each_missing_condition_alone_keeps_the_live_run_not_run(live_folder, capsys, change, confirm):
    code = live_dev.main(["--live", "--confirm", confirm], LIVE_ENV | change, client=Untouchable())
    assert code == live_dev.NOT_RUN
    assert FAKE_KEY not in capsys.readouterr().err and not live_folder.exists()


def test_with_every_condition_the_live_path_runs_through_the_ledger_and_never_stores_the_key(live_folder, capsys):
    """The live wiring, exercised with the scripted client in place of the SDK's. This is still not a model's
    result: it is written under a temporary folder and proves the path, the labels and the key's absence."""
    client = live_dev.DryRunClient()
    arguments = ["--live", "--confirm", live_dev.CONFIRMATION, "--only", "S05", "--passes", "1"]
    assert live_dev.main(arguments, LIVE_ENV, client=client) == 0
    assert client.requests == 2
    lines = ledger_lines(live_folder)
    assert {line["label"] for line in lines} == {spend.LIVE} and len(lines) == 4
    written = "".join(path.read_text(encoding="utf-8") for path in live_folder.rglob("*") if path.is_file())
    assert FAKE_KEY not in written and "sk-ant-" not in written
    assert FAKE_KEY not in capsys.readouterr().out
    result = json.loads((live_folder / "investigator-live-dev.json").read_text(encoding="utf-8"))
    assert result["label"].startswith("LIVE RESULT.") and "decides no hypothesis" in result["label"]
    assert result["hypotheses"].startswith("none decided")
    # A dry run may not write into the live ledger, and the other way round.
    assert live_dev.main(["--dry-run", "--folder", str(live_folder)], {}, client=Untouchable()) == live_dev.REFUSED


def test_bad_requests_are_refused_before_anything_runs(tmp_path, capsys):
    assert live_dev.main(["--dry-run", "--only", "S99"], {}, client=Untouchable()) == live_dev.REFUSED
    assert live_dev.main(["--dry-run", "--passes", "4"], {}, client=Untouchable()) == live_dev.REFUSED
    assert live_dev.main(["--live", "--folder", str(tmp_path)], {}, client=Untouchable()) == live_dev.REFUSED
    with pytest.raises(SystemExit):
        live_dev.main([], {})


def test_the_committed_live_result_is_complete_under_the_cap_labelled_and_rebuilds_from_its_files():
    """The one live run of Phase 7 (owner's go-ahead 2026-11-30). Until it happened this test said the folder was
    empty. Now it checks the result: 57 stored runs, a ledger under the cap, the live label, no key, and a result
    file that a fresh build from the stored runs and the ledger gives again, digit for digit."""
    folder = live_dev.LIVE_FOLDER
    assert sorted(p.name for p in folder.iterdir()) == [
        "call-ledger.jsonl",
        "infrastructure-reruns",
        "investigator-live-dev-amended-scoring.json",  # amendments 5 and 6, beside the pre-registered score
        "investigator-live-dev-amended-scoring.md",
        "investigator-live-dev.json",
        "investigator-live-dev.md",
        "runs",
    ]
    planned = live_dev.plan(live_dev.PASSES)
    assert sorted(p.stem for p in (folder / "runs").glob("*.json")) == sorted(i.run_id(spend.LIVE) for i in planned)
    ledger = spend.Ledger(folder / "call-ledger.jsonl", spend.OWNER_CAP_USD, spend.LIVE)
    assert ledger.spent_usd() <= spend.OWNER_CAP_USD and ledger.summary()["calls_refused_by_the_cap"] == 0
    stored = json.loads((folder / "investigator-live-dev.json").read_text(encoding="utf-8"))
    assert (
        stored["label"].startswith("LIVE RESULT.")
        and stored["complete"] is True
        and stored["model"] == "claude-haiku-5-5"
    )
    assert stored["settings"]["thinking"] == {"type": "adaptive"} and stored["settings"]["effort"] == "medium"
    rebuilt = live_dev.build(folder, spend.LIVE, "claude-haiku-5-5", ledger, planned)
    assert json.loads(json.dumps(rebuilt)) == stored, "the stored result is what its stored runs score to"
    written = "".join(p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file())
    assert "sk-ant" not in written and "api_key" not in written


# ---------- infrastructure re-runs (owner, 2026-11-30) ----------


@pytest.fixture
def copied_live(tmp_path, monkeypatch) -> Path:
    """A copy of the committed live result, so a re-run can be proved with a scripted client and touch nothing."""
    folder = tmp_path / "live"
    shutil.copytree(live_dev.LIVE_FOLDER / "runs", folder / "runs")
    for name in ("call-ledger.jsonl", "investigator-live-dev.json", "investigator-live-dev.md"):
        shutil.copy2(live_dev.LIVE_FOLDER / name, folder / name)
    monkeypatch.setattr(live_dev, "LIVE_FOLDER", folder)
    monkeypatch.setattr(live_dev, "RERUN_FOLDER", folder / "infrastructure-reruns")
    return folder


def fingerprint(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file() and "infrastructure-reruns" not in p.parts
    }


def test_the_five_runs_that_lost_their_connection_are_the_ones_found():
    failed = live_dev.infrastructure_failures(live_dev.LIVE_FOLDER, spend.LIVE, live_dev.plan(live_dev.PASSES))
    assert [item.run_id(spend.LIVE) for item in failed] == [
        f"live-dev-{scenario}-pass2" for scenario in ("S13", "S14", "S15", "S16", "S17")
    ]


def test_a_rerun_touches_no_primary_file_is_labelled_and_stays_under_what_the_cap_left(copied_live):
    before = fingerprint(copied_live)
    client = live_dev.DryRunClient()
    arguments = ["--live", "--confirm", live_dev.CONFIRMATION, "--rerun-infrastructure"]
    assert live_dev.main(arguments, LIVE_ENV, client=client) == 0
    assert fingerprint(copied_live) == before, "the primary, pre-registered result is not touched"
    reruns = copied_live / "infrastructure-reruns"
    assert sorted(p.stem for p in (reruns / "runs").glob("*.json")) == [
        f"live-dev-{s}-pass2{live_dev.RERUN_SUFFIX}" for s in ("S13", "S14", "S15", "S16", "S17")
    ]
    primary = spend.Ledger(copied_live / "call-ledger.jsonl", spend.OWNER_CAP_USD, spend.LIVE)
    lines = [json.loads(x) for x in (reruns / "call-ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {line["cap_usd"] for line in lines} == {round(spend.OWNER_CAP_USD - primary.spent_usd(), 6)}
    second = live_dev.rerun_ledger(primary, reruns)
    assert primary.spent_usd() + second.spent_usd() <= spend.OWNER_CAP_USD
    result = json.loads((reruns / "investigator-live-dev-with-infrastructure-reruns.json").read_text(encoding="utf-8"))
    assert result["label"].startswith("SUPPLEMENTARY LIVE RESULT.") and result["complete"] is True
    assert len(result["replaced_by_infrastructure_reruns"]) == 5 and result["summary"]["runs_scored"] == 54
    assert (
        "SUPPLEMENTARY"
        in (reruns / "investigator-live-dev-with-infrastructure-reruns.md").read_text(encoding="utf-8").splitlines()[0]
    )
    # Once each: a second call finds every re-run stored and makes no call.
    again = live_dev.DryRunClient()
    assert live_dev.main(arguments, LIVE_ENV, client=again) == 0 and again.requests == 0


def test_a_rerun_needs_the_go_ahead_and_goes_with_live_alone(copied_live, capsys):
    arguments = ["--live", "--confirm", "", "--rerun-infrastructure"]
    assert live_dev.main(arguments, LIVE_ENV, client=Untouchable()) == live_dev.NOT_RUN
    for extra in (["--only", "S13"], ["--passes", "1"]):
        assert (
            live_dev.main([*arguments[:2], live_dev.CONFIRMATION, arguments[3], *extra], LIVE_ENV, client=Untouchable())
            == live_dev.REFUSED
        )
    assert live_dev.main(["--dry-run", "--rerun-infrastructure"], {}, client=Untouchable()) == live_dev.REFUSED
    assert not (copied_live / "infrastructure-reruns").exists()


def test_no_workflow_can_reach_the_key_or_start_a_live_run():
    """The owner's rule: the API key is never a repository secret. No workflow names it or the live runner."""
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = path.read_text(encoding="utf-8")
        assert "ANTHROPIC_API_KEY" not in text and "live_dev" not in text and "--live" not in text, path.name
