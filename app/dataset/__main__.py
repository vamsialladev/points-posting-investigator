"""The Milestone 9 dataset in its private store. No command here calls a model.

    python -m app.dataset write    --store ..\\points-posting-heldout     # incidents.json and manifests, from the salt
    python -m app.dataset generate --store DIR --shard 1/3              # on a real stack (private Actions)
    python -m app.dataset check    --store DIR                          # every snapshot against its manifest
    python -m app.dataset leakscan --store DIR                          # nothing private in this repo's tracked files
    python -m app.dataset seal     --store DIR [--write]                # the hash for benchmarks/heldout.seal.json

Exit codes: 0 = done or clean, 1 = a problem was found, 2 = refused, 3 = NOT RUN (nothing was checked). Output names
incidents by opaque id and counts only. Simulated system, synthetic data.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from app.dataset import store

OK, PROBLEM, REFUSED, NOT_RUN = 0, 1, 2, 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The Milestone 9 dataset's private store (synthetic data)")
    parser.add_argument("command", choices=("write", "generate", "check", "leakscan", "seal"))
    parser.add_argument("--store", type=Path, required=True, help="the private store, outside this repository")
    parser.add_argument("--shard", default="1/1", help="generate only: this shard of the private incidents, e.g. 2/3")
    parser.add_argument("--write", action="store_true", help="seal only: write benchmarks/heldout.seal.json")
    args = parser.parse_args(argv)
    try:
        folder = store.outside_this_repo(args.store)
        if args.command == "write":
            print(json.dumps(store.write(folder)))
            return OK
        if args.command == "generate":
            from app.dataset import generate

            number, of = (int(part) for part in args.shard.split("/"))
            outcome = generate.generate(folder, number, of, os.environ)
            print(json.dumps({name: len(ids) for name, ids in outcome.items()}))
            for incident_id in outcome["failed"]:
                print(f"FAILED {incident_id}")
            return PROBLEM if outcome["failed"] else OK
        if args.command == "check":
            checked, problems = store.check(folder)
            for name, found in problems.items():
                for problem in found:
                    print(f"MISMATCH {name}: {problem}")
            print(f"{checked} snapshot(s) checked against their manifests; {len(problems)} with a problem")
            if not checked and not problems:
                return NOT_RUN
            return PROBLEM if problems else OK
        if args.command == "leakscan":
            scanned, leaks = store.leakscan(folder, store.ROOT)
            for name, hits in leaks.items():
                print(f"LEAK {name}: {', '.join(hits)}")
            print(f"{scanned} tracked file(s) scanned; {len(leaks)} hold something private")
            if not scanned:
                return NOT_RUN
            return PROBLEM if leaks else OK
        sealed = store.seal(folder)
        text = json.dumps(sealed, indent=2) + "\n"
        if args.write:
            store.SEAL.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {store.SEAL.relative_to(store.ROOT).as_posix()}")
        print(text, end="")
        return OK
    except (store.StoreError, ValueError, OSError) as error:
        print(f"refused: {type(error).__name__}: {error}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main())
