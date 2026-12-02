"""The runner for the sanity check after amendments 7 and 8 (owner, 2026-12-01). Offline: scripted client, $0.

Its own folder and ledger. The ledger's cap is what the earlier Phase 7 ledgers left of the owner's $3, so the
three together can't pass it. The full 57 runs at $0.05 each don't fit in that, so the runner refuses them and the
owner's plan runs them in two batches. Nothing here is a model's result.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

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


def fingerprint(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in folder.rglob("*")
        if p.is_file()
    }


def test_the_ledger_is_capped_at_what_phase_7_left_of_the_owners_cap(tmp_path):
    assert live_dev.spent_before_the_sanity_check() == pytest.approx(PHASE7_SO_FAR, abs=1e-6)
    ledger = live_dev.after_ledger(spend.OWNER_CAP_USD, tmp_path)
    assert ledger.cap_usd == pytest.approx(spend.OWNER_CAP_USD - PHASE7_SO_FAR, abs=1e-6)


@pytest.mark.parametrize(("passes", "starts"), [(1, True), (2, True), (3, False)])
def test_the_batches_fit_and_the_full_57_do_not(passes, starts, capsys, tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "AFTER_FOLDER", tmp_path / "after")
    assert live_dev.main(["--estimate", "--after-amendments", "--passes", str(passes)], {}) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["would_start"] is starts and shown["phase7_counted_before_this_ledger_usd"] == PHASE7_SO_FAR
    assert not (tmp_path / "after").exists(), "an estimate writes nothing"


def test_a_live_start_without_the_settings_is_not_run_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "AFTER_FOLDER", tmp_path / "after")
    code = live_dev.main(["--live", "--after-amendments", "--confirm", "machine is free", "--passes", "2"], {})
    assert code == live_dev.NOT_RUN and not (tmp_path / "after").exists()


def test_the_dry_run_writes_its_own_folder_with_amended_scoring_and_a_before_and_after(tmp_path):
    live_before = fingerprint(live_dev.LIVE_FOLDER)
    code = live_dev.main(
        ["--dry-run", "--after-amendments", "--folder", str(tmp_path), "--only", "S05", "S17", "S18", "--passes", "1"],
        {},
        client=live_dev.DryRunClient(),
    )
    assert code == 0
    folder = tmp_path / live_dev.AFTER_DRY_SUBFOLDER
    result = json.loads((folder / "investigator-dry-run-dev.json").read_text(encoding="utf-8"))
    assert result["label"] == live_dev.DRY_LABEL and result["scoring"] == live_dev.AMENDED_SCORING
    assert result["prompt_version"] == "investigator-2026-12-01.1"
    assert result["message_format_version"] == live_dev.live.MESSAGE_FORMAT_VERSION  # a dry run uses today's code
    comparison = (folder / "before-and-after.md").read_text(encoding="utf-8")
    assert "SANITY CHECK, NOT EVIDENCE" in comparison and "DRY RUN" in comparison
    assert "| alert-noise mistakes (ranked first, truth is something else) | 11 |" in comparison
    assert "| answers failing the schema | 17 |" in comparison
    assert fingerprint(live_dev.LIVE_FOLDER) == live_before, "the stored live results are not touched"


def test_a_scripted_live_run_is_labelled_a_sanity_check_and_counts_toward_the_same_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(live_dev, "AFTER_FOLDER", tmp_path / "after")
    live_before = fingerprint(live_dev.LIVE_FOLDER)
    code = live_dev.main(
        ["--live", "--after-amendments", "--confirm", "machine is free", "--only", "S05", "--passes", "1"],
        LIVE_ENV,
        client=live_dev.DryRunClient(),
    )
    assert code == 0
    result = json.loads(
        (tmp_path / "after" / "investigator-live-dev-after-amendments-7-8.json").read_text(encoding="utf-8")
    )
    assert result["label"] == live_dev.SANITY_LABEL and "NOT EVIDENCE" in result["label"]
    assert result["ledger"]["cap_usd"] == pytest.approx(spend.OWNER_CAP_USD - PHASE7_SO_FAR, abs=1e-6)
    assert (tmp_path / "after" / "before-and-after.md").exists()
    written = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "after").rglob("*") if p.is_file())
    assert FAKE_KEY not in written and "sk-ant-" not in written
    assert fingerprint(live_dev.LIVE_FOLDER) == live_before
