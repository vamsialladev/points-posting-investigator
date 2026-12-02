"""Private variants of a scenario for the Milestone 9 dataset (ADR-0025, option 3). Pure code, no I/O.

A dev incident is fully public: `plans.plan(scenario, run)` gives its members, stays and event IDs, and the
member number even says which scenario it is (the block's slot is the scenario's index). That is fine for dev and
would leak the answer for held-out. So a non-dev incident is built with a `Variant` made from a **private salt**:

- **Its block is moved.** The slots of the private runs (2 to 10) are shuffled by a keyed hash, so a member or
  stay number no longer says which scenario, or which run, it came from. The shuffle is a bijection on those
  slots: two private incidents never share a block, and no private incident lands on a public run's block.
- **Its event IDs are keyed.** Without the salt they can't be computed from the code.
- **Its timing and background differ** (protocol section 3: "a variant changes the seed, the timing, and the
  background noise"). The trigger's send rates are scaled by `rate_factor`, and `noise_events` ordinary events
  from the same block are sent and posted first. They post normally, so they change no ground-truth code and no
  affected member.

Runs 0, 1, 11 and 12 have been public (CI artifacts) and are never given a variant. The salt never leaves the
private store; `Variant` keeps only a key derived from it and never shows it in its repr.

Simulated system, synthetic data.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field
from functools import lru_cache

PUBLIC_RUNS = (0, 1, 11, 12)  # ADR-0025: they have been public, so never held-out or validation
PRIVATE_RUNS = tuple(run for run in range(13) if run not in PUBLIC_RUNS)  # plans.MAX_RUN is 12; a test checks
NOISE_FIRST_STAY = 70  # the block's stays 70 to 79: no scenario's trigger uses them (a test checks)
NOISE_FIRST_MEMBER = 45  # the block's members 45 to 49
NOISE_MEMBERS = 5
NOISE_MOST = 10
NOISE_RATE = 10.0
MIN_SALT_BYTES = 16


@dataclass(frozen=True)
class Variant:
    """How one private incident differs from the public plan of the same (scenario, run)."""

    key: bytes = field(repr=False)
    rate_factor: float = 1.0
    noise_events: int = 0

    def __post_init__(self) -> None:
        if len(self.key) < MIN_SALT_BYTES:
            raise ValueError(f"a variant key needs at least {MIN_SALT_BYTES} bytes")
        if not 0.25 <= self.rate_factor <= 4.0:
            raise ValueError("rate_factor must be between 0.25 and 4")
        if not 0 <= self.noise_events <= NOISE_MOST:
            raise ValueError(f"noise_events must be between 0 and {NOISE_MOST}")


def key_from_salt(salt: str) -> bytes:
    """The key every variant of one dataset shares. The salt is hex from the private store."""
    raw = bytes.fromhex(salt.strip())
    if len(raw) < MIN_SALT_BYTES:
        raise ValueError(f"the salt must be at least {MIN_SALT_BYTES} bytes of hex")
    return hmac.new(raw, b"points-posting-dataset-v1", hashlib.sha256).digest()


def keyed(key: bytes, text: str) -> str:
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).hexdigest()


def event_tag(key: bytes) -> str:
    """Goes into every event ID of a private incident, so the IDs can't be computed without the salt."""
    return keyed(key, "event")[:16]


@lru_cache(maxsize=8)
def _shuffle(key: bytes, slots: tuple[int, ...]) -> dict[int, int]:
    ranked = sorted(slots, key=lambda slot: keyed(key, f"slot:{slot}"))
    return dict(zip(slots, ranked, strict=True))


def moved_slot(key: bytes, slot: int, scenarios: int) -> int:
    """Where a private run's block goes. A bijection on the private runs' slots."""
    private = tuple(run * scenarios + index for run in PRIVATE_RUNS for index in range(scenarios))
    if slot not in private:
        raise ValueError(f"slot {slot} belongs to a public run: a variant needs a private run {PRIVATE_RUNS}")
    return _shuffle(key, private)[slot]


def incident_id(key: bytes, scenario: str, run: int, pair: str | None) -> str:
    """An opaque name for a private incident. It says nothing about the scenario without the salt."""
    return "I" + keyed(key, f"incident:{scenario}:{pair or ''}:{run}")[:10]
