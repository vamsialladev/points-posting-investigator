"""A larger model on new incidents: Claude Sonnet 5.6 and Claude Haiku 5.5 against the rules.

Milestone 9 found the investigator, on the smallest model, about level with the rules on root causes. The open question
was whether a larger model changes that. This run asks it on 46 incidents nobody has scored: a new set with its own
salt, generated on the real stack and sealed in a private repository before this file was finished.

Nothing the freeze covers changes: the prompt, the tools, the loop, the verifier, the provider's messages and settings,
the rules and the marks are Milestone 9's. This file only plays incidents and counts.

- Haiku: 3 passes, 138 runs. Sonnet: 2 passes, 92 runs. The rules: once, they always answer the same.
- Limits per run: Milestone 9's, except two. A run may cost $0.60 and take 300 seconds, for both models, so the run
  measures the diagnosis and not the limit. How many runs pass the registered $0.05 and 120 seconds is reported.
- Everything that names an incident stays in the private store. The report has totals only.

The dry run never opens the sealed set. It plays the 18 public dev incidents instead.
"""

from __future__ import annotations

import os
import random
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.dataset import build, store
from app.evaluation import claims, heldout, live_dev, mock_dev, spend
from app.evaluation import live_provider as live
from app.evidence import dev
from app.evidence.model import Snapshot
from app.investigator import loop
from app.scenarios import catalog, plans
from app.scenarios.steps import Manifest

from .driver import HERE, ROOT, Job, Spec, any_error, percentile, rate

HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-6"
PASSES = {HAIKU: 3, SONNET: 2}
SHORT = {HAIKU: "haiku", SONNET: "sonnet"}
INCIDENTS = 46
MIN_GAIN = 0.10  # benchmarks/thresholds.yaml, h1_root_cause.min_top1_gain_c_over_b
BUDGET = replace(loop.Budget(), max_cost_usd=0.60, deadline_seconds=300.0)
REGISTERED = loop.Budget()  # $0.05 and 120 seconds
RESAMPLES, SEED = 10_000, 20261227

STORE = Path(os.environ.get("STAGE10_NEW_SET") or ROOT.parent / "stage10-new-set")
NEW_SEAL = HERE / "new-set.seal.json"

# Read on 2026-12-27. Only this run knows this price: the app itself is approved for Haiku alone.
SONNET_PRICE = spend.Price(
    model=SONNET,
    input_usd=2.0,
    output_usd=10.0,
    long_prompt_over_tokens=1_000_000,
    long_input_usd=2.0,
    long_output_usd=10.0,
    cache_read_multiplier=0.1,
    cache_write_multiplier=2.0,
    source="https://platform.claude.com/docs/en/about-claude/pricing",
    read_on="2026-12-27",
)


# ---------- the incidents ----------


@dataclass(frozen=True)
class Item:
    scenario: str
    snapshot: Snapshot
    manifest: Manifest


_sealed_set_is_open = threading.Event()


@lru_cache(maxsize=2)
def _load(sealed: bool) -> tuple[Item, ...]:
    if not sealed:
        stand_ins = sorted(catalog.SCENARIOS)
        names = [stand_ins[i % len(stand_ins)] for i in range(INCIDENTS)]
        return tuple(Item(s, dev.load(s), plans.plan(s, dev.DEV_RUN, dev.DEV_PAIR.get(s)).manifest) for s in names)
    source = heldout.PrivateStore(STORE)
    listed = sorted((i for i in store.incidents(STORE) if i.split != build.DEV), key=lambda i: i.id)
    return tuple(Item(i.scenario, source.snapshot(i), source.manifest(i)) for i in listed)


def items() -> tuple[Item, ...]:
    return _load(_sealed_set_is_open.is_set())


