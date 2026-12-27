"""Runs the sealed cases of one real model run, writes every answer at once, and reports.

    python -m realruns estimate     what would be sent, the expected cost and the cap. Sends nothing.
    python -m realruns dry          the whole run with a stand-in for the API. No connection, no key, no money.
    python -m realruns run          the real run. Costs money, up to the cap. Start it again to go on after a stop.
    python -m realruns report       the results of the saved answers again. Sends nothing.

Real and dry answers are kept in different files and never mixed. The cap is in `meter.py` and in the run's own file:
no command-line option raises it. The same file is used by the runs of Stages 9, 10, 16 and 18.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import sys
import threading
import traceback
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .meter import Ledger, Meter, Stop, clean, client, dollars, pretend, real, refusals

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SEAL = HERE / "SEALED.json"
LABEL, DRY = "measured (real model run on synthetic data)", "dry run, no model was called"
TRIES = 2  # a case lost to a server error gets one more try, on the next start
SAMPLE = 10  # after this many cases of a group, the cost per case is checked against the estimate
DONE, NOT_DONE, REFUSED = 0, 1, 3


@dataclass(frozen=True)
class Job:
    """One case, once. `group` is what its cost estimate is for: usually the model."""

    id: str
    group: str
    data: Any = None


def any_error(_answer: Mapping[str, Any], calls: Sequence[Mapping[str, Any]]) -> bool:
    return any(str(c["stop"]).startswith("error") for c in calls)


def nothing_missing() -> list[str]:
    return []


@dataclass(frozen=True)
class Spec:
    name: str
    what: str
    cap: int  # millionths of a dollar, approved by the owner
    expected: Mapping[str, int]  # per job of a group
    jobs: Callable[[], Sequence[Job]]
    play: Callable[[Job, Any], dict[str, Any]]  # (job, client) -> what is saved
    pretend: Callable[[Job, dict[str, Any], random.Random], tuple[list[dict[str, Any]], str]]
    report: Callable[[list[dict[str, Any]], str], tuple[dict[str, Any], str]]  # (rows, label) -> (numbers, markdown)
    sealed: Sequence[str] = field(default_factory=tuple)  # files that may not change after the seal
    workers: int = 4
    out: Path = HERE / "out"
    ready: Callable[[], list[str]] = nothing_missing  # what else keeps a real run from starting
    lost: Callable[[Mapping[str, Any], Sequence[Mapping[str, Any]]], bool] = any_error  # an answer that doesn't count


# ---------- the seal ----------


def fingerprint(path: Path) -> str:
    """The same on Windows and Linux: line ends don't count."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def seal_now(spec: Spec) -> dict[str, str]:
    return {name: fingerprint(ROOT / name) for name in spec.sealed}


def seal_problems(spec: Spec, path: Path = SEAL) -> list[str]:
    if not path.is_file():
        return ["the cases are not sealed"]
    stored = json.loads(path.read_text(encoding="utf-8"))["files"]
    now = {n: fingerprint(ROOT / n) if (ROOT / n).is_file() else "missing" for n in spec.sealed}
    return [f"changed since it was sealed: {n}" for n in sorted(set(stored) | set(now)) if stored.get(n) != now.get(n)]


# ---------- the answers ----------


def folder(spec: Spec, label: str) -> Path:
    return spec.out / ("real" if label == LABEL else "dry")


def read(path: Path, label: str) -> list[dict[str, Any]]:
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x] if path.exists() else []
    if any(r["label"] != label for r in rows):
        raise Stop("a file can't mix real answers with a dry run")
    return rows


