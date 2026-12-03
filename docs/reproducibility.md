# Reproducibility: what you can re-run, and how the held-out run is protected

Simulated system, synthetic data. Everything here runs offline, at $0, with no API key. Windows PowerShell; the same
commands work in bash.

## Set up once

```powershell
uv sync --frozen
```

## Re-run the arms on the public dev split

Each command recomputes the stored result from the committed dev snapshots and fails if it differs from the file in
`benchmarks/results/`.

| Arm | Command | Stored result |
|---|---|---|
| B, the rules baseline (deterministic) | `uv run python -m app.arms.report --check` | `benchmarks/results/deterministic/rules-dev.md` |
| C on the `mock` and `hostile-mock` providers (scripts, not models) | `uv run python -m app.evaluation.mock_dev --check` | `benchmarks/results/mock/investigator-mock-dev.md`, `investigator-hostile-mock-dev.md` |
| The freeze still matches (17 files) | `uv run python scripts/freeze_lock.py` | `benchmarks/freeze.lock.json` |
| The Explorer's numbers trace to the report | `uv run pytest tests/test_explorer_trace.py tests/test_explorer_app.py` | `benchmarks/results/heldout/m9-heldout-report.md` |

The live dev runs (`benchmarks/results/live/`) need an API key and the owner's go-ahead; their stored records and
spend ledger are committed, and `tests/test_live_failure_analysis.py` recomputes the dev failure analysis from them.

## Re-run the held-out arms (owner only)

The held-out incidents are in a private repo. With a clone of it:

```powershell
uv run python -m app.evaluation.heldout --store ..\points-posting-heldout --ready
```

```powershell
uv run python -m app.evaluation.heldout --store ..\points-posting-heldout --deterministic
```

`--ready` checks the store against the seal and the code against the freeze, and runs nothing. `--deterministic` runs
arm B and arm C on the mock providers, at $0. The live arm (`--live`) needs the owner's key, "machine is free" and a
cap; it reserves the worst-case cost before every call (ADR-0030).

## How the held-out run was protected

| Protection | What it does | Where |
|---|---|---|
| **Pre-registration** | Hypotheses, thresholds and the incident catalog were committed before any arm or investigator code, and hashed | `docs/hypotheses.md`, `benchmarks/preregistration.lock.json`, `tests/test_preregistration.py` |
| **Amendments in the open** | Every change after that is a dated, numbered amendment, each in its own commit, all before M9 | `docs/preregistration-amendments.md` |
| **Freeze** | The scorer, the investigator's prompt and tools, and the H1 to H4 readings were hashed before the first held-out run; the runner refuses to run if any of the 17 files changed | `benchmarks/freeze.lock.json`, `scripts/freeze_lock.py`, `tests/test_freeze.py` |
| **Private store** | Incidents, manifests, snapshots, runs and per-run scores live in a separate private repo, never in this tree; a private salt makes them impossible to derive from the public code | ADR-0025 |
| **Seal** | A sha256 over the 46 private incidents (18 validation, 23 held-out, 5 stress): their entries, manifests and snapshots, committed before any arm saw them; `--ready` refuses a store whose hash differs | `benchmarks/heldout.seal.json` |
| **Leak checks** | gitleaks in three places on the private repo (pre-commit, a full scan before every push, a CI job); a scan of every public file for any private value before publishing | ADR-0031, `docs/verification-log.md` (Milestone 9) |
| **Aggregates only** | Only Markdown is allowed into the public results folder, and the report names no incident | `.gitignore`, `benchmarks/results/heldout/` |
| **Reported, never tuned** | The held-out results changed nothing in the code; a new round needs a new sealed split | `docs/failure-analysis.md` §7 |

Nothing from the private repo appears here beyond the published report.
