"""Money for a live run: the price, the hard cap, and a stored ledger of every call.

**The cap is checked before every call.** Before a request is sent, its worst case is reserved in the ledger:
every byte of the request counted as one input token (a token is never shorter than a byte) plus the whole output
limit. If the money already counted plus that reserve would pass the cap, the call is not made: `CapReached`. After
the call the reserve is replaced by what the API says was used. So the total can't pass the cap, even if every
call hit its worst case.

**The ledger is a file, one JSON line per event, appended and flushed before the call is sent.** It is read again
at the start of every process, so the cap covers the whole of Phase 7, not one process. A reserve with no
settlement (a crash mid-call) stays counted at its full reserve. A call that failed is also counted at its full
reserve: a timed-out request may have been billed, and guessing low is the wrong direction.

**The cap can't be raised here.** `OWNER_CAP_USD` is what the owner approved for Phase 7 (RFC-0002). A ledger
refuses a higher number. Raising it is the owner's decision and a code change in a reviewed PR.

Prices are data with a source and a date, not knowledge: the runner prints them and stores them with every result.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.investigator.provider import ProviderUnavailable

OWNER_CAP_USD = 3.00  # RFC-0002, Phase 7: one live run, cap $3. Approved by the owner on 2026-11-27.
PER_MILLION = 1_000_000
REQUEST_OVERHEAD_TOKENS = 2_000  # the API's own tool-use system prompt (286 on the price page) and message framing
LIVE, DRY_RUN = "live", "dry-run"


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. Two rate cards, chosen by the prompt's length."""

    model: str
    input_usd: float
    output_usd: float
    long_prompt_over_tokens: int
    long_input_usd: float
    long_output_usd: float
    cache_read_multiplier: float
    cache_write_multiplier: float  # the dearer of the two cache-write rates; this run asks for no caching
    source: str
    read_on: str

    def rates(self, prompt_tokens: int) -> tuple[float, float]:
        if prompt_tokens > self.long_prompt_over_tokens:
            return self.long_input_usd, self.long_output_usd
        return self.input_usd, self.output_usd

    def cost(self, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
        """What a call cost, from the token counts the API returned."""
        into, out = self.rates(input_tokens + cache_read + cache_write)
        weighted = input_tokens + cache_read * self.cache_read_multiplier + cache_write * self.cache_write_multiplier
        return (weighted * into + output_tokens * out) / PER_MILLION

    def worst_case(self, request_bytes: int, max_output_tokens: int) -> float:
        """The most a request of this size can cost: one token per byte, plus the whole output limit.

        Cache writes cost more than plain input and are not covered, because they can't happen: no request asks
        for caching (`tests/test_live_provider.py::test_what_the_model_is_sent` pins the request's fields)."""
        prompt = request_bytes + REQUEST_OVERHEAD_TOKENS
        into, out = self.rates(prompt)
        return (prompt * into + max_output_tokens * out) / PER_MILLION


PRICES = {
    "claude-haiku-5-5": Price(
        model="claude-haiku-5-5",
        input_usd=0.10,
        output_usd=0.50,
        long_prompt_over_tokens=100_000,
        long_input_usd=0.50,
        long_output_usd=2.50,
        cache_read_multiplier=0.1,
        cache_write_multiplier=2.0,
        source="https://platform.claude.com/docs/en/about-claude/pricing",
        read_on="2026-11-29",
    )
}


class CapReached(ProviderUnavailable):
    """The next call's worst case would pass the cap, so it was not made. The run ends; so does the whole batch."""


class LedgerProblem(ValueError):
    """The ledger file can't be trusted (unreadable line, wrong label, a cap above the owner's)."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Ledger:
    """Every call, reserved before it is sent and settled after. Append-only."""

    def __init__(self, path: Path, cap_usd: float, label: str, *, clock: Any = _now) -> None:
        if label not in (LIVE, DRY_RUN):
            raise LedgerProblem(f"unknown ledger label {label!r}")
        if not 0 < cap_usd <= OWNER_CAP_USD:
            raise LedgerProblem(
                f"the cap must be above 0 and at most the owner's ${OWNER_CAP_USD:.2f}; ${cap_usd:.2f} was asked for"
            )
        self.path, self.cap_usd, self.label, self._clock = path, cap_usd, label, clock
        self.records: list[dict[str, Any]] = []
        self.cap_was_reached = False
        if path.exists():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    kind, record_label = record["kind"], record["label"]
                except (ValueError, KeyError, TypeError) as error:
                    raise LedgerProblem(f"{path.name} line {number} can't be read") from error
                if record_label != label:
                    raise LedgerProblem(f"{path.name} line {number} is a {record_label!r} record, not {label!r}")
                if kind not in ("reserved", "settled", "refused"):
                    raise LedgerProblem(f"{path.name} line {number} has an unknown kind")
                self.records.append(record)

    # ---------- reading ----------

    def counted(self) -> dict[int, float]:
        """call number -> dollars counted for it: the settled cost, or the full reserve while it has none."""
        money: dict[int, float] = {}
        for record in self.records:
            if record["kind"] == "reserved":
                money[record["call"]] = float(record["reserved_usd"])
            elif record["kind"] == "settled":
                money[record["call"]] = float(record["counted_usd"])
        return money

    def spent_usd(self) -> float:
        return sum(self.counted().values())

    def remaining_usd(self) -> float:
        return self.cap_usd - self.spent_usd()

    def calls(self) -> int:
        return len(self.counted())

    # ---------- writing ----------

    def _append(self, record: dict[str, Any]) -> None:
        record = {"at": self._clock(), "label": self.label, "cap_usd": self.cap_usd, **record}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.records.append(record)

    def reserve(self, *, run_id: str, step: int, model: str, reserved_usd: float, request_bytes: int) -> int:
        """Reserve a call's worst case, or refuse it. The refusal is stored too."""
        spent = self.spent_usd()
        base = {"run_id": run_id, "step": step, "model": model, "request_bytes": request_bytes}
        if spent + reserved_usd > self.cap_usd:
            self.cap_was_reached = True
            self._append(
                {
                    "kind": "refused",
                    **base,
                    "reserved_usd": round(reserved_usd, 6),
                    "spent_usd_before": round(spent, 6),
                    "reason": "the call's worst case would pass the cap; it was not made",
                }
            )
            raise CapReached(
                f"cap ${self.cap_usd:.2f}: ${spent:.4f} counted, the next call could cost ${reserved_usd:.4f}"
            )
        call = self.calls() + 1
        self._append(
            {
                "kind": "reserved",
                "call": call,
                **base,
                "reserved_usd": round(reserved_usd, 6),
                "spent_usd_before": round(spent, 6),
            }
        )
        return call

    def settle(self, call: int, *, status: str, usage: dict[str, int] | None = None, cost_usd: float | None = None,
               detail: dict[str, Any] | None = None) -> float:  # fmt: skip
        """Replace a reserve with what the call cost. A failed call keeps its full reserve. Returns what counts."""
        reserved = next(r for r in self.records if r["kind"] == "reserved" and r["call"] == call)
        counted = float(reserved["reserved_usd"]) if status != "ok" or cost_usd is None else cost_usd
        self._append(
            {
                "kind": "settled",
                "call": call,
                "run_id": reserved["run_id"],
                "step": reserved["step"],
                "status": status,
                "usage": usage or {},
                "cost_usd": None if cost_usd is None else round(cost_usd, 8),
                "counted_usd": round(counted, 8),
                "spent_usd_after": round(self.spent_usd() - float(reserved["reserved_usd"]) + counted, 6),
                **(detail or {}),
            }
        )
        return counted

    def summary(self) -> dict[str, Any]:
        settled = [r for r in self.records if r["kind"] == "settled"]
        return {
            "label": self.label,
            "cap_usd": self.cap_usd,
            "calls": self.calls(),
            "calls_ok": sum(r["status"] == "ok" for r in settled),
            "calls_failed_counted_at_their_reserve": sum(r["status"] != "ok" for r in settled),
            "calls_never_settled_counted_at_their_reserve": self.calls() - len(settled),
            "calls_refused_by_the_cap": sum(r["kind"] == "refused" for r in self.records),
            "counted_usd": round(self.spent_usd(), 6),
            "remaining_usd": round(self.remaining_usd(), 6),
        }


def price_for(model: str) -> Price:
    if model not in PRICES:
        raise LedgerProblem(f"no price is recorded for model {model!r}; a run can't be capped without one")
    return PRICES[model]


def price_json(price: Price) -> dict[str, Any]:
    return asdict(price)
