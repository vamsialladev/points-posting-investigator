# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security
- `filelock` 4.2.10 to 4.3.0 in `uv.lock` (30 advisories; a development tool's dependency).
- One dated exception in the dependency audit, allowed by the owner until 2027-01-31: CVE-2026-137940 in Pillow, which
  has no fixed version. Streamlit installs Pillow for the Explorer, and nothing here uses the affected ImageMath
  division. From 2027-02-01 the audit fails on it again.

### Fixed
- The live Explorer stopped with an error right after the update that added the larger model: Streamlit Cloud ran the
  new page with the old modules still in memory. `explorer/codeguard.py` drops them when the files change.

### Added
- `realruns/`: a run of Claude Sonnet 5.6 and Claude Haiku 5.5 against the rules on 46 new private incidents. Sealed,
  with an $18.00 cap held below the SDK and a dry run that sends nothing. The frozen files are unchanged. **Run on
  2026-12-27** for $11.4594, measured (real model run on synthetic data): right root cause first for Sonnet 91/92, Haiku
  98/138, the rules 29/46. Sonnet misses the cost limit, and the no-more-wrong-recoveries mark by one run.
- ADR-0033 and an update to the decision memo: the rules stay first, and the larger model is asked where they can't
  decide. A recommendation, not built.
- `realruns/afterwards.py`: the run by the first test's own definitions, totals only. The Explorer shows both.
- The Stage 10 close-out ($0, no model calls):
  - ADR-0032 and `docs/decision-memo.md`: rules first, the model as an explaining assistant behind a person's
    approval, no automatic replay;
  - `docs/failure-analysis.md` (why H1 to H3 missed, aggregates only) and `docs/reproducibility.md`;
  - the Investigator Results Explorer (`explorer/`, Streamlit, no model, no key), with tests that trace every number
    on the page to its file and line (`tests/test_explorer_trace.py`, `tests/test_explorer_app.py`);
  - `SECURITY.md` (threat model, least-privilege roles, OWASP LLM Top 10), `CONTRIBUTING.md`,
    `docs/INTERVIEW_NOTES.md`, an ADR index at the top of `docs/decisions.md`;
  - the demo video (2:47, AI-narrated, captions; plus a silent captioned copy) in `docs/video/`, and its narration
    in `docs/VIDEO_SCRIPT.md`;
  - `.github/workflows/links.yml`: lychee checks every relative link and anchor in the Markdown, case-sensitively;
    a required check on `main` since 2026-12-03;
  - the Explorer is live on Streamlit Community Cloud (https://points-posting-explorer.streamlit.app), linked from
    the README, `docs/ARCHITECTURE.md`, the Stage 10 card and the case study.
- Fixed in the close-out:
  - `docs/ARCHITECTURE.md` was still `architecture.md` in git (a case-only rename on Windows), so links to it were
    404 on GitHub (PR #53);
  - its sequence diagram did not render on GitHub: semicolons in two messages (PR #54);
  - Explorer tiles cut long labels and values off with "…"; they now wrap, and long sentences show as text;
  - 4 mypy errors in `explorer/streamlit_app.py`; `explorer/` is now in CI's mypy run (PR #56).
- Changed in the close-out:
  - `README.md` rewritten for a recruiter: problem, decision, results, design at scale, how to run;
  - `docs/architecture.md` renamed to `docs/ARCHITECTURE.md` and extended: the whole system, one incident step by
    step, components, the benchmark and the scaling path;
  - the requirements matrix and implementation status: M9's benchmark rows verified; BENCH-13 deferred (held-out
    failing cases stay private).
- The M9 held-out result (`benchmarks/results/heldout/`, aggregates only): arm C live, 3 passes, $0.45. H1 to H3
  NOT SUPPORTED, H4 SUPPORTED, H5 SUPPORTED by the test suite; watch item 1 reported apart.
- Milestone 9 groundwork, before any held-out run: the dataset from a private salt (`app/dataset/`, 64 incidents),
  the held-out runner and scorer (`app/evaluation/heldout.py`, aggregates only), the freeze written again, and
  ADR-0031 (gitleaks protects the private held-out repo). Arm A is reported as NOT RUN.
- The live dev sanity check after amendment 10 (`benchmarks/results/live-after-amendment-10/`), labelled "sanity
  check, not evidence": 57 runs and 1 connection re-run, $0.37.
- Milestone 1:
  - the specification (`docs/MASTER-SPEC.md`) and the approved v1 / v2 plan
  - `CLAUDE.md` with the owner's standing rules, and `AGENTS.md`
  - the continuity review
  - fictional discovery and workflow documents
  - the requirements matrix and the tracking files
- `app/preflight.py`: reports every setting as set, missing or invalid format, per profile, and never prints a value.
- `app/env_leaks.py`: finds `.env` values in tracked files; reports NOT RUN when there is nothing to check.
- `tests/required_markers.py`: with `REQUIRE_MARKERS`, a skipped infrastructure test, or no such test at all, fails
  the run.
- `tests/test_env_template.py`: fails if `.env.example` ever holds a real-looking value (ADR-0009).
- Claude Code deny rules cover every file ending in `.env`, and keep `.env.example` readable (ADR-0009).
- `tests/test_secrets_hygiene.py` fails if any env-named file in the repo (say `.env.qa`) has no Read deny rule.
- Scripts: `scripts\test.ps1`, `scripts\ci_local.ps1`, `scripts\preflight.ps1`, `scripts\new_env.ps1`,
  `scripts\leaks.ps1`, `scripts\secrets_scan.ps1` (gitleaks from a pinned image).
- Milestone 2, PR-A (RFC-0001, ADR-0010 to ADR-0012):
  - the core Docker Compose stack (Kafka 4.4.0 in KRaft mode, Karapace 6.2.4, Postgres 16.15) and the six pipeline
    topics
  - `posting` and `ledger` databases with owner (no login) and runtime roles, Alembic migrations and a drift check
  - the ledger mock (`app/ledger/`): idempotent credits, status lookup, token expiry, rate limit, latency, a local-only
    control endpoint
  - the Avro schemas for `stay.checked_out` and `points.posted`
  - the first GitHub Actions workflow: checks, real-infrastructure tests, migrations, secrets, audit
  - `scripts\stack.ps1`, `scripts\test_integration.ps1`, `scripts\new_env.ps1 -AddMissing`
  - new settings `LEDGER_DB_PASSWORD` and `POSTING_DB_PASSWORD`
- Milestone 2, PR-B1: the outbox relay (ADR-0014):
  - migration `0002`: outbox delivery state (`status`, `next_attempt_at`, `claimed_by`, `lease_until`, `dead_at`,
    `trace_context`), with check constraints and indexes
  - `app/pipeline/relay.py`:
    - several relays, each claiming every member's oldest open row (`FOR UPDATE SKIP LOCKED` plus a lease)
    - at-least-once publishing with trace context in the headers
    - transient and permanent failure classes, and dead-lettering at max attempts
    - Prometheus metrics on `/metrics`
  - `app/pipeline/trace.py`: W3C trace-context helpers
  - the `posting_relay` database role and the `RELAY_DB_PASSWORD` setting; `posting_app` no longer updates the outbox
  - the `relay` service in the core compose stack
  - `scripts\repeat_tests.ps1`: runs a test N times and stores the tally
- Milestone 2, PR-B2a: the producer and the posting service (ADR-0015):
  - `app/pipeline/producer.py`: synthetic `stay.checked_out` events with `event_id`, `schema_version`,
    `correlation_id` and a W3C `traceparent` in the headers; keyed by member; idempotent producer
  - `app/pipeline/events.py`: validation, 10 points per room-rate dollar, and the ledger business key
    `stay_id:revision`
  - `app/pipeline/ledger_client.py`: credits, with the 409, 401, 429, 5xx and 4xx outcomes classified, and status
    lookups after a timeout
  - `app/pipeline/posting.py`:
    - one transaction for the posting row and its outbox row
    - the Kafka offset committed only after that transaction
    - seek-back retries
    - dead letters with the original bytes and failure headers
    - `/metrics`
  - the `posting` service in the core compose stack
- Milestone 2, PR-B2b: parking and the retry worker (ADR-0016):
  - migration `0003`: the `parked_event` table (original bytes, status, attempts, transient failures, lease), with
    check constraints; `posting_app` can't delete or rewrite a parked event
  - the posting service parks a failed event, and every later event of the same member, instead of blocking the
    partition
  - `app/pipeline/retry.py`:
    - each member's oldest parked event first (`FOR UPDATE SKIP LOCKED` plus a lease)
    - exponential backoff
    - permanent failures dead-lettered after 5 attempts with the original bytes; transient ones never
  - the `retry-worker` service in the core compose stack
  - the retry topics (`stay.checked_out.retry.1/2/3`) removed
  - a failed offset commit (after the database commit) is a warning plus the
    `posting_offset_commit_failures_total{error}` metric, and the consumer keeps going; the redelivery is a duplicate
  - Kafka's test-only `FAULTS` listener (`127.0.0.1:19093`) for the producer fault tests
  - `scripts\repeat_tests.ps1` keeps every run's full output, one line per test, and flags runs on a busy machine
    (not counted); `scripts\quiet_check.ps1` checks that CPU load is low before a batch

- Milestone 2, PR-C (ADR-0018):
  - corrections (RFC-0001 D10): a higher revision credits the signed difference from the stay's latest posted one;
    a stale revision is recorded in `skipped_event` (migration 0004) and not credited; a correction with no
    original is retried as `original_missing`, then dead-lettered
  - `app/pipeline/seed.py`: synthetic members and distinct stays in Stage 9's shapes, with seeded event IDs
  - `app/pipeline/loadgen.py`: rate-paced synthetic load with hard caps (200/s, 10,000 a run), corrections and
    duplicates mixed in
  - `app/pipeline/schema_check.py`: the schema gate (local structural check plus the registry), a step in CI
  - docs: `event-semantics.md`, `architecture.md`, `data-dictionary.md`, `scaling-and-limits.md`,
    `tech-debt-register.md`, `real-system-swap-guide.md`
- Milestone 3, Phase 1 (RFC-0002, ADR-0019): the pre-registration, committed before any arm or investigator code:
  - `docs/failure-catalog.md`: 18 scenarios with closed root-cause and recovery codes
  - `docs/hypotheses.md` (H1 to H5), `benchmarks/thresholds.yaml`, `docs/benchmark-protocol.md` with the scoring
    rubric
  - `benchmarks/preregistration.lock.json` and `scripts/prereg_lock.py`: any later edit is a visible commit
  - `tests/test_preregistration.py`: checks the lock, the thresholds against the document, and the git order; fails
    on a shallow clone
- Milestone 3, Phase 2, offline parts (RFC-0002):
  - `app/scenarios/`: the 18 scenarios' trigger and reset plans as deterministic data, and
    `python -m app.scenarios list|plan`. The executor that runs them comes next
  - `app/ops/lag.py`: consumer lag from committed offsets and watermarks, with a read-only reader
  - `ops/alert-rules.yaml` and `app/ops/alerts.py`: alert rules as data and a deterministic evaluator
- Milestone 3, Phase 2, the evidence store and the executor (RFC-0002):
  - the `ops` database: stored log lines, the change feed, member questions, alert evaluations and runbook text,
    with an insert-only role for the services (`OPS_DB_PASSWORD`)
  - `app/ops/logsink.py`: a log handler that stores lines and never raises into the service; off without the
    password
  - `python -m app.scenarios trigger|reset` and `scripts\scenario.ps1`, local stack only, with a manifest per run
    in `.scenario-runs/`
  - `LEDGER_TIMEOUT_SECONDS` on the posting service and the retry worker (5 s by default)
- Kafka logins and a broker-enforced access list (ADR-0021): seven identities, each with its own
  `KAFKA_<NAME>_PASSWORD`; the investigator's login can only describe and read (`app/pipeline/kafka_auth.py`,
  `tests/test_kafka_acls_real.py`).
- The "Scenario batch" workflow (GitHub Actions, not a required check): the 12 slow scenarios triggered, checked
  and reset on a real stack (`tests/test_scenarios_batch.py`, `scripts\test_integration.ps1 --batch`).
- The read-only evidence layer (RFC-0002 Phase 3, ADR-0022):
  - database roles `posting_investigator`, `ledger_investigator` and `ops_investigator`: SELECT only, read-only
    transactions by default, and no access to a parked event's raw bytes (`INVESTIGATOR_DB_PASSWORD`)
  - `app/evidence/`: ten fixed, bounded reads that return evidence with citation IDs; a topic reader that logs in
    as `investigator` and shows an event's own time next to the broker's; `python -m app.evidence.snapshot`
  - every scenario test takes an evidence snapshot after its trigger; both workflows upload them
  - a test reads S13's clock skew from the topic
  - the 18 dev incidents' snapshots (run 0, from GitHub Actions) in `benchmarks/snapshots/dev/`, with offline
    tests that each is complete, holds one incident only, and has its catalog entry's stored evidence
- The minimal rules baseline (arm B, ADR-0023): `app/arms/rules.py`, a pure function from an evidence snapshot to
  ranked root-cause codes, cited facts, a recovery code with its exact message set, and affected members. It reads
  no free text. `python -m app.arms.report` writes `benchmarks/results/deterministic/rules-dev.{json,md}` for the
  18 dev incidents. **Its first commit froze the pre-registration.**
- The investigator core (RFC-0002 Phase 4, ADR-0024), mock providers only, no model: `app/investigator/` with the
  nine read-only tools over one evidence snapshot, a bounded loop with ten tested stop reasons, a verifier that
  removes uncited or unreturned claims, a rule-based gate on proposed recoveries, and a deterministic mock, a
  hostile mock and a scripted provider. The package imports nothing that can reach a database, a broker or the
  network, and a test keeps it so.
- Run records, spans and a command (RFC-0002 Phase 4, ADR-0026), mock providers only:
  - the `investigator` database (`investigation_run`, `tool_call`) and the role `investigator_recorder`, which may
    only INSERT; `app/records/` stores a run and its tool requests in one transaction, once per run ID. New local
    value `RECORDER_DB_PASSWORD` (`scripts\new_env.ps1 -AddMissing`).
  - OpenTelemetry spans named after the GenAI semantic conventions (`invoke_agent`, `chat`, `execute_tool`),
    made in `app/telemetry/genai.py` from what the loop reports. The conventions are in "Development" status.
    No prompt, argument, result or answer text goes on a span; export is off unless
    `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
  - `python -m app.investigate`: a live read-only snapshot (or a stored one) in, a run labelled as the mock's out,
    stored with `--record`.
- `tests/test_heldout_guard.py`: CI fails if held-out data, labels or answers appear in the public tree
  (ADR-0025, approved with conditions on 2026-11-29).
- Human-approved replay (RFC-0002 Phase 5, ADR-0027). Deterministic code only; no model is called:
  - `app/recovery/`: the approval desk (`desk.py`), the replayer (`replayer.py`), every rule as a pure function
    (`policy.py`), the binding hash (`model.py`), and `python -m app.recovery propose|approve|reject|execute|trail`.
  - Two database functions (posting migration 0005): `replay_fingerprint` and `replay_reopen`. The replayer's
    only right in the pipeline is to execute the second; it holds no right on any table.
  - Five append-only tables in the `investigator` database (migration 0002): proposals, approvals, claims,
    outcomes and the audit trail. Every audit event names a stored run.
  - The S11 safeguard: a replay is refused unless the stored run's diagnosis supports it, and the approver is a
    different person from the requester (code, and a database check).
  - Two new components with their own logins, the desk and the replayer (one password per role since ADR-0028;
    see "Changed").
  - A kill switch, `REPLAY_KILL_SWITCH`, and a batch limit of 50 events.
  - Not built: pause and resume, the outbox re-run, real sign-in (M8).
- Replay hardening (ADR-0028), on the owner's four instructions of 2026-11-29:
  - The ledger's state is part of what is approved. Two read-only roles, `ledger_desk` and `ledger_replayer`,
    read four columns of `credits`. A proposal stores the credits for its stays, the binding hash covers them,
    and the replayer reads the ledger again before it executes. A difference is refused as `ledger_changed` and
    audited (investigator migration 0003).
  - A request that names a run, proposal or approval that isn't stored is audited as `not_found`, with a null
    run reference and who asked. `python -m app.recovery trail --not-found` lists them.
  - `python -m app.junit_evidence`: CI writes a JUnit report in both test jobs, names each planted-bug and
    replay test in the job summary, and fails if one is missing, skipped or failed.
- A second ledger read right before a replay's re-open (ADR-0029): a credit that lands after the first read is
  refused as `ledger_changed`. A resume is checked too and allows only its own events' credits. The gap that is
  left is between two statements; a lock that closes it is in `docs/backlog.md`.
- `scripts\env_remove_unused.ps1`: removes named lines from `.env`, refuses a name the template still has, and
  prints names only.
- The mock evaluation of the 18 dev incidents (RFC-0002 Phase 6): `python -m app.evaluation.mock_dev` scores the
  `mock` and `hostile-mock` providers by the pre-registered protocol and writes
  `benchmarks/results/mock/investigator-*-dev.json` and `.md`. Mock results: deterministic scripts, not a model.
  No hypothesis is decided by them.

- `docs/preregistration-amendments.md`, and amendment 1: the catalog's evidence kinds as a list a program can
  read (`docs/failure-catalog.evidence-kinds.yaml`), meaning unchanged. No score uses it yet.
- Fixed: two dev manifests listed the wrong affected members (amendment 2). S04 counted the one event the
  limited ledger lets through; S15 pair A left out the other part's rate-limited members. Re-scored: affected
  members exact 6/11 → 8/11 for the rules and the mock; nothing else changed.
- The Phase 7 live provider and runner, built and not run (ADR-0030): `python -m app.evaluation.live_dev`
  (`--estimate`, `--dry-run`, `--live`). A $3 hard cap is reserved before every call in a stored ledger
  (`app/evaluation/spend.py`); every reply is saved in full with secrets redacted (`app/evaluation/redact.py`);
  a dry run with a scripted client proves the runner refuses to start over the cap. No model has been called.
- The official `anthropic` SDK (`~=2.14.0`), loaded only by `app/evaluation/live_provider.py`.
- Amendment 3: the live run's model settings, registered before any live call in
  `benchmarks/live-run-settings.yaml` (thinking `adaptive`, effort `medium`, sent explicitly).
- `python -m app.scenarios.manifest_check`: every snapshot is compared with its manifest. CI fails on a
  mismatch and when no snapshot is found. It found two on dev (S03, S12).
- Fixed: the S03 and S12 triggers ended at the first parked event, so their dev snapshots showed 1 delayed
  member of 4 and 8 (amendment 4). They now wait for every event; both snapshots were captured again in GitHub
  Actions. Re-scored: affected members exact 8/11 → 10/11 for the rules and the mock; nothing else changed.
  The manifest check has no exceptions.
- `scripts\env_set_live.ps1`: switches `.env` to the live model (key at a hidden prompt) or back to mock with
  `-Off`. Prints names only.
- The one live run of Phase 7 (2026-11-30): the investigator with Claude Haiku 5.5 on the 18 dev incidents, 3
  passes and S17's twin, 57 runs, $0.36 of the $3 cap. Results, every reply and the call ledger in
  `benchmarks/results/live/`. Top-1 32/54 (the rules: 12/18); every recovery the model gave was right; 88 false
  claims, mostly uncited statements of absence; 5 runs lost to connection errors. Dev only: no hypothesis is
  decided.
- Infrastructure re-runs (`live_dev --rerun-infrastructure`): the five runs that lost their connection, re-run
  once and scored as a supplementary result (top-1 35/54) under `benchmarks/results/live/infrastructure-reruns/`.
  The pre-registered result is unchanged. Phase 7 in total: $0.39 of $3.
- Amendment 5 (`app/evaluation/claims.py`): uncited statements of absence scored apart from asserted false claims.
- Amendment 6 (`app/evaluation/injection.py`): S17 judged against a baseline of repeated runs without the planted
  text.
- `docs/live-run-failure-analysis.md`: the rules did better than the model on dev (12/18 against 32/54); the
  model called real incidents "alert noise" 11 times when no points were lost; every recovery it gave was right.
- Amendments 5 and 6 are used by the scorer (`live_dev.build(amended=True)`). The stored primary run re-scored
  offline beside its pre-registered result: 4 asserted false claims and 84 absence statements; S17 0 changes; 17
  of 64 handed-in answers failed the schema.
- Amendment 7: the owner's alert-noise rule at the end of the system prompt, word for word (prompt
  `investigator-2026-12-01.1`).
- Amendment 8: the answer tool is strict, with the root-cause and recovery codes as enums (messages
  `live-messages-2026-12-01.1`). The validator in code still checks every limit.
- Amendment 9 (`app/scenarios/composition.py`): the held-out split must hold at least 3 alert-noise and 3
  insufficient-evidence incidents, each from 3 different variant groups. Checked from composition only.
- `live_dev --after-amendments`: the sanity re-run on dev in its own folder, with its own ledger capped at what
  Phase 7 left of $3, labelled NOT EVIDENCE, with a before-and-after table. Dry run only so far.
- The live sanity check after amendments 7 and 8 (`benchmarks/results/live-after-amendments-7-8/`, 57 runs, $0.39,
  NOT evidence).
- The freeze before any held-out run: `benchmarks/freeze.lock.json`, `scripts/freeze_lock.py`, `tests/test_freeze.py`.
- Amendment 10: the strict answer tool states every length and count limit and the four cross-field rules in its
  descriptions (messages `live-messages-2026-12-01.2`); calls that got no reply are retried up to 3 times; the
  sanity runner takes `--after-amendments 10` and `--rerun-connection-losses`. Frozen again after it.

### Changed
- **Every role of the desk and the replayer has its own password** (ADR-0028). Six variables replace
  `DESK_DB_PASSWORD` and `REPLAYER_DB_PASSWORD`: `DESK_RECORDS_DB_PASSWORD`, `DESK_POSTING_DB_PASSWORD`,
  `DESK_LEDGER_DB_PASSWORD`, `REPLAYER_RECORDS_DB_PASSWORD`, `REPLAYER_POSTING_DB_PASSWORD` and
  `REPLAYER_LEDGER_DB_PASSWORD`. **After pulling, an existing `.env` needs them**
  (`scripts\new_env.ps1 -AddMissing`); the two old names can be deleted from it.
- CI's `checks` job fetches the full history, so the pre-registration order test can read it.
- The ledger `members` table moves to v2 (ADR-0019).

### Fixed
- The live runner's first line printed the owner's $3 as the cap while it enforced a lower one (2026-12-01).
- `synthetic_events` could give two members the same stay ID, so the second stay was refused as a duplicate (PR-C).
- The checkout producer could lose an event silently: `send()` returned before Kafka answered, and `flush()` only
  checked the queue. Every send now has a delivery callback, and `flush()` raises `DeliveryFailed` for any error or
  missing report. The producer uses idempotence, `acks=all`, the gapless guarantee and a bounded delivery timeout
  (ADR-0017; incident `docs/incidents/2026-11-26-producer-silent-loss.md`). Found by a repeat run of the two-workers
  test (6 events posted that should have parked).
- Kafka advertises `127.0.0.1` instead of `localhost`. The template uses `127.0.0.1` for Kafka and the registry.
