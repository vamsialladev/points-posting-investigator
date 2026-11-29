"""Role names, URLs and grant statements, offline. The real-database checks are in test_ledger_postgres.py."""

import pytest
from psycopg import sql

from app.db.bootstrap import conninfo, grant_statements
from app.db.migrate import TREES, alembic_config
from app.db.roles import EVIDENCE_DATABASES, PASSWORD_VARIABLES, RUNTIME_ROLES, Database, loopback, runtime_url
from app.ledger.schema import metadata as ledger_metadata
from app.pipeline.tables import metadata as posting_metadata


def test_names_and_prefixes():
    db = Database("ledger", "test_")
    assert (db.name, db.owner, db.runtime) == ("test_ledger", "test_ledger_owner", "test_ledger_app")
    assert db.password_variable == "LEDGER_DB_PASSWORD"
    assert Database("posting").name == "posting"


@pytest.mark.parametrize("prefix", ["Test_", "x;drop", "a-b", "a" * 17])
def test_a_prefix_cannot_inject_sql(prefix):
    with pytest.raises(ValueError):
        Database("ledger", prefix)


def test_unknown_databases_are_refused():
    with pytest.raises(ValueError):
        Database("everything")


def test_the_runtime_url_keeps_its_password_out_of_text():
    url = runtime_url(Database("ledger"), "fake-db-password", host="db", port=5433)
    assert (url.username, url.host, url.port, url.database) == ("ledger_app", "db", 5433, "ledger")
    assert url.query["connect_timeout"] == "10"
    assert url.password == "fake-db-password"
    assert "fake-db-password" not in str(url) and "fake-db-password" not in repr(url)


def test_conninfo_falls_back_to_local_defaults():
    url = runtime_url(Database("ledger"), "fake-db-password")
    info = conninfo(url, "other")
    assert (info["host"], info["port"], info["dbname"], info["user"]) == ("127.0.0.1", 5432, "other", "ledger_app")
    assert info["connect_timeout"] == 10  # a connection fails within 10 s; it never hangs


@pytest.mark.parametrize(("host", "expected"), [("localhost", "127.0.0.1"), (None, "127.0.0.1"), ("db", "db")])
def test_localhost_means_ipv4(host, expected):
    # Windows resolves localhost to ::1 first, and Docker Desktop accepted ::1 then never answered: the first
    # integration run hung for 10 minutes (verification log, M2).
    assert loopback(host) == expected


def grants(base: str, suffix: str) -> dict[str, str]:
    return next(role.grants for role in RUNTIME_ROLES[base] if role.suffix == suffix)


def test_every_table_has_listed_rights_and_nothing_else_is_granted():
    """A new table nobody may use is a mistake; a grant on a table that doesn't exist is a typo."""
    for base, metadata in (("ledger", ledger_metadata), ("posting", posting_metadata)):
        granted = {
            obj.split(" ", 1)[1] for role in RUNTIME_ROLES[base] for obj in role.grants if obj.startswith("TABLE ")
        }
        assert granted == set(metadata.tables), base


def test_the_ledger_runtime_role_can_never_update_or_delete():
    assert grants("ledger", "app")["TABLE credits"] == "SELECT, INSERT"


def test_the_posting_service_never_changes_an_outbox_row_and_the_relay_never_writes_one():
    assert grants("posting", "app")["TABLE outbox"] == "SELECT, INSERT"  # ADR-0014: marking is the relay's job
    relay = grants("posting", "relay")
    assert set(relay) == {"TABLE outbox"}  # no access to the posting table at all
    assert relay["TABLE outbox"].startswith("SELECT, UPDATE (") and "INSERT" not in relay["TABLE outbox"]
    for column in ("payload", "topic", "message_key", "headers", "trace_context", "created_at"):
        assert column not in relay["TABLE outbox"]


def test_every_runtime_role_has_its_own_password_variable():
    # The service roles each have their own; the three read-only investigator roles share one (the same process
    # uses all three, and none of them can write).
    assert PASSWORD_VARIABLES == (
        "LEDGER_DB_PASSWORD",
        "DESK_LEDGER_DB_PASSWORD",
        "REPLAYER_LEDGER_DB_PASSWORD",
        "INVESTIGATOR_DB_PASSWORD",
        "POSTING_DB_PASSWORD",
        "RELAY_DB_PASSWORD",
        "DESK_POSTING_DB_PASSWORD",
        "REPLAYER_POSTING_DB_PASSWORD",
        "OPS_DB_PASSWORD",
        "RECORDER_DB_PASSWORD",
        "DESK_RECORDS_DB_PASSWORD",
        "REPLAYER_RECORDS_DB_PASSWORD",
    )
    # The original rule, as it stood before Phase 5 (restored 2026-11-29 on the owner's instruction): every role
    # that isn't a read-only investigator role has a password variable no other role uses. That includes the desk
    # and the replayer, which are three roles each.
    service_roles = [r for roles in RUNTIME_ROLES.values() for r in roles if r.suffix != "investigator"]
    assert len({r.password_variable for r in service_roles}) == len(service_roles)
    assert Database("posting", "test_").role_name("relay") == "test_posting_relay"
    with pytest.raises(ValueError):
        Database("ledger").role_name("relay")


