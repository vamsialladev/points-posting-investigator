"""`python -m app.recovery`, offline: its arguments, exit codes and logins. The real path is in
tests/test_recovery_postgres.py (`test_the_command_line_runs_the_whole_path_as_the_two_logins`)."""

from __future__ import annotations

import json

import pytest

from app.db.roles import DESK, RECOVERY_PASSWORD_VARIABLES, REPLAYER
from app.evidence import dev
from app.investigator import loop, provider
from app.recovery import __main__ as cli
from app.recovery import store
from app.recovery.replayer import kill_switch_on
from tests.recovery_fakes import world

EVENT = "d1305c77-f4ee-5a86-9923-7564263eb75a"


@pytest.fixture
def wired(monkeypatch):
    snapshot = dev.load("S11")
    w = world(snapshot, loop.investigate(snapshot, loop.Question("Why?"), provider.MockProvider(), run_id="run-s11"))

    class Trail:
        def trail(self, run_id: str) -> list[dict]:
            return [vars(event) for event in w.records.trail if event.run_id == run_id]

        def unknown_requests(self) -> list[dict]:
            return [vars(event) for event in reversed(w.records.trail) if event.kind == "not_found"]

    monkeypatch.setattr(cli, "make_desk", lambda env: (w.desk, Trail()))
    monkeypatch.setattr(
        cli,
        "make_replayer",
        lambda env: w.replayer("cli", fault=None) if not kill_switch_on(env) else _killed(w),
    )
    return w


def _killed(w):
    w.kill[0] = True
    return w.replayer("cli")


def call(capsys, *argv: str, **env: str) -> tuple[int, dict]:
    status = cli.main(list(argv), env)
    return status, json.loads(capsys.readouterr().out)


def test_the_whole_path_from_the_command_line(wired, capsys):
    status, proposal = call(capsys, "propose", "--run", "run-s11", "--by", "ana")
    assert status == 0 and proposal["events"] == [EVENT] and proposal["root_cause"] == "correction_before_original"
    assert [credit["idempotency_key"].rsplit(":", 1)[1] for credit in proposal["ledger_state"]] == ["1"]
    where = ("--proposal", proposal["proposal_id"], "--version", "1")
    assert call(capsys, "approve", *where, "--by", " Ana") == (cli.REFUSED, {"refused": "self_approval"})
    status, approval = call(capsys, "approve", *where, "--by", "ben", "--ttl", "60")
    assert status == 0 and approval["binding_hash"] == proposal["binding_hash"]
    status, report = call(capsys, "execute", "--approval", approval["approval_id"])
    assert (status, report["reopened"], report["outcomes"]) == (0, 1, {EVENT: "reopened"})
    assert call(capsys, "execute", "--approval", approval["approval_id"]) == (
        cli.REFUSED,
        {"refused": "already_executed"},
    )
    status, trail = call(capsys, "trail", "--run", "run-s11")
    assert status == 0 and len(trail["trail"]) == 7


def test_refusals_and_unknown_references_have_their_own_exit_codes(wired, capsys):
    assert call(capsys, "propose", "--run", "nobody", "--by", "ana")[0] == cli.NOT_FOUND
    status, out = call(capsys, "propose", "--run", "run-s11", "--by", "ana", "--event", "not-proposed")
    assert (status, out) == (cli.REFUSED, {"refused": "outside_run_proposal", "events": 1})
    _, proposal = call(capsys, "propose", "--run", "run-s11", "--by", "ana", "--event", EVENT)
    where = ("--proposal", proposal["proposal_id"], "--version", "1")
    assert call(capsys, "reject", *where, "--by", "cy") == (0, {"rejected": proposal["proposal_id"], "version": 1})
    assert call(capsys, "approve", *where, "--by", "ben") == (cli.REFUSED, {"refused": "rejected"})
    assert call(capsys, "execute", "--approval", "nobody")[0] == cli.NOT_FOUND
    # Both unknown references were recorded, and the desk can list them: newest first, with who asked for what.
    status, out = call(capsys, "trail", "--not-found")
    assert status == 0 and [(row["actor"], row["run_id"], row["detail"]) for row in out["unknown_requests"]] == [
        ("cli", None, {"request": "execute", "asked": "approval", "id": "nobody"}),
        ("ana", None, {"request": "propose", "asked": "run", "id": "nobody"}),
    ]
    with pytest.raises(SystemExit):
        cli.main(["trail"], {})  # a run or --not-found
    with pytest.raises(SystemExit):
        cli.main(["approve", "--proposal", "p"], {})  # a version and a name are required
    with pytest.raises(SystemExit):
        cli.main(["replay-everything"], {})


@pytest.mark.parametrize(
    ("argv", "variable"),
    [
        (["propose", "--run", "r", "--by", "ana"], "DESK_RECORDS_DB_PASSWORD"),
        (["trail", "--run", "r"], "DESK_RECORDS_DB_PASSWORD"),
        (["trail", "--not-found"], "DESK_RECORDS_DB_PASSWORD"),
        (["execute", "--approval", "a"], "REPLAYER_RECORDS_DB_PASSWORD"),
    ],
)
def test_without_its_login_a_command_is_not_run_and_names_the_variable(argv, variable, capsys):
    status, out = call(capsys, *argv)
    assert status == cli.NOT_FOUND and out == {"not_run": f"{variable} is not set"}


@pytest.mark.parametrize("role", [DESK, REPLAYER])
def test_each_component_logs_in_as_its_own_role_with_its_own_password_in_each_database(role):
    mine = {base: RECOVERY_PASSWORD_VARIABLES[(role, base)] for base in store.DATABASES}
    other = DESK if role == REPLAYER else REPLAYER
    theirs = {RECOVERY_PASSWORD_VARIABLES[(other, base)]: "fake-other-login-pw" for base in store.DATABASES}
    with pytest.raises(ValueError, match=f"{mine['investigator']} is not set"):
        store.engines_from_env(theirs, role)  # the other component's logins are no use
    for absent in store.DATABASES:  # all three are needed: one missing login and nothing is opened
        partly = {variable: "fake-login-pw" for base, variable in mine.items() if base != absent}
        with pytest.raises(ValueError, match=f"^{mine[absent]} is not set$"):
            store.engines_from_env(partly, role)
    env = {variable: f"fake-login-pw-{base}" for base, variable in mine.items()} | {"DB_PREFIX": "test_"}
    engines = dict(zip(store.DATABASES, store.engines_from_env(env, role), strict=True))
    for base, engine in engines.items():
        assert (engine.url.username, engine.url.database) == (f"test_{base}_{role}", f"test_{base}")
        assert engine.url.password == f"fake-login-pw-{base}", "each role logs in with its own password"
        assert "fake-login-pw" not in str(engine.url) + repr(engine)
    assert store.DATABASES == ("investigator", "posting", "ledger")
