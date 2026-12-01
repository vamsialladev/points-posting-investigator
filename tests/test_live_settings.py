"""The live run's model settings are registered before any live call, and the code sends exactly them.

Amendment 3 (docs/preregistration-amendments.md). Thinking is on because it was chosen and written down, not
because a default happened to apply. Offline.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from app.evaluation import live_dev, spend
from app.evaluation import live_provider as live
from app.investigator import loop, prompt

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = yaml.safe_load((ROOT / "benchmarks" / "live-run-settings.yaml").read_text(encoding="utf-8"))


def test_the_code_sends_exactly_the_registered_settings():
    assert SETTINGS["thinking"] == live.THINKING == {"type": "adaptive"}
    assert SETTINGS["effort"] == live.EFFORT == "medium"
    assert SETTINGS["max_output_tokens_per_call"] == live.MAX_OUTPUT_TOKENS
    assert SETTINGS["model"] == live_dev.APPROVED_MODEL and SETTINGS["provider"] == live.LiveProvider.name
    assert SETTINGS["prompt_version"] == prompt.PROMPT_VERSION
    assert SETTINGS["message_format_version"] == live.MESSAGE_FORMAT_VERSION
    assert SETTINGS["answer_tool_strict"] is live.ANSWER_TOOL_STRICT is live.answer_tool()["strict"] is True
    assert SETTINGS["passes_per_incident"] == live_dev.PASSES
    assert SETTINGS["per_run_limit_usd"] == loop.Budget().max_cost_usd
    assert SETTINGS["total_cap_usd"] == spend.OWNER_CAP_USD
    assert SETTINGS["request_timeout_seconds"] == live.REQUEST_TIMEOUT_SECONDS
    assert SETTINGS["sdk_retries"] == 0 and SETTINGS["split"] == "dev"
    assert SETTINGS["sampling_parameters"] == "none" and SETTINGS["prompt_caching"] == "none"


def test_the_settings_are_an_amendment_and_no_frozen_file_holds_them():
    amendments = (ROOT / "docs" / "preregistration-amendments.md").read_text(encoding="utf-8")
    assert "## Amendment 3 (2026-11-29, before any live call)" in amendments
    assert "benchmarks/live-run-settings.yaml" in amendments and "`adaptive`" in amendments
    for frozen in ("docs/benchmark-protocol.md", "docs/hypotheses.md", "benchmarks/thresholds.yaml"):
        assert "live-run-settings" not in (ROOT / frozen).read_text(encoding="utf-8")