def test_grants_are_revoke_then_grant_for_each_object_and_role():
    statements = grant_statements(Database("posting", "test_"))
    rendered = [s.as_string(None) for s in statements]
    assert len(rendered) == 2 * sum(len(role.grants) for role in RUNTIME_ROLES["posting"])
    assert rendered[0] == 'REVOKE ALL ON TABLE "posting" FROM "test_posting_app"'
    assert rendered[1] == 'GRANT SELECT, INSERT ON TABLE "posting" TO "test_posting_app"'
    assert 'REVOKE ALL ON TABLE "outbox" FROM "test_posting_relay"' in rendered
    assert rendered[-2] == 'REVOKE ALL ON TABLE "skipped_event" FROM "test_posting_investigator"'
    assert rendered[-1] == 'GRANT SELECT ON TABLE "skipped_event" TO "test_posting_investigator"'
    assert all(isinstance(s, sql.Composed) for s in statements)


def test_every_investigator_role_can_only_select_and_never_the_raw_bytes_of_a_parked_event():
    """The read-only guarantee, as data: no investigator grant names anything but SELECT."""
    assert set(RUNTIME_ROLES) == {*EVIDENCE_DATABASES, "investigator"}
    for base in EVIDENCE_DATABASES:
        roles = RUNTIME_ROLES[base]
        (reader,) = [role for role in roles if role.suffix == "investigator"]
        assert reader.read_only and reader.password_variable == "INVESTIGATOR_DB_PASSWORD", base
        for target, privileges in reader.grants.items():
            assert target.startswith("TABLE "), f"{base}: no sequence, so no nextval: {target}"
            assert privileges.split(" (")[0] == "SELECT", f"{base}.{target}: {privileges}"
        # Read-only sessions besides the investigator's: only the two ledger readers added by ADR-0028.
        others = sorted(role.suffix for role in roles if role.read_only and role.suffix != "investigator")
        assert others == (["desk", "replayer"] if base == "ledger" else []), base
    parked = next(r for r in RUNTIME_ROLES["posting"] if r.suffix == "investigator").grants["TABLE parked_event"]
    assert "raw_value" not in parked and "raw_key" not in parked and "raw_headers" in parked
    assert set(RUNTIME_ROLES["ops"][-1].grants) == {
        f"TABLE {name}"
        for name in ("log_event", "change_event", "member_question", "alert_evaluation", "runbook_section")
    }


def test_the_records_database_has_one_role_that_can_only_insert_and_no_reader_for_the_investigator():
    """ADR-0026, as data: the role that stores runs can't read, change or delete one, and nothing reads them back."""
    (recorder,) = [role for role in RUNTIME_ROLES["investigator"] if role.suffix == "recorder"]
    assert [role.suffix for role in RUNTIME_ROLES["investigator"]] == ["recorder", "desk", "replayer"]
    assert not recorder.read_only
    assert recorder.password_variable == "RECORDER_DB_PASSWORD"
    assert recorder.grants == {
        "TABLE investigation_run": "INSERT",
        "TABLE tool_call": "INSERT",
        "SEQUENCE tool_call_id_seq": "USAGE",
    }
    assert Database("investigator", "test_").role_name("recorder") == "test_investigator_recorder"
    with pytest.raises(ValueError):
        Database("investigator").role_name("investigator")
    _, metadata = TREES["investigator"]
    assert set(metadata.tables) == {
        "investigation_run",
        "tool_call",
        "recovery_proposal",
        "recovery_approval",
        "replay_claim",
        "replay_outcome",
        "recovery_audit",
    }
    assert all(table.implicit_returning is False for table in metadata.tables.values()), "RETURNING needs SELECT"
    # Phase 5 added a reader of stored runs (the desk). Still nobody can write a run but the recorder, and no
    # role in this database can change or delete anything.
    for role in RUNTIME_ROLES["investigator"]:
        if role.suffix != "recorder":
            assert (
                role.grants.get("TABLE investigation_run", "SELECT") == "SELECT"
                and "TABLE tool_call" not in role.grants
            )
        for target, privileges in role.grants.items():
            assert set(privileges.split(", ")) <= {"SELECT", "INSERT", "USAGE"}, f"{role.suffix}: {target}"


