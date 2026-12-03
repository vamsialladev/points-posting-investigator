"""Generate the private incidents' evidence on a real stack (Milestone 9). Runs in the private repository's Actions.

For each private incident of this shard, one at a time: wait for the stack to settle, open the evidence window,
trigger the incident's plan (with its variant), take a read-only snapshot through the investigator's logins, and
reset. A reset always runs, even after a failed trigger. The snapshot is written as `snapshots/<id>.json` in the
store, named by the opaque id only. An incident whose snapshot already exists is skipped, so a re-run of the
workflow only fills what is missing (after a mismatching snapshot was moved away).

It needs the same settings as the scenario batch (DATABASE_URL, KAFKA_BOOTSTRAP_SERVERS, SCHEMA_REGISTRY_URL,
LEDGER_API_URL, LEDGER_API_TOKEN, INVESTIGATOR_DB_PASSWORD, KAFKA_INVESTIGATOR_PASSWORD) and, like every trigger,
refuses an address that isn't this machine. It prints opaque ids and step timings, never a scenario name.

Simulated system, synthetic data.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.dataset import build, store
from app.scenarios import run
from app.scenarios.executor import Executor

SETTLE_SECONDS = 5.0  # tests/scenario_helpers.py SETTLE_SECONDS: the scenario before can still be finishing


def shard(listed: list[build.Incident], number: int, of: int) -> list[build.Incident]:
    """Shard `number` (from 1) of `of`: every `of`-th private incident, by id."""
    if not 1 <= number <= of:
        raise ValueError("the shard must be between 1 and the number of shards")
    ordered = sorted(store.private(listed), key=lambda incident: incident.id)
    return ordered[number - 1 :: of]


def readers(env: Mapping[str, str]) -> tuple[Any, Any]:
    """(EvidenceStore, TopicReader) as the read-only roles and the `investigator` Kafka login."""
    from sqlalchemy.engine import make_url

    from app.evidence.snapshot import reader_from_env
    from app.evidence.store import EvidenceStore, engines_from_env

    admin = make_url(env["DATABASE_URL"])
    settings = {
        "INVESTIGATOR_DB_PASSWORD": env["INVESTIGATOR_DB_PASSWORD"],
        "KAFKA_INVESTIGATOR_PASSWORD": env["KAFKA_INVESTIGATOR_PASSWORD"],
        "POSTGRES_HOST": admin.host or "127.0.0.1",
        "POSTGRES_PORT": str(admin.port or 5432),
        "KAFKA_BOOTSTRAP_SERVERS": env["KAFKA_BOOTSTRAP_SERVERS"],
        "SCHEMA_REGISTRY_URL": env["SCHEMA_REGISTRY_URL"],
    }
    return EvidenceStore(engines_from_env(settings)), reader_from_env(settings)


def started(sleep: Callable[[float], None] = time.sleep) -> datetime:
    """The window opens after a settle wait, cut to the whole second (tests/scenario_helpers.py `started`)."""
    sleep(SETTLE_SECONDS)
    return datetime.now(UTC).replace(microsecond=0)


def generate(
    folder: Path,
    number: int,
    of: int,
    env: Mapping[str, str],
    *,
    effects: Any = None,
    evidence: tuple[Any, Any] | None = None,
    say: Callable[[str], None] = print,
) -> dict[str, list[str]]:
    from app.evidence.snapshot import collect

    salt_key = store.key(folder)
    mine = shard(store.incidents(folder), number, of)
    effects = effects if effects is not None else run.stack_effects(env)
    evidence_store, reader = evidence if evidence is not None else readers(env)
    out = folder / "snapshots"
    out.mkdir(exist_ok=True)
    phases = folder / "phases"
    outcome: dict[str, list[str]] = {"written": [], "skipped": [], "failed": []}
    for incident in mine:
        path = out / f"{incident.id}.json"
        if path.exists():
            outcome["skipped"].append(incident.id)
            continue
        variant = incident.variant(salt_key)
        common: dict[str, Any] = {
            "directory": phases,
            "say": say,
            "executor": Executor(effects, poll_seconds=0.5),
            "variant": variant,
            "name": incident.id,
        }
        since = started()
        ok = False
        try:
            ok = run.execute("trigger", incident.scenario, incident.run, incident.pair, effects, **common)
            if ok:
                snapshot = collect(evidence_store, reader, since)
                text = json.dumps({"scenario_run": incident.id, **snapshot.to_json()}, indent=2, default=str)
                path.write_text(text + "\n", encoding="utf-8", newline="\n")
        finally:
            reset_ok = run.execute("reset", incident.scenario, incident.run, incident.pair, effects, **common)
        (outcome["written"] if ok and reset_ok else outcome["failed"]).append(incident.id)
        if ok and not reset_ok:
            path.unlink(missing_ok=True)  # a stack that didn't reset can't be trusted for the next incident
            say(f"{incident.id}: the reset failed; stopping this shard")
            break
    return outcome
