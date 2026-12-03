# Contributing

This is a portfolio project: a simulated client engagement with synthetic data. Issues and pull requests are
welcome; please read this first.

## Ground rules

- **Never commit a secret.** `.env` is git-ignored; copy `.env.example` (or run `scripts\new_env.ps1`, which prints no
  value). gitleaks runs in pre-commit and in CI over the full history.
- **The AI only reads and recommends.** Don't add a write, shell, SQL or network tool to `app/investigator/`; the
  read-only guard test fails if you do.
- **Don't change frozen files** (`benchmarks/freeze.lock.json`) or pre-registered files
  (`benchmarks/preregistration.lock.json`) without a numbered amendment in `docs/preregistration-amendments.md`.
  The held-out results are reported, never tuned against.
- **Every number traces to a stored result file.** Mock results are never presented as live.
- **Never weaken or delete a test to make it pass.** A check that scans or tests nothing must fail.

## Set up and check (Windows, PowerShell)

```powershell
uv sync --frozen
```

```powershell
scripts\test.ps1
```

```powershell
scripts\ci_local.ps1
```

`make test` and `make ci` do the same on macOS or Linux. Infrastructure tests need the local stack
(`scripts\stack.ps1 up`, then `scripts\test_integration.ps1`); CI runs them on every pull request.

## How to extend

| You want to… | Where | Also update |
|---|---|---|
| Add a failure scenario | `app/scenarios/` (trigger, reset, plan), a catalog entry | it is a new pre-registration: write an amendment first |
| Add an investigator tool | `app/investigator/tools.py` (typed, read-only, over the snapshot) | the freeze (new run needed), `tests/test_investigator_readonly.py` |
| Add a database role | `app/db/roles.py` (exact grants) | a real-Postgres test of what it can and can't do |
| Change the Explorer | `explorer/` (standard library + Streamlit only) | `tests/test_explorer_trace.py` must still trace every number |
| Record a decision | `docs/decisions.md` (Context, Options, Decision, Tradeoff, Result) | the ADR index at its top |

## Commits and pull requests

- Branch from `main`; open a pull request. `main` needs all five CI checks, admins included.
- [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `docs:`, `test:`, `chore:`,
  `ci:`, `refactor:`.
- Update `CHANGELOG.md`, `docs/requirements-matrix.md`, `docs/implementation-status.md` and
  `docs/verification-log.md` with the change.