def test_the_replayer_cannot_approve_and_the_desk_cannot_replay_as_data():
    """ADR-0027: the two recovery logins, as data. Each right is checked on real Postgres in
    tests/test_recovery_postgres.py."""
    desk, replayer = (grants("investigator", suffix) for suffix in ("desk", "replayer"))
    for table in ("recovery_proposal", "recovery_approval"):
        assert desk[f"TABLE {table}"] == "SELECT, INSERT" and replayer[f"TABLE {table}"] == "SELECT"
    for table in ("replay_claim", "replay_outcome"):
        assert desk[f"TABLE {table}"] == "SELECT" and replayer[f"TABLE {table}"] == "SELECT, INSERT"
    assert "TABLE investigation_run" not in replayer
    # In the pipeline's database each holds exactly one function and no table, sequence or other right.
    assert grants("posting", "desk") == {"FUNCTION replay_fingerprint(text[])": "EXECUTE"}
    assert grants("posting", "replayer") == {"FUNCTION replay_reopen(text[], text[])": "EXECUTE"}
    assert not {"desk", "replayer"} & {role.suffix for role in RUNTIME_ROLES["ops"]}
    # ADR-0028: in the ledger's database each reads four columns of the credits and can do nothing else. Neither
    # can read the member, and both sessions are read-only.
    for suffix in ("desk", "replayer"):
        assert grants("ledger", suffix) == {"TABLE credits": "SELECT (entry_id, idempotency_key, stay_id, points)"}
        (role,) = [role for role in RUNTIME_ROLES["ledger"] if role.suffix == suffix]
        assert role.read_only
    assert [role.suffix for role in RUNTIME_ROLES["ledger"]] == ["app", "desk", "replayer", "investigator"]


def test_the_desk_and_the_replayer_are_three_roles_each_and_every_one_has_its_own_password_variable():
    from app import preflight
    from app.db.roles import RECOVERY_PASSWORD_VARIABLES

    assert sorted(RECOVERY_PASSWORD_VARIABLES) == sorted(
        (component, base) for component in ("desk", "replayer") for base in ("investigator", "posting", "ledger")
    )
    assert len(set(RECOVERY_PASSWORD_VARIABLES.values())) == 6
    for (component, base), variable in RECOVERY_PASSWORD_VARIABLES.items():
        (role,) = [role for role in RUNTIME_ROLES[base] if role.suffix == component]
        assert role.password_variable == variable and variable.startswith(component.upper() + "_")
    assert tuple(RECOVERY_PASSWORD_VARIABLES.values()) == preflight._RECOVERY_LOGINS
    # The two shared variables of Phase 5 are gone from everything that is committed and read by a program.
    root = TREES["ledger"][0].parents[1]
    for name in (".env.example", "docker-compose.yml", "scripts/new_env.ps1", ".github/workflows/ci.yml",
                 ".github/workflows/scenario-batch.yml"):  # fmt: skip
        content = (root / name).read_text(encoding="utf-8")
        assert "DESK_DB_PASSWORD" not in content and "REPLAYER_DB_PASSWORD" not in content, name
        for variable in RECOVERY_PASSWORD_VARIABLES.values():
            assert variable in content, f"{name}: {variable}"
    rendered = [s.as_string(None) for s in grant_statements(Database("posting", "test_"))]
    assert 'GRANT EXECUTE ON FUNCTION "replay_reopen"(text[], text[]) TO "test_posting_replayer"' in rendered
    assert 'REVOKE ALL ON FUNCTION "replay_fingerprint"(text[]) FROM "test_posting_desk"' in rendered


@pytest.mark.parametrize("name", ["replay_reopen(text); DROP TABLE posting", "x(int)", "Reopen(text)", "f()"])
def test_a_function_grant_must_have_the_exact_shape(name, monkeypatch):
    from app.db import roles

    broken = roles.RuntimeRole("replayer", "REPLAYER_DB_PASSWORD", {f"FUNCTION {name}": "EXECUTE"})
    monkeypatch.setitem(roles.RUNTIME_ROLES, "posting", (broken,))
    with pytest.raises(ValueError, match="not a function signature"):
        grant_statements(Database("posting"))


def test_each_database_has_a_migration_tree_matching_its_tables():
    assert set(TREES) == set(RUNTIME_ROLES)
    for base, (location, _) in TREES.items():
        assert (location / "env.py").exists() and list((location / "versions").glob("*.py")), base


def test_alembic_runs_as_the_owner_with_the_url_as_an_object():
    url = runtime_url(Database("ledger"), "fake-db-password")
    config = alembic_config(url, Database("ledger", "test_"))
    assert config.attributes["role"] == "test_ledger_owner"
    assert config.attributes["url"].database == "test_ledger"
    assert config.get_main_option("sqlalchemy.url") is None  # no password in an ini option