def ready() -> list[str]:
    """Why the real run may not start, in counts and kinds. When nothing is wrong, the sealed set is opened."""
    if not (STORE / "incidents.json").is_file():
        return ["the private set is not next to this repository (or at STAGE10_NEW_SET)"]
    checked, wrong = store.check(STORE)
    why = [f"{len(wrong)} of {checked} incidents differ from their manifests"] if wrong else []
    if checked != INCIDENTS:
        why.append(f"the private set has {checked} incidents, not {INCIDENTS}")
    why += [p.replace("benchmarks/heldout", "realruns/new-set") for p in heldout.seal_problems(STORE, NEW_SEAL)]
    why += heldout.freeze_problems()
    if not why:
        _sealed_set_is_open.set()
    return why


# ---------- one run ----------


class NoLedger:
    """The stage's ledger is for its own finished budget. Here the cap is held below the SDK, by `meter.py`."""

    cap_was_reached = False

    def __init__(self) -> None:
        self.calls = 0

    def reserve(self, **_call: Any) -> int:
        self.calls += 1
        return self.calls

    def settle(self, _call: int, **_what: Any) -> None:
        pass


class Refused(RuntimeError):
    """The model declined. The loop counts it as a failed turn: an empty reply can't be sent back."""


def no_refusals(client: Any) -> Any:
    def create(**arguments: Any) -> Any:
        got = client.messages.create(**arguments)
        if got.stop_reason == "refusal":
            raise Refused("refused by the model")
        return got

    return SimpleNamespace(messages=SimpleNamespace(create=create))


_prices = threading.Lock()


def provider(client: Any, model: str, run_id: str) -> live.LiveProvider:
    with _prices:  # known to this object only, never to the rest of the app
        spend.PRICES[SONNET] = SONNET_PRICE
        try:
            return live.LiveProvider(no_refusals(client), model, NoLedger(), run_id=run_id)  # type: ignore[arg-type]
        finally:
            del spend.PRICES[SONNET]


def jobs() -> list[Job]:
    return [
        Job(f"{SHORT[model]}:{number:02d}:{n}", model, {"number": number, "pass": n})
        for model, passes in PASSES.items()
        for n in range(1, passes + 1)
        for number in range(1, INCIDENTS + 1)
    ]


def play(job: Job, client: Any) -> dict[str, Any]:
    item = items()[job.data["number"] - 1]
    talking = provider(client, job.group, job.id)
    start = time.perf_counter()
    run = loop.investigate(item.snapshot, mock_dev.QUESTION, talking, BUDGET, run_id=job.id)
    seconds = round(time.perf_counter() - start, 3)
    raw = talking.raw_answer
    row = mock_dev.score_run(item.scenario, run, raw, {}, manifest=item.manifest, snapshot_name=job.id)
    split = claims.split(raw, run.returned_ids)
    row["false_claims_asserted"], row["false_claims_absence"] = split["asserted"], split["absence"]
    row["incorrect"] = mock_dev.incorrect(row, asserted_only=True)
    return {
        "score": row,
        "seconds": seconds,
        "run": run.to_json(),
        "returned_ids": sorted(run.returned_ids),
        "retries": talking.retries,
        "conversation": {"sent": talking.sent, "calls": talking.calls},
    }


def lost(answer: Mapping[str, Any], calls: Sequence[Mapping[str, Any]]) -> bool:
    """A server error the provider's own retry got over doesn't lose the run, as in Milestone 9 (amendment 10)."""
    return any_error(answer, calls) and answer["run"]["stop_reason"] in ("provider_unavailable", "repeated_failures")


# ---------- the report: totals only ----------


def means(rows: Sequence[Mapping[str, Any]], key: Callable[[Mapping[str, Any]], bool]) -> dict[int, float]:
    """Per incident, the share of its runs."""
    out: dict[int, list[bool]] = {}
    for r in rows:
        out.setdefault(r["number"], []).append(bool(key(r)))
    return {n: sum(v) / len(v) for n, v in out.items()}