def good(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per case: the first that wasn't lost to a server error."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        if not r["lost"]:
            out.setdefault(r["job"], r)
    return list(out.values())


def go(
    spec: Spec,
    meter: Meter,
    sdk: Any,
    label: str,
    *,
    go_on: bool = False,
    tell: Callable[[str], None] = print,
    current: threading.local | None = None,
) -> str:
    """Plays every case that has no answer yet. Returns an empty string when all are done, or why it ended."""
    path = folder(spec, label) / "answers.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = read(path, label)
    if rows and not meter.ledger.used():
        raise Stop("there are answers and no ledger, so the money already spent is unknown")
    jobs = list(spec.jobs())
    if len({j.id for j in jobs}) != len(jobs):
        raise Stop("two cases share a name")
    done = {r["job"] for r in good(rows)}
    lost = {j.id: sum(r["job"] == j.id for r in rows if r["lost"]) for j in jobs}
    lock, why = threading.Lock(), []
    here = current if current is not None else threading.local()

    def one(job: Job) -> None:
        if why or meter.stopped:
            return
        here.job, calls = job, []
        try:
            with meter.case() as calls:
                answer = spec.play(job, sdk)
        except Stop as e:  # the case is thrown away: a half-played case is no answer
            with lock:
                why.append(str(e))
            return
        except Exception as e:  # noqa: BLE001, RUF100 - a fault in the program: stop before it costs more
            if not any_error({}, calls):
                with lock:
                    where = traceback.extract_tb(e.__traceback__)[-1]
                    why.append(clean(f"the program failed on {job.id}: {type(e).__name__} in {where.name}, {e}")[:600])
                return
            answer = {}  # a server error the stage's code didn't handle: the case is lost and tried again
        if meter.refused_here():  # the stage's code went on after a refused call
            with lock:
                why.append(meter.stopped)
            return
        row = {
            "label": label,
            "job": job.id,
            "group": job.group,
            "answer": answer,
            "calls": calls,
            "lost": spec.lost(answer, calls) if answer else True,
            "at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        with lock:
            rows.append(row)
            with path.open("a", encoding="utf-8", newline="\n") as f:
                f.write(clean(json.dumps(row, sort_keys=True, ensure_ascii=False)) + "\n")
            if len(rows) % 25 == 0:
                tell(f"  {len(good(rows))} of {len(jobs)} done, {dollars(meter.ledger.used())} used")

    for group in dict.fromkeys(j.group for j in jobs):
        todo = [j for j in jobs if j.group == group and j.id not in done and lost[j.id] < TRIES]
        for part, sample in ((todo[:SAMPLE], True), (todo[SAMPLE:], False)):
            with ThreadPoolExecutor(spec.workers) as pool:
                list(pool.map(one, part))
            if why:
                return why[0]
            mine = [r for r in rows if r["group"] == group]
            spent = sum(c["cost_microusd"] for r in mine for c in r["calls"])
            if sample and part and not go_on and spent / len(mine) > 1.5 * spec.expected[group]:
                return (
                    f"a {group} case costs {dollars(spent / len(mine))}, more than 1.5 times the estimate of "
                    f"{dollars(spec.expected[group])}. Add --go-on to accept that. The cap stays the same"
                )
        tell(f"{group}: done. {dollars(meter.ledger.used())} of {dollars(spec.cap)} used in this run")
    missing = len(jobs) - len(good(rows))
    return (
        f"{missing} case(s) were lost to server errors. Start the same command again to retry them" if missing else ""
    )


# ---------- numbers every report has ----------


def percentile(xs: Sequence[float], q: float) -> float | None:
    return sorted(xs)[max(0, math.ceil(q * len(xs)) - 1)] if xs else None


def wilson(k: int, n: int) -> tuple[float, float]:
    """The 95% interval of k out of n."""
    if not n:
        return 0.0, 1.0
    z, p = 1.959964, k / n
    mid, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (mid - half) / (1 + z * z / n)), min(1.0, (mid + half) / (1 + z * z / n))


def rate(k: int, n: int) -> str:
    if not n:
        return "not measured (0 cases)"
    low, high = wilson(k, n)
    return f"{k}/{n} ({k / n:.0%}; 95% interval {low:.0%} to {high:.0%})"


def usage(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    calls = [c for r in rows for c in r["calls"]]
    fine = [c for c in calls if not str(c["stop"]).startswith("error")]
    models = {}
    for m in sorted({c["model"] for c in calls}):
        mine = [c for c in fine if c["model"] == m]
        models[m] = {
            "calls": len(mine),
            "tokens_in": sum(c["tokens_in"] for c in mine),
            "tokens_out": sum(c["tokens_out"] for c in mine),
            "cost_usd": round(sum(c["cost_microusd"] for c in calls if c["model"] == m) / 1e6, 6),
            "p50_ms": percentile([c["latency_ms"] for c in mine], 0.5),
            "p95_ms": percentile([c["latency_ms"] for c in mine], 0.95),
        }
    return {
        "calls": len(calls),
        "calls_lost": len(calls) - len(fine),
        "cut_off": sum(c["stop"] == "max_tokens" for c in fine),
        "refused_by_the_model": sum(c["stop"] == "refusal" for c in fine),
        "cost_usd": round(sum(c["cost_microusd"] for c in calls) / 1e6, 6),
        "models": models,
    }


def write_report(spec: Spec, label: str, ledger: Ledger, ended: str, tell: Callable[[str], None] = print) -> None:
    where = folder(spec, label)
    rows = read(where / "answers.jsonl", label)
    kept, planned = good(rows), len(spec.jobs())
    if not kept:
        tell("no answers yet, so no report")
        return
    numbers, text = spec.report(kept, label)
    complete = len(kept) == planned and not ended
    summary = {
        "label": label,
        "run": spec.name,
        "complete": complete,
        "cases_answered": len(kept),
        "cases_planned": planned,
        "ended": ended or "finished",
        "cap_usd": spec.cap / 1e6,
        "spent_usd": round(ledger.used() / 1e6, 6),
        "usage": usage(rows),
        "results": numbers,
    }
    (where / "results.json").write_text(
        clean(json.dumps(summary, indent=1, ensure_ascii=False)) + "\n", encoding="utf-8", newline="\n"
    )
    head = [f"# {spec.what}", "", f"**{label}**", ""]
    if not complete:
        head += [f"**Not complete: {len(kept)} of {planned} cases.** {ended}", ""]
    u = summary["usage"]
    foot = ["", "## Cost and speed", "", "| Model | Calls | Tokens in | Tokens out | Cost | p50 | p95 |"]
    foot += ["|---|---|---|---|---|---|---|"]
    foot += [
        f"| {m} | {x['calls']} | {x['tokens_in']:,} | {x['tokens_out']:,} | ${x['cost_usd']:.4f} | "
        f"{(x['p50_ms'] or 0) / 1000:.1f} s | {(x['p95_ms'] or 0) / 1000:.1f} s |"
        for m, x in u["models"].items()
    ]
    foot += ["", f"Total ${summary['spent_usd']:.4f} of the ${summary['cap_usd']:.2f} cap. {u['calls_lost']} call(s)"]
    foot[-1] += f" lost to errors, {u['cut_off']} cut off, {u['refused_by_the_model']} refused by the model."
    report = where / "report.md"
    report.write_text(clean("\n".join([*head, text.strip(), *foot])) + "\n", encoding="utf-8", newline="\n")
    tell(clean(text.strip()))
    tell(f"\n{label}\nSaved: {report}")


# ---------- the commands ----------


def show_estimate(spec: Spec, tell: Callable[[str], None] = print) -> None:
    jobs = spec.jobs()
    tell(f"{spec.name}: {spec.what}")
    total = 0
    for group in dict.fromkeys(j.group for j in jobs):
        n = sum(j.group == group for j in jobs)
        total += n * spec.expected[group]
        tell(f"  {group}: {n} cases, about {dollars(spec.expected[group])} each")
    tell(f"  expected {dollars(total)}, hard cap {dollars(spec.cap)}")


def main(spec: Spec, argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m realruns", description=spec.what)
    parser.add_argument("command", choices=("estimate", "dry", "run", "report", "seal"))
    parser.add_argument("--go-on", action="store_true", help="accept a higher cost per case. The cap stays the same")
    args = parser.parse_args(argv)
    env = os.environ if env is None else env
    label = LABEL if args.command in ("run", "report") else DRY
    ledger_path = folder(spec, label) / "ledger.sqlite"
    if args.command == "seal":
        if (folder(spec, LABEL) / "answers.jsonl").exists():
            print("refused: this run already has real answers")
            return REFUSED
        body = {
            "note": "SHA-256 of what may not change after the seal. Line ends don't count.",
            "files": seal_now(spec),
        }
        SEAL.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"sealed {len(spec.sealed)} files")
        return DONE
    show_estimate(spec)
    broken = seal_problems(spec) + (spec.ready() if args.command != "dry" else [])
    if args.command == "estimate":
        for line in broken:
            print("  ", line)
        return NOT_DONE if broken else DONE
    if args.command == "report":
        if not ledger_path.exists():
            print("no real answers yet")
            return NOT_DONE
        if missing := spec.ready():
            print("\n".join(["\nNo report:", *missing]))
            return REFUSED
        write_report(spec, label, Ledger(ledger_path, spec.cap), "")
        return DONE
    if args.command == "run":
        why = broken + refusals(env, datetime.now(UTC).date())
        if why:
            print("\nNot started, nothing was sent:")
            for line in why:
                print("  -", line)
            return REFUSED
    here = threading.local()
    if args.command == "dry":  # a dry run always starts again, so it always shows the present program
        for old in ("answers.jsonl", "ledger.sqlite"):
            (folder(spec, DRY) / old).unlink(missing_ok=True)
    ledger = Ledger(ledger_path, spec.cap)
    if args.command == "run":
        meter = real(ledger)
        sdk = client(meter)
    else:

        def answer(body: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
            seed = f"{here.job.id}:{len(body['messages'])}:{body['model']}"
            return spec.pretend(here.job, body, random.Random(seed))  # noqa: S311, RUF100 - not for security

        meter = pretend(ledger, answer)
        sdk = client(meter, key="dry-run-no-key")
    ended = ""
    try:
        ended = go(spec, meter, sdk, label, go_on=args.go_on, current=here)
    except Stop as e:
        ended = str(e)
    write_report(spec, label, ledger, ended)
    if ended:
        print(f"\nStopped: {ended}")
        return NOT_DONE
    print(f"\nFinished. {ledger.calls()} calls, {dollars(ledger.used())} of {dollars(spec.cap)}.")
    return DONE


if __name__ == "__main__":  # pragma: no cover
    sys.exit("start it with: python -m realruns")
