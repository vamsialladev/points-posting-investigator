"""Human-approved replay from the command line (RFC-0002 Phase 5; real sign-in and the web screen are M8).

    python -m app.recovery propose --run RUN_ID --by ana [--event EVENT_ID ...] [--proposal PROPOSAL_ID]
    python -m app.recovery approve --proposal PROPOSAL_ID --version 1 --by ben [--ttl 900]
    python -m app.recovery reject  --proposal PROPOSAL_ID --version 1 --by ben
    python -m app.recovery execute --approval APPROVAL_ID [--resume]
    python -m app.recovery trail   --run RUN_ID | --not-found

`propose`, `approve`, `reject` and `trail` log in as the desk; `execute` logs in as the replayer. Each logs in
to three databases as three roles, each with its own password. `trail --not-found` lists the requests that named
a run, proposal or approval that isn't stored. `--by` is a
local name that nothing authenticates yet: until M8 the two-person rule separates names, not signed-in people.
A refusal prints its code and exits 2. Nothing here calls a model.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from collections.abc import Mapping

from app.db.roles import DESK, REPLAYER
from app.recovery import store
from app.recovery.desk import Desk
from app.recovery.policy import DEFAULT_TTL_SECONDS, NotFound, Refusal
from app.recovery.replayer import Replayer, kill_switch_on

REFUSED, NOT_FOUND = 2, 3


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.recovery", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    propose = commands.add_parser("propose")
    propose.add_argument("--run", required=True)
    propose.add_argument("--by", required=True)
    propose.add_argument("--event", action="append")
    propose.add_argument("--proposal")
    for name in ("approve", "reject"):
        decide = commands.add_parser(name)
        decide.add_argument("--proposal", required=True)
        decide.add_argument("--version", type=int, required=True)
        decide.add_argument("--by", required=True)
        if name == "approve":
            decide.add_argument("--ttl", type=float, default=DEFAULT_TTL_SECONDS)
    execute = commands.add_parser("execute")
    execute.add_argument("--approval", required=True)
    execute.add_argument("--resume", action="store_true")
    trail = commands.add_parser("trail")
    which = trail.add_mutually_exclusive_group(required=True)
    which.add_argument("--run")
    which.add_argument("--not-found", action="store_true")
    return parser


def make_desk(env: Mapping[str, str]) -> tuple[Desk, store.DeskRecords]:
    records, posting, ledger = store.engines_from_env(env, DESK)
    desk_records = store.DeskRecords(records)
    return Desk(desk_records, store.DeskPipeline(posting), store.LedgerReader(ledger)), desk_records


def make_replayer(env: Mapping[str, str]) -> Replayer:
    records, posting, ledger = store.engines_from_env(env, REPLAYER)
    executor = env.get("REPLAYER_ID") or socket.gethostname()[:64]
    return Replayer(
        store.ReplayRecords(records),
        store.ReplayPipeline(posting),
        store.LedgerReader(ledger),
        executor,
        kill_switch=lambda: kill_switch_on(env),
    )


def run(args: argparse.Namespace, env: Mapping[str, str]) -> dict[str, object]:
    if args.command == "execute":
        report = make_replayer(env).execute(args.approval, resume=args.resume)
        return {"approval_id": report.approval_id, "reopened": report.reopened, "outcomes": report.outcomes}
    desk, records = make_desk(env)
    if args.command == "propose":
        proposal = desk.propose(args.run, args.by, tuple(args.event) if args.event else None, args.proposal)
        return {
            "proposal_id": proposal.proposal_id,
            "version": proposal.version,
            "root_cause": proposal.root_cause,
            "events": list(proposal.event_ids),
            "binding_hash": proposal.binding_hash,
            "ledger_state": list(proposal.ledger_state),  # the credits the ledger holds for these stays now
        }
    if args.command == "approve":
        approval = desk.approve(args.proposal, args.version, args.by, args.ttl)
        return {"approval_id": approval.approval_id, "binding_hash": approval.binding_hash}
    if args.command == "reject":
        desk.reject(args.proposal, args.version, args.by)
        return {"rejected": args.proposal, "version": args.version}
    if args.not_found:
        return {"unknown_requests": records.unknown_requests()}
    return {"run_id": args.run, "trail": records.trail(args.run)}


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if env is None:
        from dotenv import load_dotenv

        load_dotenv(override=False)  # values stay in this process; nothing is printed
        env = os.environ
    try:
        print(json.dumps(run(args, env), indent=2, sort_keys=True, default=str))
    except Refusal as refusal:
        print(json.dumps({"refused": refusal.code, **refusal.detail}, sort_keys=True))
        return REFUSED
    except NotFound as missing:
        print(json.dumps({"not_found": str(missing)}))
        return NOT_FOUND
    except ValueError as problem:  # a missing login: named, never a value
        print(json.dumps({"not_run": str(problem)}))
        return NOT_FOUND
    return 0


if __name__ == "__main__":
    sys.exit(main())