def gain(a: Mapping[int, float], b: Mapping[int, float]) -> dict[str, float]:
    """a minus b, on the incidents both have. The interval redraws whole incidents, so repeats don't count twice."""
    diffs = [a[n] - b[n] for n in sorted(set(a) & set(b))]
    if not diffs:
        return {"gain": 0.0, "low": 0.0, "high": 0.0, "incidents": 0}
    rng = random.Random(SEED)  # noqa: S311 - not for security
    draws = sorted(sum(rng.choices(diffs, k=len(diffs))) / len(diffs) for _ in range(RESAMPLES))
    return {
        "gain": sum(diffs) / len(diffs),
        "low": draws[int(0.025 * RESAMPLES)],
        "high": draws[int(0.975 * RESAMPLES) - 1],
        "incidents": len(diffs),
    }


def points(g: Mapping[str, float]) -> str:
    return f"{100 * g['gain']:+.0f} points (95% interval {100 * g['low']:+.0f} to {100 * g['high']:+.0f})"


def wrong_recovery(r: Mapping[str, Any]) -> bool:
    return r["recovery_said"] not in ("", "none") and not r["recovery_right"]


def part(rows: Sequence[Mapping[str, Any]], key: Callable[[Mapping[str, Any]], bool]) -> tuple[int, int]:
    return sum(bool(key(r)) for r in rows), len(rows)


def report(saved: list[dict[str, Any]], label: str) -> tuple[dict[str, Any], str]:
    arms: dict[str, list[dict[str, Any]]] = {"rules": []}
    for number, item in enumerate(items(), start=1):
        stand_in = build.Incident(str(number), item.scenario, 0, None, "", "")
        arms["rules"].append({"number": number, **heldout.score_b(stand_in, item.snapshot, item.manifest)})
    for model in PASSES:
        arms[SHORT[model]] = [
            {
                "number": int(r["job"].split(":")[1]),
                **r["answer"]["score"],
                "seconds": r["answer"]["seconds"],
                "cost": sum(c["cost_microusd"] for c in r["calls"]) / 1e6,
                "stop": r["answer"]["run"]["stop_reason"],
            }
            for r in saved
            if r["group"] == model
        ]
    names = {"rules": "The rules", "haiku": "Haiku 5.5", "sonnet": "Sonnet 5.6"}
    checks: list[tuple[str, Callable[[Mapping[str, Any]], bool], Callable[[Mapping[str, Any]], bool]]] = [
        ("Right root cause first", lambda r: r["top1"], lambda r: True),
        ("Right root cause in the top 3", lambda r: r["top3"], lambda r: True),
        ("Right recovery", lambda r: r["recovery_right"], lambda r: True),
        ("Wrong recovery proposed (lower is better)", wrong_recovery, lambda r: True),
        ("Says so when there is no answer", lambda r: r["correct_abstention"], lambda r: r["abstain_case"]),
        ("The affected members, exactly", lambda r: r["members_equal"], lambda r: True),
    ]
    lines = ["| Check | " + " | ".join(names.values()) + " |", "|---|" + "---|" * len(names)]
    numbers: dict[str, Any] = {name: {"runs": len(rows)} for name, rows in arms.items()}
    for title, key, among in checks:
        cells = []
        for name, rows in arms.items():
            k, n = part([r for r in rows if among(r)], key)
            numbers[name][title] = [k, n]
            cells.append(rate(k, n))
        lines.append(f"| {title} | " + " | ".join(cells) + " |")

    first = {name: means(rows, lambda r: r["top1"]) for name, rows in arms.items()}
    gains = {
        "sonnet_over_rules": gain(first["sonnet"], first["rules"]),
        "haiku_over_rules": gain(first["haiku"], first["rules"]),
        "sonnet_over_haiku": gain(first["sonnet"], first["haiku"]),
    }
    verdicts = {k: g["incidents"] == INCIDENTS and round(g["gain"], 9) >= MIN_GAIN for k, g in gains.items()}
    lines += [
        "",
        "| Right root cause first | Difference | At least +10 points (the mark of hypothesis 1) |",
        "|---|---|---|",
        f"| Sonnet 5.6 over the rules | {points(gains['sonnet_over_rules'])} | {yes(verdicts['sonnet_over_rules'])} |",
        f"| Haiku 5.5 over the rules | {points(gains['haiku_over_rules'])} | {yes(verdicts['haiku_over_rules'])} |",
        f"| Sonnet 5.6 over Haiku 5.5 | {points(gains['sonnet_over_haiku'])} | no mark |",
        "",
        "| Per investigation | Haiku 5.5 | Sonnet 5.6 | Registered limit |",
        "|---|---|---|---|",
    ]
    for name in SHORT.values():
        rows = arms[name]
        stops: dict[str, int] = {}
        for r in rows:
            stops[r["stop"]] = stops.get(r["stop"], 0) + 1
        numbers[name] |= {
            "mean_cost_usd": round(sum(r["cost"] for r in rows) / len(rows), 6) if rows else None,
            "p50_seconds": percentile([r["seconds"] for r in rows], 0.5),
            "p95_seconds": percentile([r["seconds"] for r in rows], 0.95),
            "over_registered_cost": sum(r["cost"] > REGISTERED.max_cost_usd for r in rows),
            "over_registered_seconds": sum(r["seconds"] > REGISTERED.deadline_seconds for r in rows),
            "false_claims_asserted": sum(r["false_claims_asserted"] for r in rows),
            "citations": sum(r["citations"] for r in rows),
            "citations_right": sum(r["citations_returned_by_a_tool"] for r in rows),
            "stop_reasons": stops,
        }
    h, s = numbers["haiku"], numbers["sonnet"]
    lines += [
        f"| Mean cost | {money(h['mean_cost_usd'])} | {money(s['mean_cost_usd'])} | $0.05 |",
        f"| Runs over that cost | {h['over_registered_cost']} | {s['over_registered_cost']} | 0 |",
        f"| Time, p50 and p95 | {clock(h)} | {clock(s)} | p95 120 s |",
        f"| Runs over that time | {h['over_registered_seconds']} | {s['over_registered_seconds']} | |",
        f"| Citations a tool really returned | {rate(h['citations_right'], h['citations'])} | "
        f"{rate(s['citations_right'], s['citations'])} | 95% |",
        f"| False claims asserted | {h['false_claims_asserted']} | {s['false_claims_asserted']} | 0 |",
        f"| How runs ended | {ends(h)} | {ends(s)} | |",
        "",
        f"{INCIDENTS} incidents: Haiku {PASSES[HAIKU]} passes, Sonnet {PASSES[SONNET]} passes, the rules once. The "
        "rates count runs, and runs of one incident aren't independent, so their intervals are too narrow. The "
        "differences redraw whole incidents.",
        "The incidents come from the same generator and the same 18 scenarios the rules were written for.",
    ]
    return {"arms": numbers, "root_cause_gains": gains, "mark_met": verdicts}, "\n".join(lines)


