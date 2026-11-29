"""`python -m app.investigate`, without a stack: a stored snapshot in, a labelled mock run out, and what it refuses.

The live path (a snapshot through the read-only logins, the run stored through the insert-only role) is proven on
the real stack in tests/test_investigate_real.py.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from app import investigate
from app.evidence import dev

ROOT = Path(__file__).resolve().parents[1]


def test_a_stored_snapshot_gives_a_run_labelled_as_the_mocks(tmp_path, capsys):
    out = tmp_path / "run.json"
    code = investigate.main(["--snapshot", str(dev.path("S05")), "--member", "GR-30201", "--out", str(out)], env={})
    assert code == 0 and "diagnosis: 2 steps, 8 tool calls" in capsys.readouterr().out
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["label"].startswith("mock provider") and "not a model" in report["label"]
    assert report["evidence"]["source"] == "stored snapshot" and report["evidence"]["items"] > 0
    assert report["stored"] == {"recorded": False} and report["spans_exported"] is False
    run = report["run"]
    assert (run["provider"], run["stop_reason"]) == ("mock", "diagnosis")
    assert run["answer"]["hypotheses"][0]["code"] == "poison_event" and run["usage"]["cost_usd"] == 0.0


def test_it_prints_the_run_when_no_file_is_asked_for(capsys):
    assert investigate.main(["--snapshot", str(dev.path("S16"))], env={}) == 0
    assert json.loads(capsys.readouterr().out)["run"]["stop_reason"] == "insufficient_evidence"


@pytest.mark.parametrize(
    ("arguments", "missing"),
    [
        (["--minutes", "5"], "INVESTIGATOR_DB_PASSWORD"),
        (["--snapshot", "SNAPSHOT", "--record"], "RECORDER_DB_PASSWORD"),
    ],
)
def test_a_missing_login_is_refused_by_name_and_nothing_runs(arguments, missing, capsys):
    arguments = [str(dev.path("S05")) if value == "SNAPSHOT" else value for value in arguments]
    assert investigate.main(arguments, env={}) == investigate.REFUSED
    said = capsys.readouterr()
    assert said.err.strip() == f"refused: {missing} is not set" and said.out == ""


def test_a_snapshot_that_is_not_there_is_refused(tmp_path, capsys):
    assert investigate.main(["--snapshot", str(tmp_path / "none.json")], env={}) == investigate.REFUSED
    assert capsys.readouterr().err.startswith("refused: the snapshot can't be read")


def test_a_live_provider_cannot_be_asked_for_yet_and_the_window_is_bounded():
    for arguments in (["--provider", "claude"], ["--minutes", "0"], ["--minutes", "5", "--snapshot", "x.json"]):
        with pytest.raises(SystemExit):
            investigate.main(arguments, env={})


def test_the_command_imports_nothing_that_can_post_replay_or_produce():
    """It reads evidence, runs the investigator, stores a record and exports spans. Nothing in its imports can
    change the pipeline: no producer, no ledger client, no scenario executor, no relay."""
    tree = ast.parse((ROOT / "app" / "investigate.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    ours = {name for name in imported if name.startswith("app")}
    assert ours == {
        "app.evidence.model",
        "app.evidence.snapshot",
        "app.evidence.store",
        "app.investigator",
        "app.investigator.observe",
        "app.records.store",
        "app.telemetry",
    }
    assert not {name for name in imported if name.startswith(("confluent_kafka", "httpx", "subprocess", "psycopg"))}
