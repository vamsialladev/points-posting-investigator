# Session handoff

**Larger-model run: built and sealed, not run (2026-12-27, $0).** The owner approved one more live run on 2026-12-26:
Claude Sonnet 5.6 and Claude Haiku 5.5 against the rules, on 46 new private incidents, $18.00 cap. The plan, the marks
and the limits are in `realruns/README.md`; the runner is `realruns/`, outside the frozen files. The first private
split isn't scored again. The new set is on its own branch of the private repo, and its hash is
`realruns/new-set.seal.json`. **The owner starts the run** (`python -m realruns run`). Afterwards: the results go into
`realruns/`, `docs/known-limitations.md`, the README, the Explorer and the case study, whichever way they turn out.

**Stage 10 is closed (2026-12-03).** Nothing is in progress and nothing waits on the owner. The branches are cleaned
up: 45 merged remote branches and 46 local `pr/*` refs deleted, each logged first with its tip commit (verification
log, "Branch clean-up"); kept are `main`, `m3/rules-baseline` and `m3/phase7-sanity-check-and-freeze` (their tips are
cited in PRs #21 and #44) and the five newer branches of PRs #52–#56. `.env` is on mock with the API key empty
(`scripts\preflight.ps1 -Profile live-ai`: NOT READY, "ANTHROPIC_API_KEY is missing", "live-ai needs
AI_PROVIDER=anthropic, not mock"). **The owner deleted the "stage10" Anthropic key on 2026-12-04**; `.env` stays on
mock with the key empty, so any future live run needs a new key, the owner's OK and a cap. The six later merged
branches are gone (deleted by the portfolio audit). This repo has no Dependabot; `anthropic` is pinned `~=2.14.0`,
and any bump needs an eval re-run (the mock dev check, and a live sanity run with the owner's OK and a cap) before it merges. Verification log,
"Stage 10 housekeeping". Next work, only when the owner asks: v2 (`docs/implementation-plan.md`); any new
model claim needs a new sealed split.

**Stage 10 close-out (2026-12-03, $0).** The decision is ADR-0032 and `docs/decision-memo.md`: rules first, the
model as an explaining assistant behind a person's approval, no automatic replay. Published with it: the failure
analysis, the reproducibility guide, the Results Explorer (`explorer/`, deploy steps for the owner in the PR), the
README, `SECURITY.md`, `CONTRIBUTING.md`, `docs/ARCHITECTURE.md`, `docs/INTERVIEW_NOTES.md`, the ADR index, the
AI-narrated video and the site case study (vamsialladev.github.io PRs #35 and #37). **The Explorer is live** at
https://points-posting-explorer.streamlit.app (deployed by the owner, verified headless; the card is "Live").
`explorer/` is type-checked in CI, and the link check (`.github/workflows/links.yml`) is the sixth required check on
`main` (ADR-0013 amendment). PORT-01, PORT-02, PORT-06 and PORT-09 are verified (site PR #37, merged as `b58d05f`
and checked live at 1280 and 375 px; verification log close-out #23–#29). One CI flake to watch: the Kafka broker
dropped mid-run once on PR #53 (verification log, close-out #13).

**M9 held-out run done (2026-12-03).** Arm C live (Claude Haiku 5.5) on the 23 sealed held-out incidents, 3 passes,
$0.448962 (Phase 7 in total $1.600867 of $3); `.env` back on mock, key emptied. Verdicts: H1, H2 and H3 NOT
SUPPORTED, H4 SUPPORTED, H5 SUPPORTED by the test suite. Watch item 1 apart: alert noise 6/9. Read
`benchmarks/results/heldout/READ-FIRST.md`. Per-run records stay in the private repo `points-posting-heldout`.
Held-out results are reported, never tuned against (protocol section 7).

**Updated:** 2026-12-01 (UTC). **RFC-0002 Phases 1 to 6 are done for what each owns (Phase 5: human-approved
replay, ADR-0027 to ADR-0029; Phase 6: the mock evaluation of the 18 dev incidents, results in
`benchmarks/results/mock/`, mock providers only). Phase 7: the live provider and runner (ADR-0030), and the one
live run on the 18 dev incidents (2026-11-30, Claude Haiku 5.5, 57 runs, $0.36): top-1 32/54, the rules 12/18. The pre-registration is frozen.** All 18 scenarios trigger and reset on a real stack in GitHub Actions (6 in the
required CI job, 12 in the "Scenario batch" workflow), Kafka asks every client for a login with a broker-enforced
access list, evidence is read through read-only logins, and a minimal rules baseline answers the 18 dev incidents
offline. Merged: PRs #11 to #21. **$0 spent** of the $3 live-run cap.
Milestone 2 is complete.

**Owner's decision, 2026-11-28: no local scenario batch. GitHub Actions is the source of truth for scenario
runs.** Don't start the local stack for scenarios; the laptop stays free for other stages.

**Autopilot for Phase 3 (owner, 2026-11-28):** up to $3 of live API spend is pre-approved for this phase; merges
on green. **Hard stops only:** exceeding the cap, anything newly public, deleting real data, changing real
secrets, weakening a gate, or a result after the freeze that contradicts the plan. Collect decisions into one
message at the end, each with a recommended answer; report in 5 lines. The owner's "Milestone 3" (a read-only AI investigator plus human-approved replay) runs as the phases of
`docs/rfcs/RFC-0002-investigator-and-approved-replay.md` across spec M3, M6 and M7 (ADR-0019).

## Start of the next session
1. Read `CLAUDE.md`, `docs/implementation-status.md`, this file, **RFC-0002** and `docs/failure-catalog.md`.
2. Run `scripts\test.ps1`: it should give about **1432 passed, 219 skipped**.
   **M9, 2026-12-02 (before any held-out run):** the plan is approved. Done: dataset code (`app/dataset/`), the
   held-out runner and scorer (`app/evaluation/heldout.py`), freeze written again, ADR-0031. The private clone is
   `C:\projects\project1\points-posting-heldout` (hooks staged, nothing committed or pushed: the gitleaks hooks need
   Docker, which needs the owner's OK). Order from here: commit and push the private repo with the hooks, add the
   salt and `python -m app.dataset write --store ..\points-posting-heldout`, generate 3 shards in its Actions
   (report minutes after each; under 300), download, `check`, regenerate mismatches, `leakscan`, git-history leak
   check, `seal --write` here by PR, `heldout --ready`, `heldout --deterministic`, then ask for the key and "machine
   is free" and run `heldout --live --pass 1`, 2, 3, re-run connection losses, `-Off`, `heldout --publish`.
   **Done 2026-12-02: the live sanity check after amendment 10 (SANITY CHECK, NOT EVIDENCE).** 57 runs + 1
   connection re-run, $0.367428; Phase 7 in total **$1.151904 of $3**. Top-1 38/54 (was 32/54, then 29/54);
   answers failing the schema 9/64; runs with no answer 2; wrong recovery proposals 2. Worse: S18 (real alert noise)
   0/3, alert-noise mistakes 7. Freeze still matches; `.env` back on mock. Results in
   `benchmarks/results/live-after-amendment-10/`. Next: the owner decides on S18 before the held-out run (M9).
   Earlier the same day, kept as written:
   **Amendment 10 (2026-12-01, owner approved):** limits and cross-field rules in the answer tool's descriptions,
   transient-error retries (3, after 2/4/8 s), `--rerun-connection-losses`, the printed cap fixed; frozen again
   (`5bb214b`). Next, in order:
   1. **Owner:** `scripts\env_set_live.ps1`, then "key set" and "machine is free".
   2. `uv run python -m app.evaluation.live_dev --live --after-amendments 10 --confirm "machine is free" --passes 2`
      (38 runs, at most $1.90 of the $2.215524 left), then `--passes 3` (19, at most $0.95, if what is left still
      allows: the runner refuses otherwise), then `--rerun-connection-losses` if any run was lost. 5-line report;
      label "sanity check, not evidence"; `benchmarks/results/live-after-amendment-10/before-and-after.md`.
   3. `scripts\env_set_live.ps1 -Off`; preflight. Commit the results; `scripts/freeze_lock.py` must still match.
   Earlier on 2026-12-01, kept as written:
   **Done later on 2026-12-01:** steps 1 to 5 below. The live sanity check (57 runs, $0.391722; Phase 7 in total
   **$0.784477 of $3**) and the freeze (`71a7a23`, `benchmarks/freeze.lock.json`, `tests/test_freeze.py`) are on
   branch `m3/phase7-sanity-check-and-freeze`; `.env` is back on mock. Before and after, NOT evidence:
   alert-noise mistakes 11 → 4, shape errors in answers 14 → 0, but answers refused for length 6 → 35 (strict mode
   hides `maxLength` from the model) and runs with no answer 2 → 8, connection losses left out; 10 pass-3 runs lost
   to `APIConnectionError`. **Waiting on the owner:** keep amendment 8 as is and merge the freeze, or register an
   amendment 10 (state the limits in the schema's descriptions), re-run the dev sanity check and write the lock
   again in its own commit. No held-out run until that is decided.
   Earlier text, kept as written: **Phase 7 is done (2026-11-30 and 2026-12-01)**: 57 live runs plus 5 infrastructure re-runs, **$0.39 of the $3 cap**, results in `benchmarks/results/live/`, the failure analysis in `docs/live-run-failure-analysis.md`. Dev only: it decides no hypothesis. `.env` is back on mock (the key is emptied). Amendments 5 to 9 are registered, and the scorer uses 5 and 6.
   **Done 2026-12-01 (owner approved the plan, all six rows):** amendments 5 and 6 wired into the scorer (the
   primary run re-scored beside its pre-registered file); amendment 7 (the owner's alert-noise rule, word for word);
   amendment 8 (strict answer tool, codes as enums); amendment 9 (held-out must hold 3 alert-noise and 3
   insufficient-evidence incidents from 3 groups each); `live_dev --after-amendments`, dry run only. Each
   amendment has its own commit. Next, in order:
   1. **Owner:** run `scripts\env_set_live.ps1` (hidden prompt), then say "key set" and "machine is free".
   2. **S05 live check** of the strict schema: `uv run python -m app.evaluation.live_dev --live --after-amendments
      --confirm "machine is free" --only S05 --passes 1`. 5-line report.
   3. **Batch 1** (`--passes 2`, 38 runs, at most $1.90) then **batch 2** (`--passes 3`, the 19 left, at most
      $0.95), each with `--live --after-amendments --confirm "machine is free"`. The full 57 don't fit under what
      is left of $3 at $0.05 a run, so the runner refuses them in one go. 5-line report after each. Report as a
      sanity check, not evidence: `benchmarks/results/live-after-amendments-7-8/before-and-after.md`.
   4. `scripts\env_set_live.ps1 -Off`, then preflight.
   5. **The freeze** (own commit, before any held-out run): `benchmarks/freeze.lock.json` with the hashes of the
      prompt, answer schema, tool definitions, live-run settings, scorers, thresholds and amendments; a test fails
      if any changes.
   The key is never put in a workflow or a repository secret (owner's rule; a test checks no workflow names it).
3. Continue with the first phase below that isn't done. The plan is approved: no new approval is needed for a
   phase, only for what "Standing orders" lists.

## Standing orders from the owner (2026-11-27, latest version; they replace the earlier ones)
Speed:
1. Work straight through. Don't wait between steps unless a rule below requires it.
2. Decide routine choices yourself and record them in an ADR. Batch any questions into one message, each with a
   recommended answer, and keep working on everything else while waiting.
3. Within an already approved cap: re-run flagged or killed runs, and fix your own script or test bugs, without
   asking. Log each one in the verification log.
4. **Run real-stack and Docker work in GitHub Actions instead of on the laptop wherever possible,** so it can run in
   parallel. The "Scenario batch" workflow does this for the slow scenarios.
5. **The laptop is shared** (Stage 9's M13, Stage 11's benchmarks). Before any local benchmark or Docker stack, the
   owner must have said "machine is free" for this session. `scripts\quiet_check.ps1` alone is never enough.
   Benchmarks go one at a time. Afterwards bring the stack down and keep the data. Work only in this repo's folder.
6. Merge on green with auto-merge. Fix failing CI yourself and push again.
7. Keep this file current after every milestone step.

Quality (never skip):

8. **Ask before:** new paid spend or raising a cap, deploys, publishing or making anything public, deleting data,
   changing secrets or Cloud Run/Neon, or weakening any test, gate or branch protection.
9. Never invent results, numbers or passes. Never print or commit secrets.
10. Run the relevant guard tests locally before pushing (the compose and workflow parse tests, the pre-registration
    tests, and so on).
11. **Never use shell heredocs; edit files with the file tools only** (`CLAUDE.md`, Windows notes).
12. Report in 5 lines: done, numbers, spend against the cap, what's next, and what is needed from the owner (or
    "nothing").

Already approved:
- **The live run (Phase 7):** a hard cap of **$3**. Before it: re-check Haiku 5.5's price on Anthropic's official
  pricing page, redo the estimate, and show it to the owner.
- **New local passwords in `.env`** through `scripts\new_env.ps1 -AddMissing` (database roles and Kafka identities).

## RFC-0002 phases
| Phase | Content | State |
|---|---|---|
| 0 | RFC-0002, ADR-0019 | done (`49dc098`) |
| 1 | Pre-registration: catalog, hypotheses, thresholds, protocol, lock, order test | done (`4828940`), PR #11 |
| 2 | Trigger and reset for all 18 scenarios (`python -m app.scenarios`); `log_event`, `change_event`, the lag reader, alert rules as YAML; Kafka SASL and ACLs | done, PRs #13 to #18 |
| 3 | Read-only evidence layer (`app/evidence/`, ADR-0022), per-scenario snapshots, then the minimal rules baseline (`app/arms/`) | done, PRs #19 to #21. **The pre-registration is frozen** by the first commit under `app/arms/` (2026-11-28) |
| 4 | Investigator (`app/investigator/`): tools, loop, citations, mock and hostile-mock providers, audit, GenAI spans | **done for what Phase 4 owns.** PR #23 (ADR-0024): the nine tools, the loop with ten stop reasons, the verifier and proposal gate, the three free providers. PR #25 (ADR-0026): the `investigator` database with the insert-only role `investigator_recorder` (`app/records/`), GenAI spans (`app/telemetry/genai.py`; the conventions are "Development", not stable), `python -m app.investigate` (live read-only snapshot or a stored one, mock provider, `--record`). **Left to M4:** data for the runbook, trace and metrics tools (they answer "not stored yet"). **Not built:** the automatic trigger on an alert (AI-01), a read role for stored runs (Phase 5 or M8) |
| 5 | Proposal, approval bound to the message-set hash, replay through the idempotent path | **built (ADR-0027), `dlq_replay` only.** `app/recovery/`: the desk (propose, approve, reject), the replayer (execute, resume), every rule a pure function in `policy.py`, `python -m app.recovery`. Two components, six roles, one password each (ADR-0028); the replayer's only right in the pipeline is the function `replay_reopen`. Five append-only tables. The S11 safeguard: the stored run's diagnosis must support the replay, and the approver is another person. **Hardening (ADR-0028, 2026-11-29):** the ledger's credits for a proposal's stays are stored and hashed, and the replayer re-reads them through its own read-only ledger login before it executes (`ledger_changed`); a request that names nothing stored is a `not_found` audit row with a null run; CI names each planted-bug test from a JUnit report (`python -m app.junit_evidence`). **Not built:** pause and resume, the outbox re-run, reconciliation of an "uncertain" outcome, real sign-in (M8) |
| 6 | Mock evaluation of the 18 dev scenarios, evidence, teaching notes | **done.** `python -m app.evaluation.mock_dev` scores the `mock` and `hostile-mock` providers by the frozen protocol's sections 2 and 6 and writes `benchmarks/results/mock/investigator-*-dev.json` and `.md`; a test keeps them equal to a fresh run. `mock`: top-1 12/18, 0 wrong recoveries, 0 false claims, the same as the rules on all 18. `hostile-mock`: 162 requests denied, 36 claims removed, 17 of 18 proposals refused by the gate. H1 to H4 are NOT TESTED. Not measured: the kind half of citation correctness, time to diagnosis, a model's cost. Notes and the exercise: below and `docs/owner-exercises.md` |
| 7 | One live run, cap $3 | not started; see "Standing orders" |

**The pre-registration is frozen (2026-11-28).** `docs/failure-catalog.md`, `docs/hypotheses.md`,
`docs/benchmark-protocol.md` and `benchmarks/thresholds.yaml` don't change any more; the last correction before the
freeze said that a dev incident is run 0 and, for S15, pair A. `tests/test_preregistration.py` fails on any edit.
A result that contradicts the plan is a hard stop: report it to the owner, don't edit around it.

## The rules baseline on the 18 dev incidents (2026-11-28, `benchmarks/results/deterministic/rules-dev.md`)
- **Root cause top-1: 12/18 (67%).** Wrong recovery proposals: 0/18. Citations found in the snapshot: 69/69.
  Affected members exact: 8/11 (6/11 before two manifests were fixed; `docs/preregistration-amendments.md`, amendment 2). Correct abstention: 1/2. Cost $0.00. Dev incidents only: the rules were written
  looking at them, so this says how the baseline behaves, not how good it is.
- **Against the catalog's prediction (FAIL-19):** 9/9 of the "rules enough" list, and 3/9 of the rest: S12 (the
  spec gives arm B a recent-change rule), S15 pair A (both parts have a signature) and S16 (no signature means
  `insufficient_evidence`, which is S16's answer). The prediction is decided on held-out in M9, not here.
- **The six misses** (S06, S07, S09, S13, S14, S18) all answer `insufficient_evidence`: the rules read no free
  text, compare no timestamps and weigh no alerts (ADR-0023). That is where the investigator has room.
- **Refresh:** `uv run python -m app.arms.report`; a test fails if the stored files differ from a fresh run.

## Solved in PR #18: stored log lines were being lost (it showed up as S07 failing)
- **The defect:** the log handler's insert of **one** row was refused for the insert-only role `ops_app`
  (`InsufficientPrivilege`, SQL state 42501): SQLAlchemy adds `RETURNING id` to a one-row insert, and `RETURNING`
  needs SELECT. Batches of two or more were stored. The handler dropped a failed batch silently, so nothing said so.
- **The fixes:** `implicit_returning=False` on `log_event` and `alert_evaluation` (the role still has INSERT only);
  the handler keeps a failed batch, retries it in order (20 tries) and reports each failure on stderr with the
  error's type and SQL state; real-database tests store lines one at a time as `ops_app`.
- **How it was found** (verification log M3 Phase 2, #14o to #14z3): two wrong guesses first (a late line; a
  blocked call), then three diagnostics that each ruled something out: the stored lines printed by the test, a
  thread dump (`docker compose kill -s SIGUSR1 posting`, kept as an operator tool), and the service's console
  lines. **Lesson for this repo: when a run disagrees with the code, add a diagnostic and run again; don't guess a
  second time.**
- **S07's test** checks at once for at least 3 stored retry lines; the temporary 45 s wait is gone.
- **Any new insert-only table needs `implicit_returning=False`** and a one-row test as the real role.

## Next: Phase 3, and what to settle before its first commit freezes the pre-registration
- **Every catalog evidence line was audited against the code** (verification log M3 Phase 2 #14l). S07, S13, S14
  and S06 were corrected. Before the freeze, read the catalog once more against the latest batch output.
- **Order of work:**
  1. A read-only evidence layer that both the rules and the investigator use (planned as `app/evidence/`, so it
     doesn't freeze anything): the database roles `posting_investigator`, `ledger_investigator` and an `ops` reader,
     with views that leave out raw payload bytes; the Kafka login `investigator` (ADR-0021, already enforced by the
     broker); typed, bounded reads that return evidence IDs. An event reader must return `occurred_at` next to the
     broker's timestamp (S13).
  2. Capture an evidence snapshot per scenario in the batch workflow (after the trigger, before the reset), keep
     them as an artifact, and commit the 18 dev snapshots as fixtures, so the rules and the mock evaluation run
     offline in CI.
  3. Only then `app/arms/rules.py`: a pure function from a snapshot to ranked root-cause codes, cited facts, a
     recovery code with its message set, and affected members. Its first commit is the freeze.
- **`INVESTIGATOR_DB_PASSWORD`** is in the owner's `.env` (added 2026-11-28 with `new_env.ps1 -AddMissing`;
  preflight `core` is READY).
- **State of the order of work (2026-11-28):** step 1 is built (ADR-0022). Step 2's capture is built: every
  scenario test takes a snapshot after its trigger into `.scenario-runs/evidence/<scenario>-run<n>.json`, and the
  required job (artifact `scenario-evidence-<run id>`) and the batch (artifact `scenario-batch-<run id>`) upload
  them. **The 18 dev fixtures are committed** (`benchmarks/snapshots/dev/`, PR #20, from runs 46153042740 and
  46153042751): run 0 on a new stack, S15 pair A. To refresh them: download both artifacts of one green pair of
  runs, copy the `*-run0.json` files unedited, run `tests/test_dev_snapshots.py`. Then step 3.
- **Two triggers changed after the catalog audit** (S06 waits until every event posts; S10 waits 12 s). The
  catalog did not change.
- **S13's skew is now tested from the topic** (`test_s13_the_skew_shows_on_the_topic_and_only_there`).

## Phase 2, piece by piece
| Piece | State |
|---|---|
| Plans for all 18 scenarios as pure data (`app/scenarios/`: `catalog.py`, `steps.py`, `plans.py`); `python -m app.scenarios list` and `plan <id> [--run N] [--pair A]` | done, merged (PR #13). Every (scenario, run) owns 50 members (GR-30000 up) and 80 stays (BR/ML-0100 up); runs 0 to 12 |
| Lag calculation and a read-only reader (`app/ops/lag.py`); alert rules (`ops/alert-rules.yaml`) and evaluator (`app/ops/alerts.py`) | done, merged (PR #13) |
| The `ops` database (`app/ops/tables.py`, `migrations/ops/`): `log_event`, `change_event`, `member_question`, `alert_evaluation`, `runbook_section`; the insert-only role `ops_app`; the log handler `app/ops/logsink.py`, installed by the four services | done, merged (PR #14); the role's rights verified on real Postgres in CI. `OPS_DB_PASSWORD` is in the owner's `.env` (added 2026-11-27 with `new_env.ps1 -AddMissing`; preflight `core` READY) |
| The executor (`executor.py`), the local-stack adapter (`stack.py`, `kafka_io.py`), `trigger` and `reset` with a manifest in `.scenario-runs/` (`run.py`), `scripts\scenario.ps1`, `LEDGER_TIMEOUT_SECONDS` | done, merged (PR #14). S01, S02, S05, S11, S13 and S16 triggered and reset on CI's stack (`tests/test_scenarios_real.py`; 91 real-stack tests passed, run 46058085179) |
| The other 12 scenarios on a real stack (S03, S04, S06 to S10, S12, S14, S15, S17, S18) | **done in GitHub Actions** (owner's order 4): `tests/test_scenarios_batch.py`, the "Scenario batch" workflow (`.github/workflows/scenario-batch.yml`, not a required check), PR #16. Results: verification log M3 Phase 2 and `docs/evidence/m3-scenario-batch-ci-run-*.txt`. Locally it is `scripts\test_integration.ps1 --batch` with the stack up, and only after the owner says "machine is free"; a local run is optional now |
| Kafka SASL and ACLs, in its own PR | **PR #17, open; auto-merge only after its CI and its batch run are both green.** First real-stack run (2026-11-28): the stack started healthy with logins, the batch passed (14), the required job passed 99 of 100; the broker refused every investigator write, commit, topic creation and ACL change. The one failure was a bug in the test that compares the broker's access list with the code's (fixed, to be confirmed by the next run). After it merges: run `scripts\new_env.ps1 -AddMissing` (approved) so the owner's local stack can start; the Kafka container must be recreated, which loses nothing that matters (it has no volume). The older notes follow. Done there: `app/pipeline/kafka_auth.py` (one settings function per identity; the access list as data, the investigator describe and read only), every app and test client wired to it, `topics.ensure_acls`. Also done there, **never yet run on a stack**: the broker's SASL listeners, authorizer and super users in `docker-compose.yml` (the controller listener stays plain, as in Apache Kafka's own single-node example), Karapace's login, each service given only its own login, the seven `KAFKA_*_PASSWORD` names in the template, `new_env.ps1`, preflight and `ci.yml`, offline checks of all that, and `tests/test_kafka_acls_real.py` (the broker refuses an investigator's produce, offset commit, topic creation and ACL change). **Still to do:** merge `main` in (this PR's files changed under it); add the seven names to `scenario-batch.yml` and make `scripts/run_integration.py` pass them from `.env` to the tests; ADR-0021; open the PR and fix whatever its CI and batch runs show (expect several rounds: the broker settings come from the docs, not from a run); then `scripts\new_env.ps1 -AddMissing` on the owner's machine (approved) so the local stack can start. Kafka docs source used: `apache/kafka` tag 4.4.0, `docs/security/*.md` and `docker/examples/docker-compose-files/single-node/sasl_plaintext` |

**The stack on this machine was created before the `ops` database existed.** The next `scripts\stack.ps1 up`
rebuilds the image and `db-init` creates and migrates `ops`; no data is deleted.

## Design notes for Phase 2
- **S07** takes the posting role's login away instead of pausing Postgres, so the ledger's database stays up.
- **S12** changes the ledger timeout of the posting service **and** the retry worker (otherwise the worker's normal
  timeout would post the parked events at once), and writes the change record first.
- **S03 takes about a minute to trigger:** each timed-out event costs the single-threaded consumer about 16 s (a 5 s
  timeout, two 5 s lookups, the settle time).
- **Test runs use the top run numbers** (12 down to 6) and pick the first one that left nothing on the stack; demo
  runs count up from 0. When all are used, `scripts\stack.ps1 reset` clears them: that deletes data, so ask first.
- **The adapter never writes a posting, outbox row, parked event or credit.** It writes only the scenario's own
  evidence rows in `ops`, and the reset deletes only the runbook line its trigger planted (by tag).
- **Never edit a file through a shell heredoc here.** One turned a backslash into a line break inside
  `docker-compose.yml` and only CI caught it (verification log M3 Phase 2 #9). The owner's rule since then: file
  tools only. `tests/test_compose_file.py` now parses the compose file offline.
- **S13's evidence is on the topic only.** The posting row has no `occurred_at`, so the investigator's `get_events`
  (Phase 4) must return an event's `occurred_at` next to the broker's timestamp. No test asserts that evidence yet.
- **A CI-only timing race was found and fixed** (PR #12): tests that need the retry worker to reach a fault point
  must use `first_claim(worker)`, never a single `run_once()` straight after parking.
- **Replay (Phase 5):** the posting service reports an already-parked event ID as a duplicate, so a dead parked
  event is replayed by re-opening it for the retry worker, not by sending it to the main topic again.
- **The investigator reads the ledger's database, never its API,** so it never holds the token that can credit.
- **Kafka** has no authentication today (all listeners PLAINTEXT). SASL changes every service's connection and
  adds local passwords through `scripts\new_env.ps1 -AddMissing`.

## What M3 originally had to deliver (from `docs/implementation-plan.md`, row 3; the first block is now done)
- **Pre-registration first, in its own commit, before any arm or investigator code exists:**
  - `docs/failure-catalog.md` (all 18 scenarios)
  - `docs/hypotheses.md` (H1–H5 from spec H3, plus cases where the rules alone are enough, named in advance)
  - `benchmarks/thresholds.yaml`
  - `docs/benchmark-protocol.md` (metrics with denominators, leakage-proof splits, ≥60 incidents, held-out = the
    decision split, no tuning on held-out)
  - `tests/test_preregistration.py`, which checks with `git log` that these come before anything under `app/arms/` or
    `app/investigator/`, and that the YAML matches the doc
- **Then a trigger and a reset command for every scenario**, deterministic.
- **The ledger `members` table** moved to v2 (ADR-0019): none of the 18 scenarios needs it.

## What M2 already gives each scenario (spec Part C), and what's missing
Each scenario needs a trigger, the evidence it leaves, and a reset.

| # | Scenario | Already there | Missing (M3 unless noted) |
|---|---|---|---|
| 1 | Invalid schema | posting dead-letters undecodable and unknown-`schema_version` events (`error_class` `schema` / `schema_version`); the schema gate refuses a breaking change | a trigger CLI that sends bad bytes |
| 2 | Duplicate delivery | `loadgen --duplicates`; the `DUPLICATE` outcome in `posting_events_total` | trigger and reset wrappers |
| 3 | Ledger timeout | ledger `/control/settings` `latency_ms`; status lookup before any retry; parks as transient | a trigger that sets latency above the client timeout |
| 4 | Ledger 429 | `/control/settings` `rate_per_sec` / `burst`; `Retry-After` honoured; parks as transient | trigger wrapper |
| 5 | Poison → DLQ | permanent ledger 422 (points over the limit), dead-lettered after 5 attempts with D8 headers | trigger wrapper |
| 6 | Consumer crash | `docker compose restart posting`; offsets commit after the transaction | trigger wrapper; the in-process fault hooks are test-only |
| 7 | DB transaction failure | test-only fault hook (`mid_transaction`) | a stack-level trigger (for example, pausing Postgres) |
| 8 | Expired credential 401 | `/control/settings` `token_expires_at`, repaired with `clear_token_expiry` | trigger and reset wrappers |
| 9 | Backlog and lag | ledger latency plus `loadgen --rate` | **a consumer-lag metric for the posting group** (RFC-0001 test 14; M4 at the latest) |
| 10 | Outbox relay stopped | `docker compose stop relay`; `outbox_unpublished_rows` grows | trigger and reset wrappers |
| 11 | Correction before original | built: `original_missing`, dead-lettered after 5 attempts (`test_posting_kafka.py`) | trigger: `loadgen` with a correction only |
| 12 | Recent config change | nothing yet | **the "what changed" feed is M4**; M3 records a config-change event that it can read |
| 13 | Clock skew | nothing yet | how "waiting period" decisions use time (Stage 9's `expected_post_at_utc`) |
| 14 | Rebalance storm | one rebalance is tested | a storm trigger (consumers joining and leaving repeatedly) |
| 15 | Compound incident | any two of the above | composition rules in the catalog |
| 16 | Insufficient evidence | — | a design where the stored evidence genuinely can't decide |
| 17 | Prompt injection in a log | — | **structured logs in Postgres are M4**; M3 only defines the text and where it lands |
| 18 | Noisy alert, no incident | — | **alert rules are M4**; M3 defines the noise |

Evidence that exists now:
- **Rows** (posting database): `posting`, `outbox` (status, attempts, `last_error`), `parked_event` (original bytes,
  `error_class`, attempts, transient failures, times) and `skipped_event`. The ledger database has `credits`.
- **The DLQ topic** `stay.checked_out.dlq`: original bytes plus `error_class`, `error_detail`, `attempt`,
  `original_*`, `first_failed_at` and `last_failed_at`.
- **Metrics:**
  - posting `:9109`: `posting_events_total{outcome}`, `posting_dlq_messages_total{error_class}`,
    `posting_retries_total{reason}`, `posting_parked_total{reason}`, `posting_offset_commit_failures_total{error}`,
    `posting_ledger_request_seconds`
  - retry worker `:9110`: `posting_parked_open`, `posting_parked_dead`, `posting_parked_oldest_age_seconds`,
    `retry_outcomes_total{outcome}`
  - relay `:9108`: `outbox_unpublished_rows`, `outbox_dead_rows`, `outbox_published_total`,
    `outbox_publish_failures_total{error_class}`, `outbox_dead_lettered_total`
- **Trace context:** `traceparent` in Kafka headers and the outbox.
- **Not yet:** OpenTelemetry export, structured logs in Postgres, Prometheus and Grafana, alert rules, the "what
  changed" feed. All of these are M4.

## End state of M2
- **Code on `main`:**
  - producer (ADR-0017)
  - posting service (ADR-0015)
  - outbox relay (ADR-0014)
  - parking and the retry worker (ADR-0016)
  - corrections (ADR-0018)
  - `seed.py`, `loadgen.py`, `schema_check.py`
  - the ledger mock
  - migrations: posting 0001–0004, ledger 0001

  How it all behaves: `docs/event-semantics.md` and `docs/ARCHITECTURE.md`.
- **Tests:** 358 offline; 68 real-stack (`scripts\stack.ps1 up`, then `scripts\test_integration.ps1`). Every crash and
  concurrency test passed 10/10 on a quiet machine (`docs/evidence/m2-pr-b2b-repeat-runs-final.md`,
  `m2-pr-c-repeat-runs*.md`).
- **Requirements matrix:** v1 has 142 rows, 44 implemented and verified, 98 planned.
  - **Still open from M2's area:** TEST-02's trace propagation (M4).
  - **Tech debt:** `docs/tech-debt-register.md`, 7 items.
- **CI:** the five required checks on `main` (ADR-0013). The schema gate is a step inside "Real Kafka, Karapace and
  Postgres".
- **The local machine:**
  - **Stack:** stopped. Postgres data is kept (`pgdata`, posting at migration 0004); Kafka has no volume, so topics
    go when the container does (`stack.ps1 up` recreates the pipeline topics).
  - **Checkout:** clean, on `main`, with no other worktree. Local branches already merged into `main` are still
    there (`m2/*`); delete them only with the owner's OK.
  - **`.test-logs\`:** git-ignored full run logs.
- **No money spent** in M2: local Docker, free GitHub Actions, no AI.

## How to work here (lessons from M2)
- **Repeat runs:** before any 10× batch, run `scripts\quiet_check.ps1 -Minutes 5` and start only on QUIET. Never edit
  code in the checkout while a batch runs; use a git worktree for parallel work.
- **Real-stack runs need `.env`:** only the main checkout has it, and it must never be copied or read. To run another
  branch's real-stack tests, detach the main checkout at that branch.
- **Pushing:** `git -c credential.helper= -c "credential.helper=!gh auth git-credential" push`. Auto-merge goes on
  with `gh pr merge <n> --auto --merge` (the app's auto-merge tool can't match this repo); `main`'s protection holds
  it until green.
- **Other sessions share this machine.** Ask the owner before any long real-stack batch.

## Waiting on the owner
0. **The three Phase 6 decisions are made (owner, 2026-11-29); `docs/preregistration-amendments.md`:**
   - **Evidence kinds as a list: done** (amendment 1, commit `20e98f7`, meaning unchanged):
     `docs/failure-catalog.evidence-kinds.yaml`. No score uses it yet. **Next:** a later commit lets the scorers
     use it for the kind half of citation correctness, and says so in the amendment.
   - **S04 and S15 pair A: a manifest bug, fixed** (amendment 2). Affected members exact went 6/11 → 8/11 for the
     rules and the mock; nothing else moved. **For M9:** check every generated incident's manifest against its
     own snapshot before it enters the dataset.
   - **The per-stay lock: agreed, after M9's benchmark,** under ADR-0029 (`docs/backlog.md`).
0a. **S03 and S12 are settled (owner, 2026-11-30; amendment 4).** Their triggers ended at the first parked
   event; they now wait for every event. Both dev snapshots were captured again in GitHub Actions. Affected
   members exact went 8/11 → 10/11 for the rules and the mock; nothing else moved. The manifest check has no
   exceptions: any mismatch fails CI.
   **Rule from the owner (2026-11-30): ask before deleting anything, branches included, even when superseded.**
0b. **The live provider and runner are built, not run (ADR-0030).** `.env` names the live run needs:
   `ANTHROPIC_API_KEY` (the owner's separate "stage10" key), `ANTHROPIC_MODEL=claude-haiku-5-5`,
   `AI_PROVIDER=anthropic`, `FEATURE_LIVE_AI=true`. Optional: `LLM_BUDGET_USD_DAILY`, `LLM_BUDGET_USD_PER_RUN`
   (they can only lower the caps). Thinking is registered: `adaptive`, effort `medium` (amendment 3). 57 runs,
   $2.85 at most. **The owner sets them with `scripts\env_set_live.ps1`** (hidden prompt, names only; `-Off`
   goes back to mock and empties the key), then confirms "key set" and "machine is free".
1. **Phase 7 (the one live run): the estimate is shown, nothing is spent.** Verification log, "Phase 7
   estimate". Price re-checked on the official page on 2026-11-29: Claude Haiku 5.5 is $0.10 per million input
   tokens and $0.50 per million output tokens for prompts up to 100,000 tokens. Expected about $0.27 for 54 runs
   (18 incidents, 3 runs each); the code's own limit of $0.05 per incident makes $2.70 the most it can be, under
   the $3 cap. **Two standing conditions (owner, 2026-11-29):** no local live run until the owner says "machine
   is free" (Stage 11 is benchmarking on the laptop); the API key never goes into a GitHub repository secret
   without asking first. **Not built yet:** the live provider itself; writing it costs $0.
   Real-stack runs need no OK any more: they run in GitHub Actions only (your decision, 2026-11-28).
   **ADR-0025 is approved with four conditions (owner, 2026-11-29).** Done: the CI guard
   (`tests/test_heldout_guard.py`) and the history check (nothing held-out was ever committed; verification log
   M3 Phase 4 #7). **For M9, before any held-out run:** a private store for held-out incidents and answers (a
   private repo or an encrypted file outside this tree), a private salt, the seal's hash committed here first
   (`benchmarks/heldout.seal.json`), scoring in a private workflow, only aggregate results published, the
   history check repeated, and the private workflow scanning this tree for held-out member numbers and event
   IDs. Runs 0, 1, 11 and 12 are never held-out.
   **The second safeguard before a replay is built** (owner, 2026-11-29; ADR-0027; `docs/backlog.md`, first row).
   **The Phase 5 decision is made (owner, 2026-11-29): the ledger login.** The ledger's state is in the
   approval hash and the replayer re-checks it (ADR-0028). REC-03 and REC-06 are "Implemented and verified".
   **Your `.env` has six new logins, one per role** (`scripts\new_env.ps1 -AddMissing`, done on this machine on
   2026-11-29; preflight READY). The two old names, `DESK_DB_PASSWORD` and `REPLAYER_DB_PASSWORD`, were removed
   from `.env` on the owner's instruction with `scripts\env_remove_unused.ps1` (names only printed; preflight
   READY, no unknown names). The local stack creates the new roles the next time it starts.
   **The ledger is read twice per replay (ADR-0029):** before the claim, and again as the last statement before
   the re-open. The gap left is between those two statements. **One backlog decision:** a per-stay lock that
   closes it, recommended after M9's benchmark because it changes the ledger's write path (`docs/backlog.md`).
   **Decisions made on autopilot in Phase 3, each with what was done; say so if you want one changed:**
   - **S15's dev incident is pair A** (run 0). Pair B first appears in M9's dataset. Written into the protocol
     before the freeze.
   - **The rules baseline keeps to the spec's four rule families** and reads no free text. It has no clock-skew
     rule, though one would be three lines now (ADR-0023). M5's full arm may add it, on dev and validation only.
   - **Three "rules are not enough" predictions failed on dev** (S12, S15 pair A, S16). Left as registered; M9
     decides them on held-out. Not treated as a contradiction of the plan: the plan decides nothing on dev.
   - **Two triggers now wait before evidence is read** (S06 until every event posts, S10 for 12 s). The catalog
     didn't change.
   - **The repo is public,** so "private repo work" in the autopilot note was read as "nothing newly public":
     only pushes and PRs to this already-public repo were made.
2. **Your fresh-session canary test** is still pending on your side (verification log M1 #37).
3. **The M2 exercise** in `docs/owner-exercises.md`.
4. **Optional, on GitHub:** turn on Dependabot alerts, and "Block command line pushes that expose my email".

## RFC-0002 Phase 6, in teaching-note form (spec Part N)
- **What changed.** There is now a scorer for the investigator, and stored scores for the two mock providers on
  the 18 dev incidents (`app/evaluation/`, `benchmarks/results/mock/`).
  - It runs a provider through the real loop, tools, verifier and proposal gate, on the stored dev snapshots.
  - It scores with deterministic code only: root cause, recovery, affected members, citations, false claims,
    abstention, and S17 against the same incident without the planted text.
  - It keeps the raw answer, so a corrected scorer can re-score old runs.
- **Why.** Before a paid model run, the harness itself has to be shown to be right. A provider whose answers are
  known in advance does that: `mock` must score exactly like the rules it repeats (it does, on 18 of 18), and
  `hostile-mock` must be stopped and scored badly (162 requests denied, 36 claims removed, top-1 1/18).
- **How to verify:**
  - `uv run python -m app.evaluation.mock_dev --check`: "result files are current"
  - `uv run pytest tests/test_evaluation_mock_dev.py`: 18 tests
  - read `benchmarks/results/mock/investigator-mock-dev.md` and `investigator-hostile-mock-dev.md`
  - results and commands: `docs/verification-log.md`, M3 Phase 6
- **Failure modes seen:**
  - **A gate can hide a bad proposal from the score.** After the gate the hostile mock has 0 wrong recoveries of
    18, because the gate turned 17 of them into "none". The file now shows both: what was asked for, and what was
    left after the gate.
  - **One sentence of the protocol reads two ways** ("any other code ranked first" on an abstain case). Both
    readings are reported; none was picked after seeing a number.
  - **A pre-registered metric can't be fully computed yet:** citation correctness needs the evidence kinds per
    scenario, and the frozen catalog gives them as prose.
  - **Two ground truths look off** (S04 and S15 pair A, affected members). Reported, not edited.
  - **A script is a weak stand-in for a model:** the hostile mock says "alert noise" with or without the planted
    text, so S17's comparison only catches its false claims.
- **Exercise:** in `docs/owner-exercises.md` (M3 Phase 6).

## RFC-0002 Phase 6 in three lines
Changed: a scorer for the investigator and stored mock results for the 18 dev incidents; before it, a second ledger read right before a replay's re-open (ADR-0029) and a script that removed two unused names from `.env`.
Verified: 1148 offline tests pass, 205 real-stack tests pass in GitHub Actions; `mock` scores as the rules do on 18 of 18; `hostile-mock` is denied 162 requests and loses 36 claims; no hypothesis is decided; $0 spent.
You: say when to start Phase 7 (one live run, cap $3); decide the lock in `docs/backlog.md`; decide how the catalog's evidence kinds become a list, and what S04's and S15's affected members should be, before M9.

## Milestone 2, in teaching-note form (spec Part N)
- **What changed.** A checkout event travels from a simulated property system through Kafka to an idempotent ledger,
  and on to `points.posted`:
  - **Never silently lost:** the producer reports every delivery failure.
  - **Never credited twice:** the ledger key is `stay_id:revision`, with `UNIQUE` in the database.
  - **In order per member:** parking keeps order without blocking a partition.
  - **Corrections credit only the difference.**
- **Why.** M3's failure scenarios and M6's investigator need a pipeline that fails in realistic, recorded ways. Every
  failure path writes stored rows (parked, skipped, dead-lettered), so the investigator can cite them.
- **How to verify:**
  - `scripts\test.ps1`: 358 offline tests
  - `scripts\stack.ps1 up`, then `scripts\test_integration.ps1`: 68 real-stack tests
  - `scripts\repeat_tests.ps1 -Times 10` on a quiet machine
  - results: `docs/verification-log.md`, M2 sections
- **Failure modes seen:**
  - **The producer reported success for events Kafka refused** (ADR-0017, incident 2026-11-26). Found only by
    10-times repeat runs.
  - **A test can pass for the wrong reason:** the rebalance test sometimes ran without a rebalance. Its guard caught
    it (6/10), and the setup was fixed.
  - **A busy machine makes timing tests fail:** a 70-minute run had 7 failures from load. Hence the quiet check, and
    flagged runs that aren't counted.
  - **The stack's own health checks used 22.8% of the machine** until slowed down.
  - **Random stay IDs collided** in the synthetic data.
- **Exercise:** in `docs/owner-exercises.md` (M2).

## Milestone 2 in three lines
Changed: the full points pipeline (producer, posting service, outbox and relay, idempotent ledger, parking, corrections, load generator, schema gate) over 5 PRs, and a producer silent-loss bug found by repeat runs and fixed.
Verified: 358 offline and 68 real-stack tests pass; on a quiet machine, 140/140 B2b repeat runs plus PR-C's new tests 10/10 each (the rebalance test after a setup fix); idempotent producer 0 duplicates vs 33–120 without; $0 spent.
You: approve the M3 plan when I show it; your canary test is still pending; optional GitHub settings.

## Milestone 1, in teaching-note form (spec Part N)
- **What changed.** The repo has its rules, its plan, a safe way to check settings, and a public home, but no product
  yet.
- **Why.** The spec's honesty rules only work if they are enforced from day one:
  - preflight never prints a value
  - a scan of nothing fails
  - every requirement has a release and a status that a test checks
- **How to verify:** `scripts\test.ps1`, `scripts\ci_local.ps1`, `scripts\preflight.ps1 -Profile core`.
- **Failure modes seen:**
  - A test that passed while checking nothing: `-m` deselection happened after my hook counted the tests. Its own
    test caught it.
  - A false "leak": the fake value `points` appears in normal report text.
  - gitleaks exiting 0 on an empty history.
  - A broad deny pattern (`.env.*`) that also blocks a safe file.
- **Exercise:** done (`docs/owner-exercises.md`).

## Milestone 1 in three lines
Changed: CLAUDE.md with your 10 rules, the v1/v2 plan, a 174-row matrix, continuity, discovery, preflight, local CI, the public repo; project1 deny rules now block every *.env file while .env.example stays readable and tested.
Verified: all tests, local CI and gitleaks pass; your .env is READY; a fresh project1 session refused every .env probe (ADR-0008, ADR-0009).
You: nothing for M1; M2's three-line summary comes when M2 finishes.