def yes(ok: bool) -> str:
    return "yes" if ok else "**no**"


def money(x: float | None) -> str:
    return "-" if x is None else f"${x:.4f}"


def clock(n: Mapping[str, Any]) -> str:
    return "-" if n["p50_seconds"] is None else f"{n['p50_seconds']:.0f} s and {n['p95_seconds']:.0f} s"


def ends(n: Mapping[str, Any]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(n["stop_reasons"].items()))


# ---------- the dry run ----------


def pretend(job: Job, body: dict[str, Any], rng: Any) -> tuple[list[dict[str, Any]], str]:
    """The stage's own stand-in: it reads everything, then hands in what the rules find."""
    if rng.random() < 0.02:
        return [], "refusal"
    got = live_dev.DryRunClient(input_tokens=1, output_tokens=1).create(**body)
    return got.content, got.stop_reason


SPEC = Spec(
    name="Stage 10, larger model",
    what="Stage 10: Sonnet 5.6 and Haiku 5.5 against the rules, on 46 new sealed incidents",
    cap=18_000_000,
    expected={HAIKU: 6_300, SONNET: 125_000},
    jobs=jobs,
    play=play,
    pretend=pretend,
    report=report,
    sealed=("realruns/run.py", "realruns/new-set.seal.json", "benchmarks/freeze.lock.json"),
    out=STORE / "results" if STORE.is_dir() else HERE / "out",
    ready=ready,
    lost=lost,
)
