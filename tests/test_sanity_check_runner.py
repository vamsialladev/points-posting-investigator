"""The runner for the dev sanity checks (owner, 2026-12-01). Offline: scripted clients, $0.

Each check has its own folder and ledger. A ledger's cap is what every earlier Phase 7 ledger left of the owner's
$3, so all of them together can't pass it. Nothing here is a model's result.

- **After amendments 7 and 8** ran live on 2026-12-01 and is finished: its runs used messages
  `live-messages-2026-12-01.1`, so the runner refuses to add live runs to it now that the code sends another format.
  (Until amendment 10 these tests ran it live with a scripted client; they now check the refusal instead.)
- **After amendment 10** is the one to run, with a re-run mode for runs lost to connection errors.

The ledger totals below are rounded to 6 places, so sums of them are compared within $0.000002.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import anthropic
import httpx2
import pytest

from app.evaluation import live_dev, spend

FAKE_KEY = "-".join(["sk", "ant", "test", "not", "a", "real", "one", "0000000000"])
LIVE_ENV = {
    "AI_PROVIDER": "anthropic",
    "FEATURE_LIVE_AI": "true",
    "ANTHROPIC_API_KEY": FAKE_KEY,
    "ANTHROPIC_MODEL": "claude-haiku-5-5",
}
PHASE7_SO_FAR = 0.392755  # primary $0.362538 + infrastructure re-runs $0.030217, from the two stored ledgers
AFTER_7_8 = 0.391722  # the stored ledger of the sanity check after amendments 7 and 8
TEN = live_dev.SANITY_CHECKS["10"]


def fingerprint(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


class NoConnection:
    """A client whose every call fails on the connection, like pass 3 after S09 on 2026-12-01."""

    def __init__(self) -> None:
        self.messages = self
        self.calls = 0

    def create(self, **_arguments: object) -> object:
        self.calls += 1
        raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(live_dev, "SLEEP", lambda _seconds: None)


# ---------- money ----------


def test_each_ledger_is_capped_at_what_the_earlier_phase_7_ledgers_left(tmp_path):
    assert live_dev.spent_before_the_sanity_check() == pytest.approx(PHASE7_SO_FAR, abs=2e-6)
    assert live_dev.spent_before_the_sanity_check(TEN) == pytest.approx(PHASE7_SO_FAR + AFTER_7_8, abs=2e-6)
    first = live_dev.after_ledger(spend.OWNER_CAP_USD, tmp_path / "a")
    ten = live_dev.after_ledger(spend.OWNER_CAP_USD, tmp_path / "b", check=TEN)
    assert first.cap_usd == pytest.approx(spend.OWNER_CAP_USD - PHASE7_SO_FAR, abs=2e-6)
    assert ten.cap_usd == pytest.approx(spend.OWNER_CAP_USD - PHASE7_SO_FAR - AFTER_7_8, abs=2e-6)


@pytest.mark.parametrize(("passes", "starts"), [(1, True), (2, True), (3, False)])
def test_after_amendment_10_two_batches_fit_and_the_full_57_do_not(passes, starts, capsys, tmp_path, monkeypatch):
    """57 runs at $0.05 is $2.85, more than the $2.22 left; 38 is $1.90, then 19 is $0.95."""
    monkeypatch.setattr(live_dev, "AFTER_10_FOLDER", tmp_path / "ten")
    assert live_dev.main(["--estimate", "--after-amendments", "10", "--passes", str(passes)], {}) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["would_start"] is starts
    assert shown["phase7_counted_before_this_ledger_usd"] == pytest.approx(PHASE7_SO_FAR + AFTER_7_8, abs=2e-6)
    assert not (tmp_path / "ten").exists(), "an estimate writes nothing"


def test_the_printed_cap_is_the_one_enforced_not_the_owners_total(tmp_path):
    ledger = live_dev.after_ledger(spend.OWNER_CAP_USD, tmp_path, check=TEN)
    line = live_dev.cap_line(ledger, spend.OWNER_CAP_USD)
    assert line == f"cap ${ledger.cap_usd:.6f} (what is left of the $3.00 cap)" and "cap $3.00," not in line
    assert live_dev.cap_line(spend.Ledger(tmp_path / "x.jsonl", 3.0, spend.LIVE), 3.0) == "cap $3.00"


# ---------- refusals ----------


def test_the_finished_check_after_7_and_8_refuses_new_live_runs_and_writes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(live_dev, "AFTER_FOLDER", tmp_path / "after")
    code = live_dev.main(
        ["--live", "--after-amendments", "--confirm", "machine is free", "--only", "S05", "--passes", "1"],
        LIVE_ENV,
        client=live_dev.DryRunClient(),
    )
    assert code == live_dev.REFUSED and not (tmp_path / "after").exists()
    assert "live-messages-2026-12-01.1" in capsys.readouterr().err


def test_a_live_start_without_the_settings_is_not_run_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "AFTER_10_FOLDER", tmp_path / "ten")
    code = live_dev.main(["--live", "--after-amendments", "10", "--confirm", "machine is free", "--passes", "2"], {})
    assert code == live_dev.NOT_RUN and not (tmp_path / "ten").exists()


def test_the_connection_rerun_mode_needs_a_sanity_check():
    assert live_dev.main(["--estimate", "--rerun-connection-losses"], {}) == live_dev.REFUSED


# ---------- runs ----------


def test_the_dry_run_writes_its_own_folder_with_amended_scoring_and_every_earlier_check_beside_it(tmp_path):
    live_before = fingerprint(live_dev.LIVE_FOLDER)
    dry = ["--dry-run", "--after-amendments", "10", "--folder", str(tmp_path)]
    code = live_dev.main(
        [*dry, "--only", "S05", "S17", "S18", "--passes", "1"],
        {},
        client=live_dev.DryRunClient(),
    )
    assert code == 0
    folder = tmp_path / TEN.dry_subfolder
    result = json.loads((folder / "investigator-dry-run-dev.json").read_text(encoding="utf-8"))
    assert result["label"] == live_dev.DRY_LABEL and result["scoring"] == live_dev.AMENDED_SCORING
    assert result["message_format_version"] == "live-messages-2026-12-01.2"
    comparison = (folder / "before-and-after.md").read_text(encoding="utf-8")
    assert "Before and after amendment 10" in comparison and "SANITY CHECK, NOT EVIDENCE" in comparison
    assert "| | Before | After amendments 7 and 8 | After amendment 10 |" in comparison
    assert "| alert-noise mistakes (ranked first, truth is something else) | 11 | 4 |" in comparison
    assert "| answers failing the schema | 17 | 40 |" in comparison
    assert fingerprint(live_dev.LIVE_FOLDER) == live_before, "the stored live results are not touched"


def test_a_scripted_live_run_is_labelled_a_sanity_check_and_counts_toward_the_same_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "AFTER_10_FOLDER", tmp_path / "ten")
    stored = [fingerprint(live_dev.LIVE_FOLDER), fingerprint(live_dev.AFTER_FOLDER)]
    code = live_dev.main(
        ["--live", "--after-amendments", "10", "--confirm", "machine is free", "--only", "S05", "--passes", "1"],
        LIVE_ENV,
        client=live_dev.DryRunClient(),
    )
    assert code == 0
    result = json.loads((tmp_path / "ten" / f"{TEN.stem}.json").read_text(encoding="utf-8"))
    assert result["label"] == live_dev.SANITY_LABEL_10 and "NOT EVIDENCE" in result["label"]
    assert result["ledger"]["cap_usd"] == pytest.approx(spend.OWNER_CAP_USD - PHASE7_SO_FAR - AFTER_7_8, abs=2e-6)
    assert result["replaced_by_connection_reruns"] == []
    written = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "ten").rglob("*") if p.is_file())
    assert FAKE_KEY not in written and "sk-ant-" not in written
    assert [fingerprint(live_dev.LIVE_FOLDER), fingerprint(live_dev.AFTER_FOLDER)] == stored


def test_runs_lost_to_the_connection_are_re_run_once_each_and_replace_the_lost_ones(tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "AFTER_10_FOLDER", tmp_path / "ten")
    base = ["--live", "--after-amendments", "10", "--confirm", "machine is free", "--only", "S05", "S18"]
    lost_client = NoConnection()
    assert live_dev.main([*base, "--passes", "1"], LIVE_ENV, client=lost_client) == 0
    assert lost_client.calls == 2 * (1 + 3), "each run's one call was tried 4 times: once and 3 retries"
    result = json.loads((tmp_path / "ten" / f"{TEN.stem}.json").read_text(encoding="utf-8"))
    assert result["summary"]["stop_reasons"] == {"provider_unavailable": 2}
    assert result["summary"]["transient_retries_amendment_10"] == "6 in 2 run(s), of 2 run(s) that record retries"

    again = [*base, "--passes", "1", "--rerun-connection-losses"]
    assert live_dev.main(again, LIVE_ENV, client=live_dev.DryRunClient()) == 0
    result = json.loads((tmp_path / "ten" / f"{TEN.stem}.json").read_text(encoding="utf-8"))
    assert result["replaced_by_connection_reruns"] == ["live-dev-S05-pass1", "live-dev-S18-pass1"]
    assert "provider_unavailable" not in result["summary"]["stop_reasons"]
    assert "replaced by one re-run" in result["supplementary_note"]
    assert (tmp_path / "ten" / "runs" / "live-dev-S05-pass1.json").exists(), "the lost run itself is kept"

    # Once each: a second call has nothing left to do and sends nothing.
    never = NoConnection()
    assert live_dev.main(again, LIVE_ENV, client=never) == 0 and never.calls == 0


def test_a_rerun_that_fails_again_counts_as_no_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "AFTER_10_FOLDER", tmp_path / "ten")
    base = ["--live", "--after-amendments", "10", "--confirm", "machine is free", "--only", "S05", "--passes", "1"]
    assert live_dev.main(base, LIVE_ENV, client=NoConnection()) == 0
    assert live_dev.main([*base, "--rerun-connection-losses"], LIVE_ENV, client=NoConnection()) == 0
    result = json.loads((tmp_path / "ten" / f"{TEN.stem}.json").read_text(encoding="utf-8"))
    assert result["replaced_by_connection_reruns"] == ["live-dev-S05-pass1"]
    assert result["incidents"][0]["valid_answer"] is False


def test_with_nothing_lost_the_rerun_mode_is_not_run(tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "AFTER_10_FOLDER", tmp_path / "ten")
    base = ["--live", "--after-amendments", "10", "--confirm", "machine is free", "--only", "S05", "--passes", "1"]
    assert live_dev.main(base, LIVE_ENV, client=live_dev.DryRunClient()) == 0
    assert live_dev.main([*base, "--rerun-connection-losses"], LIVE_ENV, client=NoConnection()) == live_dev.NOT_RUN
