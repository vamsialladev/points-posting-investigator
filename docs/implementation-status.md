# Implementation status

- **Last updated:** 2026-12-27
- **Larger-model run (2026-12-27):** run once, measured (real model run on synthetic data), $11.4594 of $18.00. Right
  root cause first on 46 new private incidents: Claude Sonnet 5.6 91/92, Claude Haiku 5.5 98/138, the rules 29/46.
  Sonnet meets H1 and H3, misses H2 by one run and H4 on cost. ADR-0033 recommends it where the rules can't decide. Not
  built (`realruns/README.md`). The frozen files are unchanged.
- **Stage 10 close-out (2026-12-03, $0, no model calls):** the decision (ADR-0032, `docs/decision-memo.md`: rules
  first, the model as an explaining assistant behind a person's approval, no automatic replay), the held-out failure
  analysis (`docs/failure-analysis.md`), `docs/reproducibility.md`, the Results Explorer (`explorer/`, every number
  traced by `tests/test_explorer_trace.py`), the README for a recruiter, `SECURITY.md`, `CONTRIBUTING.md`,
  `docs/ARCHITECTURE.md` (renamed from `architecture.md`), `docs/INTERVIEW_NOTES.md`, an ADR index, the narrated
  demo video and the site case study (PRs). Tuning stopped: the held-out split is spent.
- **M9 held-out run (2026-12-03):** H1, H2, H3 NOT SUPPORTED; H4 SUPPORTED; H5 SUPPORTED by the test suite;
  arm A NOT RUN. $0.448962 on held-out; Phase 7 $1.600867 of $3. `benchmarks/results/heldout/READ-FIRST.md`.
- **M9 (2026-12-02, before any held-out run):** the dataset code, the private store (`points-posting-heldout`,
  protected by gitleaks, ADR-0031) and the held-out runner and scorer are built; the freeze is written again with
  them. No held-out snapshot exists yet: generation runs in the private repo's Actions next, then check, leak scan,
  seal. Arm A is NOT RUN (Milestone 5 never built).
- **Where it stands (2026-12-01):** RFC-0002 Phases 1 to 7 are done. The one live run on the 18 dev incidents
  happened on 2026-11-30 (top-1 32/54; the rules 12/18), plus 5 infrastructure re-runs: **$0.39 of the $3 cap**.
  Amendments 5 to 9 are registered before M9, each in its own commit, and the scorer uses 5 and 6. The dev sanity
  re-run after amendments 7 and 8 is built (`live_dev --after-amendments`, dry run only) and waits for the owner's
  key and "machine is free". The freeze comes after it, before any held-out run.
- **Later on 2026-12-01:** the sanity re-run is done (57 runs, $0.39; Phase 7 in total **$0.78 of $3**; NOT
  evidence) and the freeze is committed (`benchmarks/freeze.lock.json`). The freeze waits on the owner's decision
  about amendment 8's side effect (answers refused for length 6 → 35) before it merges.
- **Amendment 10 (2026-12-01, owner approved):** the answer tool states its limits and rules, transient errors are
  retried, the sanity runner has a connection re-run mode; frozen again before any held-out run. PR 44 merged. The
  dev sanity check after amendment 10 waits for the owner's key and "machine is free".
- **2026-12-02:** the dev sanity check after amendment 10 is done (NOT evidence): 57 runs + 1 connection re-run,
  $0.37; Phase 7 in total **$1.15 of $3**. Top-1 38/54; S18 (real alert noise) 0/3. Freeze still matches; `.env` on
  mock. Results in `benchmarks/results/live-after-amendment-10/`.
- **Earlier (2026-11-30):** Phase 7's live provider and runner were built and proved with a dry run (ADR-0030).
  - Phase 4: the investigator, its run records and GenAI spans. Phase 5: human-approved replay (ADR-0027 to
    ADR-0029). Phase 6: the mock evaluation of the 18 dev incidents (`benchmarks/results/mock/`).
  - Phase 7 build: `app/evaluation/live_provider.py`, `live_dev.py`, `spend.py`, `redact.py`; settings registered
    in `benchmarks/live-run-settings.yaml` (amendment 3).
  - Every snapshot is compared with its manifest in CI (`app/scenarios/manifest_check.py`), with no exceptions
    since amendment 4.
  - The lines below this one are the earlier history of the milestone, kept as written.
- **Current milestone:** 3, under RFC-0002 (approved 2026-11-27), which runs M3, M6 and M7 as phases. Phases 1 to 3
  are done: the pre-registration, all 18 scenarios on a real stack in GitHub Actions, Kafka logins and ACLs, the
  read-only evidence layer, the 18 dev snapshots, and the minimal rules baseline. **The pre-registration is frozen**
  (the first commit under `app/arms/`, 2026-11-28). M2 complete (2026-11-27)
- **Phase 4, first part, done (2026-11-28):** the investigator core (`app/investigator/`): nine read-only tools,
  the bounded loop, the citation verifier and proposal gate, mock and hostile-mock providers. $0, no model.
- **Next:** the rest of Phase 4: the `investigator` database for run and tool-call records (insert-only role), and
  OpenTelemetry GenAI spans. Then Phase 5 (approval and replay)
- **Waiting on the owner:** see `docs/session-handoff.md`

## Milestones
| M | Name | Release | Status |
|---|---|---|---|
| 1 | Workspace, continuity, tracking, preflight, discovery | v1 | Implemented and verified |
| 2 | Kafka, schema registry, Postgres, pipeline, outbox, idempotent ledger | v1 | Implemented and verified |
| 3 | Pre-registration (catalog, hypotheses, thresholds, protocol), scenario triggers and resets | v1 | Implemented and verified (pre-registration frozen 2026-11-28; 18 triggers and resets run in GitHub Actions) |
| 4 | Observability, dashboards, alert rules, change feed, runbooks | v1 | Planned (M4) |
| 5 | Arms A and B | v1 | Planned (M5) |
| 6 | AI investigator (arm C) on the mock provider | v1 | Planned (M6) |
| 7 | Recovery controls | v1 | Planned (M7) |
| 8 | UI, auth, minimal automation slice, Playwright end to end | v1 | Planned (M8) |
| 9 | Benchmark | v1 | Implemented and verified (held-out run 2026-12-03; arm A NOT RUN, M5 never built; `make bench` and the Eval Harness export still planned) |
| 10 | Automation engine in full + n8n | v2 | Planned (v2) |
| 11 | Stage 9 adapter + MCP read-only tools | v2 | Planned (v2) |
| 12 | Security hardening + threat model (v1 slice: draft, SECURITY.md) | v1 slice / v2 | Planned (M8) |
| 13 | CI, IaC, cloud (v1 slice: CI only) | v1 slice / v2 | Planned (M2) |
| 14 | Game days + post-incident review | v2 | Planned (v2) |
| 15 | Handover and UAT docs | v2 | Planned (v2) |
| 16 | Portfolio package (v1 slice: README, video, case study, card) | v1 slice / v2 | Planned (M16) |
| 17 | Clean-install verification | v1 / v2 | Planned (M17) |

## Status vocabulary (spec 0.3)
These are the only statuses used in `docs/requirements-matrix.md`:
- Implemented and verified
- Implemented but unverified
- Simulated
- Documentation-only
- Manual step required
- Blocked (prerequisite)
- Deferred (reason)

Plus `Planned (M#)` for a v1 requirement no milestone has reached, and `Planned (v2)` for "what's next".

## Counts (from `docs/requirements-matrix.md`, 2026-12-03)
`tests/test_repo_guidance.py::test_status_counts_match_the_matrix` keeps this table honest. One v1 row is Deferred
(BENCH-13: held-out failing cases stay private).

| Release | Rows | Implemented and verified | Manual step required | Planned |
|---|---|---|---|---|
| v1 | 143 | 93 | 0 | 49 |
| v2 | 31 | 0 | 0 | 31 |
