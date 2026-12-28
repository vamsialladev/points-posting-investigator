"""The larger-model run (`realruns/run.py`). Pure code on the public dev incidents: no model and no network."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

pytest.importorskip("anthropic")

from app.evaluation import heldout, spend
from realruns import afterwards, run
from tests.test_heldout_guard import seal_problems


@pytest.fixture(autouse=True)
def the_sealed_set_stays_shut():
    yield
    assert not run._sealed_set_is_open.is_set(), "a test opened the sealed set"


def test_the_plan_is_three_passes_of_haiku_and_two_of_sonnet_on_every_incident() -> None:
    jobs = run.jobs()
    assert len(jobs) == 138 + 92 and len({j.id for j in jobs}) == 230
    assert {j.data["number"] for j in jobs if j.group == run.SONNET} == set(range(1, run.INCIDENTS + 1))


def test_the_mark_is_the_registered_one_and_only_two_limits_differ() -> None:
    registered = yaml.safe_load(heldout.THRESHOLDS.read_text(encoding="utf-8"))
    assert registered["h1_root_cause"]["min_top1_gain_c_over_b"] == run.MIN_GAIN
    changed = {k for k, v in vars(run.BUDGET).items() if v != vars(run.REGISTERED)[k]}
    assert changed == {"max_cost_usd", "deadline_seconds"}


def test_the_new_seal_holds_a_hash_and_a_count_and_is_not_the_old_one() -> None:
    new = json.loads(run.NEW_SEAL.read_text(encoding="utf-8"))
    old = json.loads((run.ROOT / "benchmarks/heldout.seal.json").read_text(encoding="utf-8"))
    assert seal_problems(new) == [] and new["sha256"] != old["sha256"]
    assert new["note"].startswith(f"{run.INCIDENTS} private incidents sealed")


def test_without_an_open_seal_only_public_dev_incidents_are_played() -> None:
    names = {i.scenario for i in run.items()}
    assert len(run.items()) == run.INCIDENTS and len(names) == 18


def test_the_later_reading_uses_the_first_tests_definitions() -> None:
    """On the public dev incidents, with the rules' own rows standing in for the two models' runs."""
    rules = afterwards.rules_rows()
    quiet = afterwards.silent(rules)
    assert quiet and quiet < set(rules)
    saved = [
        {"job": f"{name}:{n:02d}:1", "calls": [{"cost_microusd": 20_000}], "answer": {"score": row}}
        for name in ("haiku", "sonnet")
        for n, row in rules.items()
    ]
    text = afterwards.write(rules, saved)
    first = next(line for line in text.splitlines() if line.startswith("| right root cause first"))
    cells = [c.strip() for c in first.strip("|").split("|")][1:]
    assert len(set(cells)) == 1 and cells[0].startswith(f"{sum(r['top1'] for r in rules.values())}/{run.INCIDENTS} (")
    assert "| Sonnet 5.6 cost per such incident, mean | $0.0200 |" in text


def test_the_published_totals_name_no_incident() -> None:
    for name in ("report.md", "afterwards.md", "results.json"):
        text = (run.HERE / "results" / name).read_text(encoding="utf-8")
        assert "GR-" not in text and "sonnet:" not in text and "haiku:" not in text


def test_a_missing_private_set_stops_the_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    monkeypatch.setattr(run, "STORE", tmp_path)
    assert run.ready() and not run._sealed_set_is_open.is_set()


def test_the_app_itself_still_has_no_price_for_sonnet() -> None:
    client = SimpleNamespace(messages=None)
    assert run.provider(client, run.SONNET, "x").price == run.SONNET_PRICE
    assert run.SONNET not in spend.PRICES


def test_a_refusal_never_becomes_an_empty_reply() -> None:
    got = SimpleNamespace(stop_reason="refusal", content=[])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: got))
    with pytest.raises(run.Refused):
        run.no_refusals(client).messages.create()


def test_the_difference_counts_an_incident_once_however_often_it_ran() -> None:
    a = {1: 1.0, 2: 0.5, 3: 0.0, 4: 1.0}
    b = {1: 0.0, 2: 0.5, 3: 0.0, 4: 1.0, 5: 1.0}
    g = run.gain(a, b)
    assert g["incidents"] == 4 and g["gain"] == 0.25 and g["low"] <= 0.25 <= g["high"]
    assert run.gain({}, b)["incidents"] == 0


@pytest.mark.parametrize(
    ("said", "right", "wrong"), [("none", False, False), ("", False, False), ("dlq_replay", False, True)]
)
def test_only_a_proposed_recovery_can_be_a_wrong_one(said: str, right: bool, wrong: bool) -> None:
    assert run.wrong_recovery({"recovery_said": said, "recovery_right": right}) is wrong


def test_a_run_is_lost_only_when_the_server_error_ended_it() -> None:
    calls = [{"stop": "error 500"}, {"stop": "tool_use"}]
    assert not run.lost({"run": {"stop_reason": "diagnosis"}}, calls)
    assert run.lost({"run": {"stop_reason": "provider_unavailable"}}, calls)
    assert not run.lost({"run": {"stop_reason": "repeated_failures"}}, [{"stop": "refusal"}])
