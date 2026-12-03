"""Write or check `benchmarks/freeze.lock.json`: the investigator as it will meet the held-out split (M9).

    uv run python scripts/freeze_lock.py --write     # once, in its own commit, before any held-out run
    uv run python scripts/freeze_lock.py             # check only; exit 1 on a difference

The owner asked for everything to be frozen before any held-out run (2026-12-01). The lock holds two kinds of hash:

- `files`: the SHA-256 of every file that decides what the model is sent or how its answer is scored. Line endings
  are normalised to LF, so Windows and Linux checkouts agree.
- `sent`: the SHA-256 of what is built from those files and sent to the API: the system prompt, the answer tool, the
  read tools' schemas and the request settings. A library upgrade that changes a generated schema breaks the lock
  even when no file in this repo changed.

`tests/test_freeze.py` checks the same hashes, and that the lock was committed before any held-out result.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOCK = "benchmarks/freeze.lock.json"
FROZEN = (
    # What the model is sent.
    "app/investigator/prompt.py",
    "app/investigator/schema.py",
    "app/investigator/tools.py",
    "app/investigator/loop.py",
    "app/investigator/verify.py",
    "app/evaluation/live_provider.py",
    "benchmarks/live-run-settings.yaml",
    # How the answer is scored.
    "app/evaluation/live_dev.py",
    "app/evaluation/mock_dev.py",
    "app/evaluation/claims.py",
    "app/evaluation/injection.py",
    "app/scenarios/composition.py",
    "app/evaluation/heldout.py",  # M9's runner and scorer (added 2026-12-02, before any held-out run)
    # Arm B, which H1 and H2 compare against (added 2026-12-02, before any held-out run).
    "app/arms/rules.py",
    # The registered rules the scores are held against.
    "benchmarks/thresholds.yaml",
    "benchmarks/preregistration.lock.json",
    "docs/preregistration-amendments.md",
)


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def digest_json(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def files(root: Path = ROOT) -> dict[str, str]:
    return {name: digest_bytes((root / name).read_bytes()) for name in FROZEN}


def sent() -> dict[str, str]:
    """What the live provider builds and sends, hashed as JSON."""
    from app.evaluation import live_provider
    from app.investigator import prompt, tools

    settings = {
        "message_format_version": live_provider.MESSAGE_FORMAT_VERSION,
        "max_output_tokens": live_provider.MAX_OUTPUT_TOKENS,
        "thinking": live_provider.THINKING,
        "effort": live_provider.EFFORT,
        "max_calls_per_turn": live_provider.MAX_CALLS_PER_TURN,
        "first_message": live_provider.FIRST_MESSAGE,
    }
    return {
        "system_prompt": digest_json({"version": prompt.PROMPT_VERSION, "text": prompt.SYSTEM}),
        "answer_tool": digest_json(live_provider.answer_tool()),
        "read_tools": digest_json([tool.schema() for tool in tools.TOOLS.values()]),
        "request_settings": digest_json(settings),
    }


def current(root: Path = ROOT) -> dict[str, dict[str, str]]:
    return {"files": files(root), "sent": sent()}


def differences(locked: dict[str, dict[str, str]], now: dict[str, dict[str, str]]) -> list[str]:
    found = []
    for kind in ("files", "sent"):
        before, after = locked.get(kind, {}), now.get(kind, {})
        found += [f"{kind}: {name}" for name in sorted(set(before) | set(after)) if before.get(name) != after.get(name)]
    return found


def main(argv: list[str]) -> int:
    now = current()
    lock = ROOT / LOCK
    if "--write" in argv:
        lock.write_text(json.dumps(now, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {LOCK} ({len(now['files'])} files, {len(now['sent'])} sent definitions)")
        return 0
    if not lock.is_file():
        print(f"{LOCK} is missing")
        return 1
    changed = differences(json.loads(lock.read_text(encoding="utf-8")), now)
    for name in changed:
        print(f"differs from the freeze: {name}")
    print("freeze matches" if not changed else f"{len(changed)} item(s) differ")
    return 1 if changed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
