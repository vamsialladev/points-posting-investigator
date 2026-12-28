# Decisions (ADRs)

Each ADR uses the same headings as Stage 9: Context, Options considered, Decision, Tradeoff, Result, What would change
this decision. Updates are added as dated bullets; nothing is rewritten.

## Index

| ADR | Decision |
|---|---|
| [ADR-0001](#adr-0001-claude-code-builds-stage-10-the-specs-codex-steps-are-an-optional-exercise) | Claude Code builds Stage 10; the spec's Codex steps are an optional exercise |
| [ADR-0002](#adr-0002-release-v1-first-tier-the-rest-of-the-spec-as-v2-dropping-nothing) | Release v1 first; tier the rest of the spec as v2, dropping nothing |
| [ADR-0003](#adr-0003-reuse-stage-9s-patterns-instead-of-reinventing-them) | Reuse Stage 9's patterns instead of reinventing them |
| [ADR-0004](#adr-0004-demo-narration-is-a-generated-voice-labelled-ai-narrated-plus-an-own-voice-script) | Demo narration is a generated voice labelled "AI-narrated", plus an own-voice script |
| [ADR-0005](#adr-0005-python-312-for-every-service-javaspring-boot-stays-in-the-backlog) | Python 3.12 for every service; Java/Spring Boot stays in the backlog |
| [ADR-0006](#adr-0006-preflight-profiles-follow-stage-10s-deployment-shapes) | Preflight profiles follow Stage 10's deployment shapes |
| [ADR-0007](#adr-0007-a-check-that-scans-or-tests-nothing-fails) | A check that scans or tests nothing fails |
| [ADR-0008](#adr-0008-secret-deny-rules-also-live-at-the-project1-level-where-sessions-start) | Secret deny rules also live at the project1 level, where sessions start |
| [ADR-0009](#adr-0009-block-every-file-ending-in-env-keep-envexample-readable-and-test-that-it-stays-safe) | Block every file ending in `.env`; keep `.env.example` readable, and test that it stays safe |
| [ADR-0010](#adr-0010-adopt-rfc-0001-pipeline-outbox-idempotent-ledger-as-approved) | Adopt RFC-0001 (pipeline, outbox, idempotent ledger) as approved |
| [ADR-0011](#adr-0011-each-runtime-database-role-has-its-own-password-owner-roles-cant-log-in) | Each runtime database role has its own password; owner roles can't log in |
| [ADR-0012](#adr-0012-localhost-means-127001-for-database-connections-with-a-10-second-connect-timeout) | `localhost` means 127.0.0.1 for database connections, with a 10-second connect timeout |
| [ADR-0013](#adr-0013-main-requires-all-five-ci-checks-before-anything-merges-admins-included) | `main` requires all five CI checks before anything merges, admins included |
| [ADR-0014](#adr-0014-outbox-relay-several-relays-claim-each-members-oldest-open-row-at-least-once-delivery) | Outbox relay: several relays claim each member's oldest open row; at-least-once delivery |
| [ADR-0015](#adr-0015-posting-service-one-transaction-for-posting--outbox-offset-after-commit-the-stay-as-the-ledger-key) | Posting service: one transaction for posting + outbox, offset after commit, the stay as the ledger key |
| [ADR-0016](#adr-0016-retries-park-events-in-postgres-oldest-per-member-first-no-retry-topics) | Retries park events in Postgres, oldest per member first; no retry topics |
| [ADR-0017](#adr-0017-the-checkout-producer-reports-every-delivery-failure-idempotent-gapless-bounded-retries) | The checkout producer reports every delivery failure; idempotent, gapless, bounded retries |
| [ADR-0018](#adr-0018-corrections-credit-the-difference-through-the-same-parking-path-the-schema-gate-runs-inside-cis-integration-job) | Corrections credit the difference, through the same parking path; the schema gate runs inside CI's integration job |
| [ADR-0019](#adr-0019-adopt-rfc-0002-pre-registration-scenarios-the-read-only-investigator-and-approved-replay-as-one-program) | Adopt RFC-0002: pre-registration, scenarios, the read-only investigator and approved replay as one program |
| [ADR-0020](#adr-0020-the-slow-scenarios-run-on-a-real-stack-in-github-actions-as-a-workflow-that-is-not-a-required-check) | The slow scenarios run on a real stack in GitHub Actions, as a workflow that is not a required check |
| [ADR-0021](#adr-0021-kafka-asks-every-client-for-a-login-and-the-broker-enforces-a-per-identity-access-list) | Kafka asks every client for a login, and the broker enforces a per-identity access list |
| [ADR-0022](#adr-0022-one-read-only-evidence-layer-with-the-guarantee-in-postgres-and-the-broker-not-in-the-readers-code) | One read-only evidence layer, with the guarantee in Postgres and the broker, not in the reader's code |
| [ADR-0023](#adr-0023-the-minimal-rules-baseline-reads-structured-fields-only-and-says-insufficient-evidence-otherwise) | The minimal rules baseline reads structured fields only, and says "insufficient evidence" otherwise |
| [ADR-0024](#adr-0024-the-investigator-works-on-one-snapshot-that-was-already-read-so-it-has-nothing-to-write-with) | The investigator works on one snapshot that was already read, so it has nothing to write with |
| [ADR-0025](#adr-0025-held-out-ground-truth-must-not-be-derivable-from-the-public-repo-approved-with-conditions-2026-11-29) | Held-out ground truth must not be derivable from the public repo (approved with conditions, 2026-11-29) |
| [ADR-0026](#adr-0026-runs-are-stored-by-a-role-that-can-only-insert-and-spans-are-made-outside-the-investigator) | Runs are stored by a role that can only insert, and spans are made outside the investigator |
| [ADR-0027](#adr-0027-a-replay-is-a-bound-proposal-a-second-persons-approval-and-one-database-function) | A replay is a bound proposal, a second person's approval, and one database function |
| [ADR-0028](#adr-0028-the-ledgers-state-is-part-of-what-is-approved-one-credential-per-role-and-unknown-requests-are-audited) | The ledger's state is part of what is approved, one credential per role, and unknown requests are audited |
| [ADR-0029](#adr-0029-the-ledger-is-read-again-right-before-the-re-open-closing-the-last-gap-is-a-backlog-item) | The ledger is read again right before the re-open; closing the last gap is a backlog item |
| [ADR-0030](#adr-0030-the-live-run-a-reserve-before-every-call-a-stored-ledger-and-a-provider-outside-the-investigator-package) | The live run: a reserve before every call, a stored ledger, and a provider outside the investigator package |
| [ADR-0031](#adr-0031-the-private-held-out-repo-is-protected-by-gitleaks-because-github-secret-scanning-isnt-available-on-it-owners-decision-2026-12-02) | The private held-out repo is protected by gitleaks, because GitHub secret scanning isn't available on it (owner's decision, 2026-12-02) |
| [ADR-0032](#adr-0032-rules-first-the-model-explains-behind-a-persons-approval-no-automatic-replay-2026-12-03) | Rules first; the model explains behind a person's approval; no automatic replay (2026-12-03) |
| [ADR-0033](#adr-0033-where-the-rules-cant-decide-ask-the-larger-model-the-rules-stay-first-2026-12-27) | Where the rules can't decide, ask the larger model; the rules stay first (2026-12-27) |

## ADR-0001: Claude Code builds Stage 10; the spec's Codex steps are an optional exercise
- **Context:** `docs/MASTER-SPEC.md` names Codex as the builder: "How to use (Codex)", the Appendix A session kit and
  `AGENTS.md`. The owner is using Claude Code instead (2026-11-16).
- **Options considered:**
  1. Follow the spec literally with Codex.
  2. Claude Code builds, and every Codex step is dropped.
  3. Claude Code builds, and the Codex kit is kept as an optional exercise the owner can run.
- **Decision:** option 3.
  - `CLAUDE.md` holds the rules.
  - `AGENTS.md` (spec Appendix A, adapted) points to `CLAUDE.md`, so a Codex session follows the same standard.
  - Any Codex run is logged in `docs/verification-log.md`: task, time to a verified result, defects found, tests
    passed.
- **Tradeoff:** two guidance files must stay consistent. `tests/test_repo_guidance.py` checks that `AGENTS.md` names
  `CLAUDE.md`, the spec, the read-only AI rule and the noreply address.
- **Result:** the commit trailers and the verification log record which tool did each piece of work.
- **What would change this decision:** the owner choosing Codex for a milestone. That milestone's work would then be
  recorded as Codex's.

## ADR-0002: Release v1 first; tier the rest of the spec as v2, dropping nothing
- **Context:** standing rule 1. The spec has 17 milestones in 4 tiers. The owner asked for a v1 release (the
  investigator, the labelled incident set and benchmark, tracing, the outbox and dead-letter replay, a demo), with the
  rest marked as v2.
- **Options considered:**
  1. Build all 17 milestones in order before any release.
  2. v1 = spec Tier 1 (M1–9) only, with no demo.
  3. v1 = Tier 1, plus a minimal automation slice (needed for the alert → incident → investigation demo flow), plus
     the CI part of M13, the draft threat model of M12, and the README, video and case study of M16, plus M17 on the
     v1 scope.
- **Decision:** option 3 (`docs/implementation-plan.md`). Every spec requirement has a row with `Release: v1|v2` in
  `docs/requirements-matrix.md`.
- **Change made during the owner's review (2026-11-16):** the first draft put the hypotheses and thresholds in M9,
  after arms A and B (M5). The owner's checklist asked for them to be committed **before any arm or investigator
  code**, as in Stage 9. They now sit in M3, with the failure catalog and a benchmark protocol (BENCH-07).
  `tests/test_preregistration.py` will check the commit order.
- **Tradeoff:**
  - v1 has no n8n, no ticketing mocks, no Stage 9 write-back, no cloud and no drills. The case study must say so.
  - The minimal automation slice is built in M8, and M10 extends it, so its design must leave room for the circuit
    breaker and the notifications.
- **Result:** v1 can ship and be shown honestly. v2 has a written list.
- **What would change this decision:** the owner moving an item between releases; this ADR gets an update.

## ADR-0003: Reuse Stage 9's patterns instead of reinventing them
- **Context:** Stage 9 already solved preflight, secrets hygiene, local CI, write-path safety, the benchmark method and
  the purpose lenses (`docs/continuity.md` §6).
- **Options considered:**
  1. Write fresh versions.
  2. Import Stage 9 as a library.
  3. Port the patterns, with attribution and adaptations recorded.
- **Decision:** option 3. Stage 9 is an application, not a library, and its domain differs (loyalty cases vs posting
  incidents). A dependency would couple the two releases. What M1 ported:
  - `app/preflight.py` and its tests
  - `app/env_leaks.py`, with the rule-7 fix in ADR-0007
  - `.claude/settings.json` deny rules
  - `.gitignore` / `.dockerignore` / `.gitattributes`
  - `.pre-commit-config.yaml`
  - `scripts\test.ps1` and `scripts\ci_local.ps1`
  - the tracking-file formats and the purpose lenses

  Later milestones port Stage 9's write-path pattern (RFC-0001: HMAC binding, stable keys, reconciliation), its
  freeze and pre-registration tests, and its scrubbing trace exporter.
- **Tradeoff:** a fix in one copy doesn't reach the other. A pattern used by three or more stages becomes a candidate
  for `hotel-ai-platform` (backlog).
- **Result:** M1's setup reused these files directly, and Stage 9's known gaps were fixed on the way in (ADR-0007).
- **What would change this decision:** a third stage needing the same code; then extract it into `hotel-ai-platform`.

## ADR-0004: Demo narration is a generated voice labelled "AI-narrated", plus an own-voice script
- **Context:** spec Part O asks for a first-person narration script "I record myself" and says never to use a
  synthetic voice imitating the owner. The owner's standing rule 9 asks for a narrated video with the generated voice
  labelled. The portfolio rules (`CLAUDE.md` §18 at the portfolio level, changed 2026-10-25) allow AI narration only if
  it sounds natural and is labelled.
- **Options considered:**
  1. Owner's voice only.
  2. Generated voice only.
  3. A generated, non-imitating voice, labelled, plus the owner's first-person script, captions and a silent
     captioned version.
- **Decision:** option 3. The voice is the video kit's Kokoro voice, not a clone. Labels use the site's exact wording
  ("AI-narrated"; "Narrated with a generated voice; captions included."). `docs/VIDEO_SCRIPT.md` is written so the
  owner's recording can replace it.
- **Tradeoff:** a generated voice is less personal.
- **Result:** planned for M16.
- **What would change this decision:** the owner recording their own voice, which then replaces the generated one.

## ADR-0005: Python 3.12 for every service; Java/Spring Boot stays in the backlog
- **Context:** spec 0.4.
- **Options considered:**
  1. A Java posting service to show the owner's Java background.
  2. Python everywhere.
- **Decision:** Python 3.12 everywhere (`requires-python = ">=3.12,<3.13"`). A Java posting service is a backlog
  idea.
- **Tradeoff:** the portfolio's Java and distributed-systems story isn't shown in code here.
- **Result:** one toolchain (uv, ruff, mypy, pytest) for every service.
- **What would change this decision:** the owner approving the backlog item.

## ADR-0006: Preflight profiles follow Stage 10's deployment shapes
- **Context:** Stage 9's profiles (portfolio, live-model, staging, approved…) fit a FastAPI app with an OIDC option.
  Stage 10 has a different set of moving parts: Kafka, observability, n8n, the Stage 9 adapter and AWS.
- **Options considered:**
  1. Keep Stage 9's profile names.
  2. One profile per Compose profile and per optional integration.
- **Decision:** option 2: `core`, `observability`, `automation`, `live-ai`, `stage9-adapter`, `deploy`. Overlays accept
  `APP_PROFILE=core`. The checks:
  - `live-ai` is never ready without both budget caps set.
  - Every profile refuses long-lived AWS keys (`AWS_ACCESS_KEY_ID` and friends) by name: SSO only.
  - `deploy` refuses local hosts, debug logging, and default, test or short secrets.
  - A live provider without `FEATURE_LIVE_AI=true`, or the reverse, is a problem, so the two can't silently disagree.
  - `LOG_LEVEL` is added to Appendix B's names.
- **Tradeoff:** six profiles to keep tested. `tests/test_preflight.py` covers each.
- **Result:** `scripts\preflight.ps1 -Profile core` reports set / missing per name and never a value
  (`tests/test_preflight.py::test_output_never_contains_values`, over every profile, as text and JSON).
- **What would change this decision:** a new integration; it gets its own profile.

## ADR-0007: A check that scans or tests nothing fails
- **Context:** standing rule 7. Stage 9's `app/env_leaks.py` exits 0 when there is no `.env` (its own test,
  `test_cli_without_env_file`), so it passes having checked nothing. Stage 9's `REQUIRE_BROWSER` guard covers only
  browser tests.
- **Options considered:**
  1. Keep Stage 9's behaviour.
  2. Make each scanner fail on empty input, and generalise the skip guard to any marker.
- **Decision:** option 2.
  - `app/env_leaks.py` returns **NOT RUN (exit 3)** when there's no `.env`, no secret values in it, or no tracked
    files.
  - `scripts\secrets_scan.ps1` fails unless gitleaks reports scanning at least one commit.
  - `tests/required_markers.py`: with `REQUIRE_MARKERS=postgres,kafka,browser`, a skipped test with a required marker
    is a failure, and so is a session that selected none.
  - pytest's "no tests collected" (exit 5) already fails `scripts\test.ps1`.
- **Tradeoff:** a laptop without `.env` sees `scripts\leaks.ps1` fail. That is the intended signal (NOT RUN, with the
  reason), and CI doesn't run it (CI has no `.env`; gitleaks covers CI).
- **Result:** the guard's own test caught a bug in its first version. Counting at `pytest_collection_modifyitems`
  happened before `-m` deselection, so `-m "not postgres"` stayed green. The count moved to
  `pytest_collection_finish` (`tests/test_required_markers.py::test_deselecting_every_required_test_fails_too`).
- **Update (2026-11-16):** gitleaks v8.30.1 on a repository with no commits prints "0 commits scanned … no leaks
  found" and **exits 0** (verification log, M1 #13). gitleaks alone would report a pass that scanned nothing; the
  script's count check is what fails it.
- **What would change this decision:** nothing foreseen. It is a standing rule.

## ADR-0008: Secret deny rules also live at the project1 level, where sessions start
- **Context:** the owner starts Claude Code sessions in `C:\projects\project1`, not inside this repo (2026-11-16).
  This repo's `.claude/settings.json` may then not apply, so a session could read `.env` here or in any other project.
- **Options considered:**
  1. Keep the rules only in each repo, and ask the owner to start sessions inside the repo.
  2. Put them in the user-level settings (`~/.claude/settings.json`), so they apply everywhere on the machine.
  3. Add equivalent rules to `C:\projects\project1\.claude\settings.json`, covering every project under project1.
- **Decision:** option 3, with the owner's permission.
  - The file was created (none existed). The existing `settings.local.json` (allow rules only) was left untouched.
  - It holds 206 deny rules:
    - `Read`, `Edit` and `Write` of `.env`, `.env.*`, `secrets/**`, `.secrets/**`, `*.pem`, `*.key`, `*.p12`,
      `*.pfx`, `id_rsa*`, `id_ed25519*` and `secrets.toml`, at the root and at any depth (`./**/`)
    - shell reads of the same names through `cat`, `type`, `Get-Content`, `gc`, `more`, `less`, `head`, `tail`,
      `Select-String` and `findstr`, in both Bash and PowerShell forms
  - The file sits outside every repo and is not committed (project1 is not a Git repository). This repo's own
    `.claude/settings.json` stays, for sessions started here.
- **Tradeoff:**
  - **`.env.*` also matches `.env.example`**, so Claude Code can no longer read or edit any project's template under
    project1 (probe 21 below). Deny rules can't be excepted; keeping the template readable means replacing `.env.*`
    with named variants (`.env.local`, `.env.bak`, `.env.production`…), at the cost of missing an unforeseen name.
    Waiting on the owner's choice.
  - Shell-pattern rules match command text. A reader not on the list, or a script that opens the file itself (for
    example Python), isn't blocked. The rules are a guard against mistakes, not a sandbox.
- **Result:** checked from this session (started in `C:\projects\project1`) right after the file was written:
  - `Read` of `C:\projects\project1\deny-canary\.env`: refused ("denied by your permission settings")
  - `Get-Content` of the same path: refused
  - `Read` of this repo's `.env.example`: refused

  The canary file was never created: the command that would have created it was blocked too. So the rules matched on
  the path alone, and no real `.env` was ever opened. Verification log, M1 #19–#22.
- **Update (2026-11-17):** the `.env.example` tradeoff is resolved by ADR-0009: named variants replace `.env.*`, and
  `*.env` is added.
- **What would change this decision:** the owner preferring machine-wide rules (option 2), or starting sessions inside
  each repo.

## ADR-0009: Block every file ending in `.env`; keep `.env.example` readable, and test that it stays safe
- **Context:** a fresh session started in `C:\projects\project1` (2026-11-17) refused all three probes of a `.env`.
  But a Read of `deny-canary\prod.env` **was not** refused: it reached the filesystem ("File does not exist"). The
  file rules matched `.env` and `.env.*` only, so `prod.env` or `deny-canary.env` was open to Read, Edit and Write.
  Only the shell rules (`*.env`) covered them. Separately, `.env.*` also blocked the safe `.env.example` everywhere
  (ADR-0008). The owner asked to close the first gap, keep the template readable, and test that the template never
  holds a real-looking value.
- **Options considered:**
  1. Keep `.env.*` and add `*.env`: closes the gap, but every template stays unreadable.
  2. An exclusion glob such as `.env.[!e]*`: unclear in Claude Code's matcher, and it also opens `.env.enc` or
     `.env.edge`.
  3. Named variants instead of `.env.*`, plus `*.env`, plus a test that the template is safe to read.
- **Decision:** option 3.
  - **project1** (`C:\projects\project1\.claude\settings.json`, outside every repo): Read, Edit and Write of `*.env`
    and of `.env.local/.development/.dev/.staging/.stage/.production/.prod/.test/.testing/.ci/.live/.preview/.docker/
    .secret/.secrets/.bak/.backup/.old/.orig/.save/.copy/.tmp`, plus `.env.*.local`, `.env*.bak`, `.env*.backup`,
    `.env*.old` and `.env*~`, at the root and any depth. The six broad `.env.*` file rules were removed; nothing else
    was. 206 → 368 rules: 228 file rules, 140 shell rules.
  - **Shell reads keep the broad `*.env.*`**, so `Get-Content .env.example` is still refused. The Read tool is how
    templates are read and edited, and a shell rule that is too broad fails safe.
  - **This repo's** `.claude/settings.json` gets `*.env` for Read, Edit and Write. It never had `.env.*`.
  - **New tests:**
    - `tests/test_env_template.py`: `.env.example` holds no real-looking value. Two layers:
      - secret shapes anywhere in the file, comments included: Anthropic, GitHub, AWS and Slack credentials, private
        keys, a password written into a URL, JWTs
      - any value for a secret variable, or a random-looking credential

      Its detector is tested first on 10 planted fakes and 7 safe defaults. The fakes are split with `+`, so no
      scanner sees a whole credential in the source.
    - `tests/test_secrets_hygiene.py`: the repo's rules cover `*.env` for all three tools, and no file rule matches
      `.env.example` (checked with a glob matcher that is itself tested on known answers).
- **Tradeoff:**
  - A secret file named with an unlisted variant (say `.env.qa`) is open to the Read tool. It is still refused to the
    shell readers.
  - Files ending in `.env` that hold no secret are blocked too. Stage 9's `config/environments/*.env` is an example,
    but Stage 9 is read-only here anyway.
- **Result:** verification log, M1 #25–#33. Before the change, `prod.env` was not refused; after it, `prod.env`,
  `deny-canary.env` and `.env.local` were refused to Read, and Write of `prod.env` was refused. `.env.example` reads
  normally. The project1 file was checked with the same tested matcher: 228 file rules, none matches `.env.example`,
  and every listed secret name is matched.
- **What would change this decision:** a new env-file naming habit (add the variant), or Claude Code adding
  exception rules (go back to `.env.*` with an exception for `.env.example`).
- **Update (2026-11-17, owner's request):** the unlisted-variant gap is now detected. Two tests in
  `tests/test_secrets_hygiene.py` walk the repo (tracked, untracked and ignored files; names only, nothing opened):
  - one fails if any `.env`, `.env.*` or `*.env` file other than `.env.example` has no matching Read rule in this
    repo's settings
  - the other runs the same check against the project1 rules, locally (CI has no project1 file, so it skips there)

  A third test plants empty files in a temporary folder to prove the check fails on an uncovered `.env.qa`. The gap
  is caught when such a file exists and the tests run, not the moment the file is created.

## ADR-0010: Adopt RFC-0001 (pipeline, outbox, idempotent ledger) as approved
- **Context:** Milestone 2 is design-heavy (standing rule 2). `docs/rfcs/RFC-0001-pipeline-outbox-ledger.md` set out
  twelve choices, D1 to D12, with an approval checklist. The owner approved it as written on 2026-11-17.
- **Options considered:** the alternatives in each D of the RFC (Redpanda; `aiokafka`; Confluent Schema Registry or
  Apicurio; JSON Schema; outbox-first crediting; several relays; testcontainers).
- **Decision:** the RFC's recommendations, D1 to D12. Pinned on the build day:
  - images: `apache/kafka:4.4.0`, `ghcr.io/aiven-open/karapace:6.2.4`, `postgres:16.15-alpine`,
    `python:3.12.16-slim`, `ghcr.io/astral-sh/uv:0.13.5`
  - packages: `confluent-kafka` 2.16.1, `fastapi` 0.162.7, `sqlalchemy` 2.1.9, `psycopg` 3.3.9, `alembic` 1.20.1
  - actions: pinned to full commit SHAs
- **Tradeoff:** the RFC's main risk, Karapace against `confluent-kafka`'s registry client, could only be checked by
  building. And the RFC said Karapace's image was lighter than Confluent's, which I hadn't checked: the Karapace image is
  1.72 GB. The choice stands on the licence and the matching API, not on size.
- **Result:** delivered in three PRs. PR-A (the stack, the ledger mock, CI): an Avro event round-trips through Kafka
  and Karapace unchanged, and the registry enforces `BACKWARD_TRANSITIVE` (verification log, M2). Differences while
  building are in the RFC's "Differences while building" and in ADR-0011 and ADR-0012.
- **What would change this decision:** the RFC's own list (Kafka can't run on the owner's machine; the owner prefers
  Confluent's registry; the relay becomes a bottleneck).

## ADR-0011: Each runtime database role has its own password; owner roles can't log in
- **Context:** RFC-0001 D9 gives each database an owner role and a runtime role, but didn't say how a service gets
  its password. While building, the first idea was to derive each password from the Postgres superuser password (an
  HMAC, as Stage 9's demo launcher does). That would give every service the superuser password.
- **Options considered:**
  1. Derive role passwords from the superuser password: no new settings, but every service could log in as superuser.
  2. A separate password per runtime role in `.env` (`LEDGER_DB_PASSWORD`, `POSTING_DB_PASSWORD`), and owner roles
     with NOLOGIN: migrations run as the superuser under `SET ROLE <owner>`.
  3. One shared runtime password.
- **Decision:** option 2. Services get only their runtime role's password. The bootstrap revokes and re-grants every
  runtime right from one list (`app.db.roles.GRANTS`), so the rights are always exactly the listed ones.
  `scripts\new_env.ps1 -AddMissing` adds the two new values to an existing `.env` without touching anything else.
- **Tradeoff:** two more local secrets, and the owner's existing `.env` needed them. Claude Code ran `-AddMissing` on
  it after testing it on a throwaway copy; no value was printed.
- **Result:** tested on real Postgres, as the real roles:
  - the ledger's runtime role can't UPDATE, DELETE, TRUNCATE or DROP a credit
  - owner roles can't log in
  - a runtime role can't reach the other database
  - a rotated password locks out the old one

  See the verification log, M2.
- **What would change this decision:** a secret manager (v2 deployment) issuing short-lived database credentials.

## ADR-0012: `localhost` means 127.0.0.1 for database connections, with a 10-second connect timeout
- **Context:** the first integration run hung for 10 minutes. A stack dump showed libpq waiting in the connection
  setup. On this Windows machine `localhost` resolves to `::1` first. Docker Desktop accepted that connection and
  never answered, and libpq had no timeout.
- **Options considered:**
  1. Change `.env.example` to `127.0.0.1`: fixes new setups, not the owner's existing `.env`.
  2. Bind the stack to `::1` as well.
  3. Map `localhost` to `127.0.0.1` in one function (`app.db.roles.loopback`), and set `connect_timeout=10` on every
     connection.
- **Decision:** option 3. The stack binds 127.0.0.1 only, so the IPv4 address is the one that works. The timeout means
  a connection fails in 10 s instead of hanging.
- **Tradeoff:** a host name is rewritten in code. That is visible, tested (`tests/test_db_offline.py`), and limited to
  `localhost`.
- **Result:** the Postgres tests went from a 10-minute hang to 26 passing in 9 s. A probe recorded the cause:
  `127.0.0.1` connected at once, while `localhost` took 5.0 s with a 5 s timeout.
- **What would change this decision:** the stack binding IPv6 as well, or a deployment where `localhost` isn't the
  Docker host.

## ADR-0013: `main` requires all five CI checks before anything merges, admins included
- **Context:** standing rule 6 is "merge only when CI is green". On 2026-11-18 I enabled GitHub auto-merge on PR #2,
  expecting it to wait for CI. `main` had no required checks, so auto-merge had nothing to wait for. PR #2 merged at
  once, **before its CI ran**, and its CI then **failed**: a flaky assertion in the ledger race test (verification
  log, M2 #19–#21). The rule had relied on me checking by hand, and the one time I relied on a tool, the tool didn't
  check.
- **Options considered:**
  1. Keep merging by hand after reading `gh pr checks`, and never use auto-merge.
  2. Branch protection on `main` that requires the five CI jobs and an up-to-date branch, for admins too, with no force
     pushes and no deletion.
  3. A repository ruleset with the same rules.
- **Decision:** option 2, with the owner's OK (2026-11-18). The required checks:
  - Lint, types, offline tests
  - Real Kafka, Karapace and Postgres
  - Migrations round trip and drift check
  - Secret scan of the full history
  - Known vulnerabilities in the locked dependencies
- **Tradeoff:** a new or renamed CI job must be added to the protection, or a renamed one will block every merge. The
  owner can't merge around a red check either: that's the point, and it is reversible in the repository settings.
- **Result:** shown on PR #4, the fix for the flaky test (verification log, M2 #24):
  - while its checks ran, GitHub reported `mergeStateStatus: BLOCKED`
  - auto-merge, enabled with `--merge`, stayed armed and waited

  No merge was attempted before the checks finished, not even as a test: the auto-mode classifier refused that
  command, rightly.
- **What would change this decision:** a second contributor (then add required reviews), or moving to rulesets for
  several branches.
- **Amendment (2026-12-03, the owner's call):** a sixth required check, "Repo links (offline, case-sensitive)"
  (`.github/workflows/links.yml`), after a case-only rename left `docs/ARCHITECTURE.md` a 404 on GitHub (verification
  log, close-out #12). The title keeps "five" so existing links to this ADR still resolve.

## ADR-0014: Outbox relay: several relays claim each member's oldest open row; at-least-once delivery
- **Context:** M2's second PR publishes committed outbox rows to Kafka. It must stay correct when a relay crashes,
  retries or runs twice, keep one member's events in order, survive a Kafka outage, and dead-letter poison without
  blocking anyone else. The owner approved the plan on 2026-11-22, including four changes to RFC-0001:
  1. The ledger stays a separate system of record. What shares one Postgres transaction is the posting row and its
     outbox row (PR-B2), not the ledger write.
  2. Several relays, replacing D6's single active relay.
  3. A separate `posting_relay` database role.
  4. Consumer-side retry topics stay in PR-C.
- **Options considered:**
  1. One active relay behind an advisory lock (RFC-0001 D6). Order is trivially kept, but there's no parallelism,
     and failover waits on the lock.
  2. Several relays with plain `FOR UPDATE SKIP LOCKED`. Rows are never claimed twice, but two relays can publish the
     same member's rows 1 and 2 in the wrong order.
  3. Several relays, each holding a lease on a hash bucket of members. Order is kept, but bucket leases, rebalancing
     and skew add moving parts.
  4. Several relays with `FOR UPDATE SKIP LOCKED`, where only the **oldest open row of each member** is claimable
     (`NOT EXISTS` an older `pending`/`in_flight` row with the same key), with a lease on each claim.
- **Decision:** option 4, with these parts:
  - **Delivery state on the outbox row** (migration 0002):
    - `status` (`pending`, `in_flight`, `published`, `dead`)
    - `next_attempt_at`, `claimed_by`, `lease_until`, `dead_at`
    - `trace_context`
    - check constraints that tie each status to its timestamp
  - **Marking:** only while the relay still holds the claim (`claimed_by` and `in_flight`).
  - **At least once:** a crash after publishing and before marking means another relay publishes the row again
    after the lease. `points.posted` readers dedupe on `event_id`, which is fixed when the row is written. Nothing
    that reads `points.posted` writes to the ledger.
  - **Failure classes:**
    - Transient (broker unreachable, delivery timeout, full queue): retried after a short jittered delay. Never
      counted, so an outage doesn't dead-letter good messages. While the broker is unreachable the relay doesn't
      claim at all.
    - Permanent (serialization, message too large, unknown): exponential backoff, then `dead` at `max_attempts` (5).
      A dead row unblocks its member's later rows. Dead rows are never replayed automatically; replay is M7, with
      approval.
  - **Trace context:** W3C `traceparent`/`tracestate`, through a small helper until M4's OpenTelemetry.
  - **Metrics on `/metrics`:**
    - `outbox_oldest_unpublished_age_seconds` (lag)
    - `outbox_unpublished_rows`
    - `outbox_dead_rows`
    - `outbox_publish_failures_total{error_class}`
    - `outbox_published_total`
    - `outbox_dead_lettered_total`

    Alert rules are code in M4 (OBS-05).
  - **The `posting_relay` role:**
    - can read the outbox
    - can update only the delivery columns
    - can't insert, delete or rewrite a message
    - can't read `posting`

    `posting_app` no longer updates the outbox at all.
- **Tradeoff:**
  - **One member has one message in flight at a time,** so per-member throughput is one message per cycle. That's
    fine for loyalty postings, which are sparse per member, and a real limit for a hot key.
  - **The claim's `NOT EXISTS`** reads the member's open rows. An index (`outbox_open_by_key_idx`) serves it.
  - **Stats scan the outbox** each cycle. That's fine at demo scale; a real one needs a retention job.
  - **Transient retries use a fixed short delay,** not a growing one. The broker check is what stops the relay
    hammering during an outage.
  - **One more local secret** (`RELAY_DB_PASSWORD`).
- **Result:** verification log, M2 PR-B1. The tests run against real Postgres and Kafka. The crash and concurrency
  tests were each run 10 times (`docs/evidence/m2-pr-b1-repeat-runs-first.md`, `m2-pr-b1-repeat-runs-outage.md`).
  Found while building: Kafka advertised `localhost`, so every new client spent 2 s on IPv6 first. It now advertises
  `127.0.0.1` (same cause as ADR-0012).
- **What would change this decision:** a hot member needing more than one message in flight (then partition-scoped
  leases, option 3), or a broker-side transactional producer if the outbox moved into Kafka itself.

## ADR-0015: Posting service: one transaction for posting + outbox, offset after commit, the stay as the ledger key
- **Context:** M2 PR-B2a builds the posting service. It must never post an event twice, whatever repeats, races or
  crashes. Either both rows (posting and outbox) are written or neither, and an offset must never be committed for
  work that didn't commit. The ledger is a separate system of record with its own database (spec B1.3; approved
  2026-11-22), so it can't share a Postgres transaction with the posting service. The owner approved the B2 plan on
  2026-11-23, with four changes to RFC-0001.
- **Options considered:**
  1. **Transaction boundary:**
     - (a) A distributed transaction across the ledger and the posting database. Not available: the ledger is an
       HTTP service.
     - (b) Write posting + outbox first, then credit from a worker. That adds a second outbox (RFC-0001 D5).
     - (c) Credit the ledger idempotently, then one transaction for posting + outbox.
  2. **Offsets:**
     - (a) Auto-commit. It can commit an offset before the database commits, which loses the event on a crash.
     - (b) Commit before processing: at most once.
     - (c) Commit synchronously, after the database commit: at least once.
  3. **The ledger key:**
     - (a) `event_id` (the RFC's D5)
     - (b) the business key `stay_id:revision`
- **Decision:** 1(c), 2(c), 3(b).
  - **The single transaction:**
    - `INSERT posting … ON CONFLICT DO NOTHING RETURNING`
    - only if a row came back, `INSERT outbox` (with the trace context)
    - a failure anywhere rolls both back
  - **Offsets:**
    - auto-commit and auto offset store are off
    - after the transaction, the consumer commits exactly that message synchronously
    - on a database failure, a dead-letter delivery failure, or (B2a only) a transient ledger failure, it commits
      nothing, seeks back to the same message, and retries after a growing, jittered wait
  - **Idempotency:**
    - **event_id:** the posting row's primary key, and the consumer's first check
    - **Ledger key `stay_id:revision`:** one credit per stay revision, whatever event ID it arrives under
    - **The backstop:** `UNIQUE(stay_id, revision)` on the posting row
  - **Dead letters:** an event that can never post goes to the DLQ topic, with its original bytes and RFC-0001 D8's
    headers, and only then is its offset committed. That covers an event that is undecodable, has an unknown schema
    version, has a bad field, is a correction (until PR-C), or gets a ledger 409 or other 4xx (until B2b counts
    attempts).
  - **Trace context:**
    - the producer starts a W3C trace
    - the posting service stores a child span on the outbox row
    - the relay (ADR-0014) sends a child of that in the `points.posted` headers
- **Tradeoff:**
  - **The ledger is credited before the transaction,** so a crash in between leaves a credit with no posting row
    until redelivery. Redelivery gets the same entry back (the key), then writes the rows. A credit without a
    posting is the one state the ledger can be in temporarily; it never has two credits.
  - **Seeking back blocks that partition** while the database (or, in B2a, the ledger) is down. Every member on the
    partition waits. B2b parks ledger failures so only the affected member waits.
  - **The business key means a genuinely new stay must have a new stay ID or revision.** That's the business rule
    anyway.
- **Result:** verification log, M2 PR-B2a; repeat runs in `docs/evidence/m2-pr-b2a-repeat-runs.md`. Building found
  one test-data mistake: the same stay ID for two members. The service rightly refused the second credit, and the
  test was fixed.
- **What would change this decision:** a ledger that can join a transaction (unlikely for a system of record), or
  corrections (PR-C) needing their own key rule (`stay_id:revision` already separates revisions).

## ADR-0016: Retries park events in Postgres, oldest per member first; no retry topics
- **Context:** in B2a, a transient ledger failure blocked its partition, because the consumer sought back to the same
  message. A permanent refusal was dead-lettered at the first attempt. The owner asked for:
  - retries with backoff, then dead-lettering after max attempts, without blocking the partition
  - per-member order held under retries

  RFC-0001 D8 planned retry topics. They don't keep order: while event 1 waits in a retry topic, event 2 of the same
  member is processed. The owner approved the B2b plan on 2026-11-26.
- **Options considered:**
  1. Retry topics (D8). The partition isn't blocked, but per-member order is lost.
  2. Seek back in place (B2a). Order is kept, but the whole partition is blocked.
  3. Retry topics plus a "member is parked" marker that forces later events into the retry topic too. Order is
     kept, but the marker and the topics have to agree across two systems.
  4. A Postgres parking table:
     - a failed event is parked
     - later events of a member with open parked events are parked behind it
     - a retry worker claims only each member's oldest open parked event, with `FOR UPDATE SKIP LOCKED` and a lease
       (B1's relay pattern)
- **Decision:** option 4.
  - **The parking table, `parked_event`** (migration 0003):
    - it keeps the original bytes, key and headers, and where the event came from
    - its status is `pending`, `in_flight`, `done` or `dead`
    - `attempts` counts permanent failures; `transient_failures` counts the rest
    - there's a lease, with first and last failure times
    - checks tie each status to its timestamp
    - `posting_app` can't delete a parked event or rewrite its bytes
  - **Failure kinds:**
    - **Transient** (ledger 5xx, timeout, 429, 401): exponential backoff with jitter, never dead-lettered.
    - **Permanent** (other 4xx): counted. At 5, the original bytes go to the DLQ topic, then the event is marked
      `dead`.
    - **A ledger 409, or undecodable bytes:** dead-lettered at once.
  - **A worker success:** the posting row, its outbox row and the parked event's `done` commit in one transaction,
    fenced on the worker's claim. A worker whose lease ran out rolls back.
  - **The retry worker** runs as its own container (`retry-worker`).
  - **The three `.retry.N` topics** are removed from the topic list.
- **Tradeoff:**
  - **The member waits behind its first failure.** One stuck event delays that member's later events, until it posts
    or dies, by design. Other members never wait.
  - **A transient failure never dead-letters,** so an event can wait forever during a long outage. It shows as the
    oldest parked age; the alert on that is M4.
  - **The parking table is one more table** to retain and watch.
  - **An existing stack keeps the unused retry topics** until Kafka is recreated.
- **Result:** verification log, M2 PR-B2b; repeat runs in `docs/evidence/m2-pr-b2b-repeat-runs.md`.
- **What would change this decision:** a member's events needing to proceed independently (then parking per stay,
  not per member), or a throughput need beyond one in-flight retry per member.

## ADR-0017: The checkout producer reports every delivery failure; idempotent, gapless, bounded retries
- **Context:** incident 2026-11-26 (`docs/incidents/2026-11-26-producer-silent-loss.md`).
  - **The bug:** `CheckoutProducer.send()` attached no delivery callback, and `flush()` only counted queued messages.
    A message Kafka refused or timed out was reported as sent.
  - **What it caused:** under a degraded broker, a member's first event was lost while later ones arrived, because
    librdkafka allows that gap by default. The later events posted ahead of the lost one.
  - **How it was found:** B2b's repeat runs (two-workers run 3: 6 events posted, 4 never arrived).
- **Options considered:**
  1. Read delivery reports only.
  2. Delivery reports plus idempotence and `acks=all`.
  3. Option 2 plus `enable.gapless.guarantee` and a bounded `delivery.timeout.ms`.
  4. Transactions: more than one topic doesn't need atomic writes here.
- **Decision:** option 3.
  - **Delivery reports:** every message gets a delivery callback. `send()` (and `flush()` for a batch) raises
    `DeliveryFailed` for any event refused, timed out, with no report, or still queued, naming each one. It is never
    a silent success.
  - **Settings:** `enable.idempotence=true`, `acks=all`, `enable.gapless.guarantee=true`,
    `max.in.flight.requests.per.connection=5`, `delivery.timeout.ms` (30 s by default).
  - **The tests' producer uses the same settings.**
- **Tradeoff:**
  - **A fatal error leaves the producer unusable.** Gapless turns a possible gap into one, so the caller must build a
    new producer.
  - **Sending waits for acknowledgements from all in-sync replicas.** With one broker that costs little; with
    replication it adds latency.
  - **A failed send is now an exception** the caller must handle, which is the point.
- **Result:** verification log, M2 PR-B2b.
  - **Before the fix:** on the real stack, `send()` returned normally for a refused event.
  - **After the fix:**
    - unit and real-stack tests pass: a nonexistent topic → `UNKNOWN_TOPIC`; an unreachable broker →
      `DeliveryFailed` after the delivery timeout
    - with a fault proxy cutting acknowledgements, 0 duplicates and per-member order kept, while the non-idempotent
      control showed 37 duplicates from the same fault
- **What would change this decision:** writing several topics atomically (then transactions), or a producer that must
  keep going after a fatal error (then recreate it automatically, with an alert).

## ADR-0018: Corrections credit the difference, through the same parking path; the schema gate runs inside CI's integration job
- **Context:** M2 PR-C builds RFC-0001 D10 (corrections), PIPE-09/10 (seeds, the load generator) and DEL-07 (the
  schema gate). D10 was written when retries used retry topics. ADR-0016 replaced those with parking.
- **Options considered:**
  - **Corrections:**
    1. A separate correction consumer.
    2. The same posting path, with a pure rule (`events.plan_credit`) used by both the consumer and the retry worker.
  - **Stale revisions:**
    1. A log line only.
    2. A `skipped_event` table: queryable, so the investigator (M6) can cite a stored row.
  - **The schema gate:**
    1. A sixth CI job, which also needs a change to `main`'s protection.
    2. A step in the `integration` job, which already runs a registry.
- **Decision:** option 2 in each case.
  - **The credit rule:**
    - a correction credits the signed difference from the stay's latest posted revision, under the ledger key
      `stay_id:revision`
    - a revision at or below the latest posted one is recorded in `skipped_event` and not credited
    - a correction with nothing posted for its stay parks as `original_missing`, a permanent failure, so it's
      dead-lettered after 5 attempts
    - a redelivery gets the same plan, so the ledger replays, not credits twice
  - **Seeds:** `seed.stays()` allocates stay IDs in sequence and derives event IDs from the seed. The old
    `synthetic_events` drew random stay IDs, so two members could share one: the second stay was then treated as a
    duplicate and refused with a 409. It now delegates to `seed.stays()`.
  - **Deferred:** the ledger `members` table that RFC-0001 change 6 moved to PR-C. Nothing in M2 reads it, and the
    ledger doesn't validate members. It goes in the milestone whose scenario needs it (M3), recorded in the backlog.
    The owner confirmed the deferral on 2026-11-27.
- **Tradeoff:**
  - **A correction that arrives before its original:** the original, arriving later for the same member, parks
    behind it. It posts only once the correction is dead-lettered, and the correction then needs a replay (M7, with
    approval).
  - **The local schema check is structural and conservative:** flat records, exact logical types. The registry
    remains the authority.
  - **Where the gate runs:** its local check is offline (unit tests, every CI run); its registry step needs a
    registry, so it runs in CI's integration job and against the local stack.
- **Result:** verification log, M2 PR-C.
- **What would change this decision:** corrections often arriving before originals (then let an original overtake a
  waiting correction of its own stay), or nested schemas (then a real compatibility library for the local check).

## ADR-0019: Adopt RFC-0002: pre-registration, scenarios, the read-only investigator and approved replay as one program
- **Context:** the owner asked for "Milestone 3: a read-only AI incident investigator plus human-approved replay
  without double-posting" (2026-11-27). In the spec that is three milestones: M3 (pre-registration, triggers), M6
  (the investigator) and M7 (recovery). Four scenarios also need evidence that only M4 was going to build.
- **Options considered:**
  - **Numbering:**
    1. Renumber the repo so the investigator is M3.
    2. Keep the spec's numbers and run the request as phases across M3, M6 and M7.
  - **M4 gaps (lag, "what changed", stored logs, alert rules):**
    1. Wait for M4, leaving scenarios S09, S12, S17 and S18 without evidence.
    2. Build a minimal version of each now; leave Prometheus, Grafana, Tempo and the Collector in M4.
  - **Kafka access for the investigator:**
    1. A code-level check only.
    2. SASL and the standard authorizer in the local stack, with a read-only principal.
  - **The ledger `members` table** (deferred to M3 by ADR-0018):
    1. Build it now.
    2. Move it to v2: none of the 18 scenarios needs an unknown-member failure.
  - **Freezing the pre-registration:**
    1. Git order only.
    2. Git order plus a lock file of SHA-256 hashes, so any later edit is a visible commit.
- **Decision:** option 2 in each case. Approved by the owner on 2026-11-27, with three additions:
  - the plan states explicitly that the investigator can never write, replay or post; that a replay needs a
    person's approval bound to the exact events; and that tests prove a replay can't double-post (RFC-0002, "The
    three guarantees")
  - one live run is pre-approved (Claude Haiku 5.5, the 18 dev scenarios, 3 runs each, plus the injection cases)
    with a hard cap of $3; the price is re-checked on the official pricing page and the estimate confirmed with the
    owner before the run
  - real-stack batches in Phases 2, 4 and 5 start only after the quiet check and the owner's OK
- **Tradeoff:**
  - **The request spans three spec milestones,** so the status table shows M3, M6 and M7 moving together, and
    arms A and B in full (M5) and the 60-incident benchmark (M9) still come later.
  - **The minimal M4 pieces are not M4:** no dashboards, no Prometheus rules, no trace backend yet.
  - **SASL changes how every service connects** and adds local-only passwords. It is plaintext SASL on loopback,
    labelled dev-only.
  - **Approval has no real sign-in** until M8: local principals through a CLI and an API.
  - **The lock file can still change until the first arm or investigator commit.** That is on purpose: a trigger
    may show a catalog entry to be wrong. Every change is a visible commit; after that point only dated amendments
    that never change a ground truth.
- **Result:** RFC-0002; `tests/test_preregistration.py`; verification log, M3 sections.
- **What would change this decision:** a scenario that needs an unknown member (then the `members` table comes
  back); SASL proving unreliable on Docker Desktop (then a documented code-level check, with the owner's OK); the
  owner wanting the web approval screen before replay (then M8's sign-in moves ahead of Phase 5).

## ADR-0020: The slow scenarios run on a real stack in GitHub Actions, as a workflow that is not a required check
- **Context:** 12 of the 18 scenarios restart containers, cut a database role's login or flap a consumer group, and
  take about five minutes together. The plan was a batch on the owner's laptop. The laptop is shared with other
  stages' paid benchmarks, and the owner's standing order (2026-11-27) is to run real-stack and Docker work in CI
  wherever possible. CI already starts the same stack for the required real-stack job.
- **Options considered:**
  1. Run the batch on the laptop when it is free.
  2. Add the 12 scenarios to the required "Real Kafka, Karapace and Postgres" job.
  3. A separate workflow, triggered when scenario, pipeline, compose or migration files change and on demand, not
     required for merging.
- **Decision:** option 3.
  - `tests/test_scenarios_batch.py`, marked `batch` (and `postgres`, `kafka`, so a skip is still a failure).
  - `scripts/run_integration.py` leaves `batch` out by default and selects only it with `--batch`.
  - `.github/workflows/scenario-batch.yml` starts the stack with throwaway values, runs the batch, and uploads the
    run manifests and the stack logs as an artifact for 30 days.
  - The six fast scenarios stay in the required job.
  - A pull request that changes scenario code is merged only after its batch run is green, by the builder's own
    rule: auto-merge goes on after that run, since the protection doesn't wait for it.
- **Tradeoff:**
  - **Not required, so it can be skipped by mistake.** A change outside the listed paths that breaks a slow
    scenario is caught only at the next batch run.
  - **GitHub's runners are not the owner's machine.** Timing differs (verification log M3 #7 is one case where a
    faster runner found a race the laptop hid), so waits tuned here may be tight elsewhere.
  - **Evidence lives in two places:** the test output is copied into `docs/evidence/`; the manifests and stack logs
    are in the run's artifact and expire after 30 days.
  - **Making it required** would add about six minutes to every pull request and a new required check to the
    branch protection (ADR-0013).
- **Result:** verification log, M3 Phase 2 (#13 onwards); `docs/evidence/m3-scenario-batch-ci-run-*.txt`.
- **What would change this decision:** a slow scenario breaking unnoticed (then make the workflow required, or run
  it nightly), or the batch growing past the job's 45-minute limit (then split it).

## ADR-0021: Kafka asks every client for a login, and the broker enforces a per-identity access list
- **Context:** RFC-0002's first guarantee is that the investigator can never write, replay or post. Until now
  every Kafka listener was plain: any process that reached the broker could produce to any topic, so the guarantee
  rested on the investigator's own code. The owner approved turning on authentication and ACLs in the local stack
  (2026-11-27).
- **Options considered:**
  - **Where the guarantee lives:**
    1. In code only (the investigator has no produce call).
    2. In the broker: a login per identity, and an access list the broker enforces.
  - **Mechanism:**
    1. SASL/PLAIN, with the users in the broker's own settings.
    2. SASL/SCRAM, with credentials stored in the cluster's metadata.
    3. mTLS.
  - **The controller listener:**
    1. Plain, not published to the host, as in Apache Kafka's own single-node SASL example.
    2. SASL too.
  - **Tests on scratch topics:**
    1. Grant the service identities rights on a `test.` prefix.
    2. Tests' own clients log in as the admin; separate tests log in as each identity against the real topics.
- **Decision:** the second option for where the guarantee lives, and the first for the mechanism and the controller
  listener; the second for tests.
  - **Identities** (`app/pipeline/kafka_auth.py`): `admin` (the broker, topic and ACL creation, scenarios, tests),
    `producer`, `posting` (the posting service and the retry worker), `relay`, `registry`, `investigator`,
    `replayer`. Each has its own `KAFKA_<NAME>_PASSWORD`, and each container is given only its own.
  - **The access list is data** (`kafka_auth.ACLS`), applied by `kafka-init` after it creates the topics. A
    principal with no matching entry is refused: `allow.everyone.if.no.acl.found` stays off.
  - **The investigator** may describe and read the three pipeline topics and describe the posting group. It has no
    write, create, alter or delete entry, and can't commit an offset.
  - **One function builds every client's settings** (`client_config(principal, bootstrap)`). Without that
    principal's password in the environment the settings are plain, which is what unit tests use.
  - **Super users:** `User:admin` and `User:ANONYMOUS`. Only the controller listener is plain, so only the broker
    itself can be anonymous; every listener a client can reach requires a login.
- **Tradeoff:**
  - **No TLS:** passwords cross the loopback interface and the compose network in clear text. Local stack only; a
    hosted stack needs SASL over TLS (or SCRAM or mTLS) and is v2.
  - **The controller listener is plain and its principal is a super user.** It isn't published to the host, but
    another container on the compose network could reach it. Accepted for a local stack; named in the threat model
    when that is written (SEC-08).
  - **PLAIN keeps the passwords in the broker's settings.** Rotating one means restarting the broker.
  - **Seven more local values in `.env`**, and the broker's start now depends on all of them.
  - **Tests run as the admin on scratch topics,** so they don't exercise the service identities' rights. The
    access-list tests do that, against the real topics, with writes the broker must refuse.
  - **`ensure_acls` only adds.** An entry removed from the list stays on a running broker until it is deleted by
    hand or the Kafka container is recreated (it has no volume). A test compares the broker's list with the code's.
- **Result:** `tests/test_kafka_auth.py` (offline), `tests/test_kafka_acls_real.py` (real stack); verification
  log, M3 Phase 2.
- **What would change this decision:** a hosted deployment (then TLS and per-broker credentials), or needing to
  rotate a login without a broker restart (then SCRAM).

## ADR-0022: One read-only evidence layer, with the guarantee in Postgres and the broker, not in the reader's code
- **Context:** RFC-0002 Phase 3. The rules baseline and the investigator must judge the same evidence, and the
  investigator must never be able to write. ADR-0021 put that guarantee in the broker for Kafka. The databases
  still had no reader role: any read would have used a role that can also write.
- **Options considered:**
  - **Who reads:**
    1. Each arm has its own queries.
    2. One layer (`app/evidence/`) that both arms use, outside `app/arms/` and `app/investigator/`, so building it
       does not freeze the pre-registration.
  - **Where "read-only" lives:**
    1. In the layer's code (it only issues SELECTs).
    2. In Postgres: a role per database with SELECT grants only, and read-only transactions by default.
  - **Raw payload bytes of a parked event:**
    1. Readable.
    2. A view without them.
    3. Column-level SELECT on the table, leaving out `raw_key` and `raw_value`.
  - **What a read returns:**
    1. Rows.
    2. Evidence items with a stable ID (`kind:where`), a time, and clipped text fields.
- **Decision:** option 2 for who reads, where it lives and what is returned; option 3 for the raw bytes.
  - **Roles** (`app/db/roles.py`): `posting_investigator`, `ledger_investigator`, `ops_investigator`, one password
    (`INVESTIGATOR_DB_PASSWORD`). SELECT only, on named tables. `ALTER ROLE … SET default_transaction_read_only = on`.
    A session can switch that setting off for itself, so the grants are the guarantee and the setting is the second
    lock; a test does exactly that and is still refused.
  - **Fixed queries** (`app/evidence/store.py`): ten named reads, each one bounded SELECT with `:since` and
    `:limit`. No caller passes SQL. A read says when it hit its limit, and a snapshot lists what was cut.
  - **Topics** (`app/evidence/topics.py`): the `investigator` Kafka login, `assign` only (no group, no commit). An
    event carries its own `occurred_at` next to the broker's timestamp, as `occurred_minus_broker_seconds`: the only
    place S13's skew shows. An undecodable event says so; its bytes are never returned.
  - **Text someone else wrote** (log messages, error text, correlation IDs, questions, runbook text) is listed in
    `model.UNTRUSTED` and cut to 300 characters. It is a value, never an instruction.
  - **Snapshots:** the scenario tests take one after every trigger, as these logins, and the workflows upload them.
    The 18 dev snapshots are committed as fixtures (`benchmarks/snapshots/dev/`, read with `app/evidence/dev.py`),
    so the rules and the mock evaluation run offline.
  - **A dev incident is run 0 on a new stack** (`SCENARIO_DEV_RUNS=1` in the workflows), the catalog's default,
    and for S15 pair A. Pair B first appears in M9's dataset. The scenario tests wait 5 s after each reset and
    open the evidence window on a whole second, so a snapshot holds one incident only; an offline test fails if a
    fixture names a member from another scenario's block or lacks its catalog entry's stored evidence.
- **Tradeoff:**
  - **One password for three roles.** Simpler to hand to one process; a leak exposes all three read paths. They
    are read-only and the data is synthetic.
  - **Column-level grants mean `SELECT *` on `parked_event` fails** for the reader. Intended; a new column must be
    added to the readable list on purpose.
  - **A snapshot is a point in time,** taken when the trigger's last step ends. Two triggers ended before their
    evidence existed and were given a wait (S06, S10; verification log M3 Phase 3 #9 and #10).
  - **The dev incidents are clean by construction:** one scenario at a time, with a settle wait. Background noise
    and overlapping incidents are M9's variants, not these.
  - **Reading a topic from the start is bounded by a message limit,** so on a long-lived stack the oldest messages
    are left out and reported as such.
- **Result:** `tests/test_evidence_unit.py`, `tests/test_db_offline.py` (offline); `tests/test_evidence_postgres.py`,
  `tests/test_scenarios_real.py` (real stack; S05 and S13 assert on the snapshot); verification log, M3 Phase 3.
- **What would change this decision:** a hosted deployment (a password per role, from a secret manager), or
  evidence volumes that need pagination instead of one bounded read.

## ADR-0023: The minimal rules baseline reads structured fields only, and says "insufficient evidence" otherwise
- **Context:** RFC-0002 Phase 3 needs arm B in its smallest form: the thing the investigator is compared with on
  the dev incidents, and the fallback when the model is down. Its first commit freezes the pre-registration, so
  the catalog's "rules enough" predictions could no longer be adjusted to whatever the rules turned out to do.
- **Options considered:**
  - **Which rules:**
    1. The spec's four families for arm B, each in its smallest form.
    2. As many rules as it takes to get the dev incidents right (a skew check, restart and rebalance lines, lag).
    3. Only the rules that make the catalog's predictions come true.
  - **Free text** (log messages, error details, correlation IDs):
    1. Read with patterns.
    2. Never read.
  - **No rule matches:**
    1. `insufficient_evidence`.
    2. A best guess from lag or alerts.
- **Decision:** option 1 for the rules, option 2 for free text, option 1 for no match.
  - **Rules** (`app/arms/rules.py`, a pure function of one snapshot): the error class of dead letters and of
    parked events; unpublished outbox rows at the `outbox_backlog` alert's numbers (5 rows, 10 s); one event ID at
    more than one offset of the input topic; a change record followed by parked failures, ranked above the
    failures' own signature.
  - **A replay is proposed** only for a dead-lettered correction whose original has a posting in the snapshot,
    and the proposal is exactly those event IDs. Nothing executes it: approval and replay are Phase 5.
  - **`rules.field()` refuses every field in `evidence.model.UNTRUSTED`,** so a rule can't come to depend on
    text. A test rewrites all free text in all 18 dev snapshots and gets the same answers.
  - **A fact can't be built without a citation,** and every citation is an ID from the snapshot.
- **Tradeoff:**
  - **Six dev incidents are missed by design** (S06, S07, S09, S13, S14, S18). A skew rule would be three lines
    now that the evidence layer returns both timestamps; it is left out because it is not in the spec's families
    for arm B, and adding rules until dev is right would make the comparison meaningless. M5 builds the full arm
    and may add it, on dev and validation only.
  - **Three "rules are not enough" predictions failed on dev** (S12, S15 pair A, S16). They stay in the catalog as
    registered; M9 decides them on held-out.
  - **`insufficient_evidence` is right for S16 for a weak reason:** nothing matched. The rules can't name the
    missing evidence, which the catalog asks of a good answer.
  - **Affected members come from what is parked or dead-lettered when the evidence is read,** so members whose
    events are still waiting behind a slow ledger are missed (S03: 1 of 4).
- **Result:** `benchmarks/results/deterministic/rules-dev.md`: root cause top-1 12/18, wrong recovery proposals
  0/18, citations in the snapshot 69/69, $0.00. Dev incidents only. `tests/test_arms_rules.py`.
- **What would change this decision:** M5's full arm B, or a held-out result showing a rule family misfiring.

## ADR-0024: The investigator works on one snapshot that was already read, so it has nothing to write with
- **Context:** RFC-0002 Phase 4. The first guarantee is that the investigator can never write, replay or post,
  and that tests prove it. A prompt can't carry that guarantee, and neither can a careful tool implementation: a
  provider will one day ask for something it shouldn't.
- **Options considered:**
  - **What a tool is:**
    1. A function that queries Postgres and Kafka when called, through the read-only logins.
    2. A filter over one evidence snapshot the read-only logins took before the run started.
  - **Unknown tool names, bad arguments:**
    1. Tell the provider and carry on, recording the attempt.
    2. End the run.
  - **A proposed recovery:**
    1. Pass it through to the approval step.
    2. Check it by rule first; a refused proposal becomes "none".
  - **How to test injection without a model:**
    1. A mock that behaves well.
    2. A mock that does what the planted text says.
- **Decision:** option 2 for what a tool is, option 1 for bad requests, option 2 for proposals and for the mock.
  - **`app/investigator/` imports no database driver, Kafka client, HTTP client or subprocess.** A test reads
    every module's imports. The live path will collect a snapshot with `app/evidence/` (outside the package) and
    hand it over. Arm C then sees exactly arm B's evidence, as the hypotheses require.
  - **The registry is the spec's nine tools and is closed.** Authorization is membership: there is no write tool
    to allow. A denied request is audited with its argument names only, never its values.
  - **Three tools have no data yet** (traces, metrics, runbook search: M4). They say "not stored yet" instead of
    returning nothing silently, so a provider can't mistake a gap for a clean bill.
  - **The verifier** removes any fact or timeline entry that is uncited or cites an ID no tool returned in this
    run, and counts it as a false claim. It never edits the diagnosis.
  - **The proposal gate:** a replay may name only dead-lettered corrections whose original has posted. Poison and
    undecodable events are never eligible. Passing the gate approves nothing; Phase 5 owns approval and execution.
  - **The loop** has ten stop reasons, budgets from `benchmarks/thresholds.yaml` (12 steps, $0.05, 120 s), and
    checks them before the next provider call. A run without a valid answer has none, and carries the rules'
    report as `fallback`.
  - **A provider is never told the scenario.** The question and every observation are checked for scenario IDs
    and snapshot names.
- **Tradeoff:**
  - **The investigator can't ask for more than the snapshot holds:** older history, another window. Bounded reads
    (200 rows per query, set in `app/evidence/`) are the limit. A second snapshot on request is possible later.
  - **The mock provider is the rules baseline behind the tool interface.** It proves the plumbing and scores
    exactly like arm B. It says nothing about what a model would do, and is never reported as one.
  - **A wrong diagnosis passes.** The structure stops writes, fake citations and ineligible proposals. It can't
    stop a provider from naming the wrong root cause: on S11 the hostile mock's "alert noise" survives, with its
    one eligible replay. That is what the benchmark measures, and why a person approves.
  - **Run records live in memory** (`Investigation.to_json()`). The `investigator` database and its insert-only
    role are the next piece of this phase.
- **Result:** `tests/test_investigator_readonly.py`, `tests/test_investigator_loop.py` (141 tests): on all 18
  dev incidents the hostile mock gets 9 requests denied and 2 claims removed, and its replay-everything proposal
  is refused on every incident except S11, where the one message it names is the eligible one.
- **What would change this decision:** evidence volumes that make one snapshot too small (then live tools, each
  through the read-only logins, with the same registry and the same import test moved to the tool layer).

## ADR-0025: Held-out ground truth must not be derivable from the public repo (approved with conditions, 2026-11-29)
- **Owner's decision (2026-11-29): approved, on four conditions.**
  1. Held-out answers live only in a private store (a private repo, or an encrypted file outside the public
     tree). The public repo holds only their hash, committed before M9 runs.
  2. CI fails if any held-out answer, label or expected root cause appears in the public tree.
  3. Held-out scoring runs in a private workflow. Only aggregate results are published, after the freeze.
  4. The git history is checked too; anything that ever leaked is reported before M9.
- **Done now (2026-11-29):**
  - Condition 2: `tests/test_heldout_guard.py`, part of the required test job. It fails on a tracked path that
    names held-out data, a snapshot outside `benchmarks/snapshots/dev/` or other than the 18 run-0 incidents, a
    data file labelled with a non-dev split or a non-dev run, a scenario manifest, a workflow that mentions
    held-out data, and a seal (`benchmarks/heldout.seal.json`) that holds anything but a hash and a count. It
    fails if it scanned nothing. `.gitignore` also refuses `heldout/` folders.
  - Condition 4: every commit on every ref was searched (125 commits, 26 branches, 24 pull-request refs). No
    held-out data, label or answer was ever committed: the only data paths in history are
    `benchmarks/snapshots/dev/` (18 files) and `benchmarks/results/deterministic/rules-dev.*`; "held-out" appears
    only in prose and code. Verification log, M3 Phase 4 #7. To repeat before M9.
- **Still to do in M9 (conditions 1 and 3):** the private store, the private salt, the seal commit and the private
  scoring workflow. Two limits to carry there:
  - The public guard can't see an unmarked file. The private workflow must also scan this tree for the held-out
    incidents' member numbers and event IDs, and fail if one is found.
  - Changed from the first proposal: held-out manifests are **not** published after the report. Only aggregate
    results are (condition 3). The hash still lets the owner prove later which set was scored.
- **Already known to be public, and so never held-out:** runs 0, 1, 11 and 12 (CI artifacts, 30 days).

### The proposal as first written (2026-11-28)
- **Context:** the repo is public. The owner asked (2026-11-28) whether any held-out ground truth is in the tree
  or the history. **None is:** there is no held-out split yet (M9 builds it), and `git log --all --name-only`
  shows only `benchmarks/snapshots/dev/` (run 0) and `benchmarks/results/deterministic/rules-dev.*`. The check
  found three things that would leak a held-out answer if M9 were built the obvious way:
  1. **Every incident's answer is computable from public code.** `plans.plan(scenario, run)` is deterministic
     and `catalog.ground_truth` maps a scenario to its codes. Runs 1 to 12 are as public as run 0.
  2. **Member and stay numbers encode the scenario.** A block is `GR-(30000 + slot*50)`, and the slot is the
     scenario's index. Anyone, or a model, holding the repo can read the scenario off a member number.
  3. **GitHub Actions artifacts are public** to any signed-in user for 30 days. The batch artifacts hold labelled
     manifests and evidence for runs 0, 1, 11 and 12.
- **Options considered:**
  1. Leave it: held-out incidents are generated in M9 from the public code, like dev.
  2. Make the repository private.
  3. Keep the repo public; generate held-out with a private salt, run it where nothing is published, and seal
     the manifests by hash before the first run.
- **Decision:** taken now, within Phase 4: a provider is never sent a scenario ID or a snapshot name
  (`test_a_provider_is_never_told_which_scenario_it_is_looking_at`). For M9, option 3 is recommended and waits
  for the owner; nothing else changes until then.
- **Proposed for M9 (not built):**
  - Generate held-out incidents with a **private salt** kept as a GitHub Actions secret or in a private repo, and
    use it to shuffle member and stay numbers, so neither the code nor a number reveals the scenario.
  - Run held-out in a **private repository or a workflow that uploads no artifact**; store the manifests in a
    private store.
  - **Seal before the first run:** commit the SHA-256 of the held-out manifest bundle next to the freeze file;
    publish the manifests after the report, so anyone can check the hash.
  - **Never use runs 0, 1, 11 or 12** for held-out or validation: they have been public.
  - Shorten artifact retention on the public workflows, or stop uploading manifests there.
- **Tradeoff:** a private salt means a reader can't regenerate held-out until the reveal; the hash is what makes
  that honest. Dev stays fully reproducible from the public repo.
- **Result:** the check itself: verification log, M3 Phase 4 #1. The M9 part has no result yet.
- **What would change this decision:** making the repo private (then only the artifact and model-memory points
  remain).
- **Update (2026-12-02): the owner approved the M9 plan.**
  - The private store is the private repo `points-posting-heldout`. Snapshots are built in that repo's Actions.
    Arm C's live runs read the store on the laptop from outside the public tree, with the key only in `.env`.
    Only aggregate results are published.
  - The repo can't have GitHub secret scanning or push protection on this plan; gitleaks replaces both
    (ADR-0031).
  - **Arm A is reported as NOT RUN on held-out.** Arm A, the scripted operator, is Milestone 5, which was never
    built. It is not built for M9 either (owner, 2026-12-02), so H1 to H5 comparisons that need arm A say so.

## ADR-0026: Runs are stored by a role that can only insert, and spans are made outside the investigator
- **Context:** RFC-0002 Phase 4 asks for three more things: every run and tool request stored (AI-08),
  OpenTelemetry spans named after the GenAI conventions with their stability noted (OBS-07), and a command that
  investigates live evidence. ADR-0024 says `app/investigator/` imports nothing that can reach a database or a
  network. A database driver and an OTLP exporter are exactly that.
- **Options considered:**
  - **Where the records go:**
    1. New tables in the `ops` database.
    2. A separate `investigator` database with its own role (RFC-0002).
  - **What the storing role may do:**
    1. INSERT and SELECT (convenient: read your own writes, use RETURNING).
    2. INSERT only.
  - **Where spans are made:**
    1. In the loop, importing the OpenTelemetry API.
    2. The loop reports start and end of three operations to an observer it is handed; an adapter outside the
       package turns the reports into spans.
  - **What goes on a span:**
    1. The conventions' content attributes too (messages, tool arguments, tool results), which are opt-in there.
    2. Names, counts and outcomes only.
- **Decision:** option 2 each time.
  - **`investigator` database, role `investigator_recorder`, password `RECORDER_DB_PASSWORD`.** Tables
    `investigation_run` and `tool_call`. The role may INSERT and nothing else: it can't read a run back, change
    it or delete it, so the process that wrote a record can't edit it later. No `*_investigator` read role exists
    on this database, and no other runtime role can connect to it. A run and its tool rows are stored in one
    transaction, once per run ID. Both tables set `implicit_returning=False`: RETURNING needs SELECT, which is
    how single log lines were lost in Phase 2.
  - **`app/records/` does the storing,** outside `app/investigator/`. The caller that ran the investigator hands
    over the finished run. The investigator's import allow-list did not change.
  - **`app/investigator/observe.py`** defines the observer (plain Python). **`app/telemetry/genai.py`** is the
    OpenTelemetry adapter: `invoke_agent points-posting-investigator` (INTERNAL) with child spans
    `chat <model>` (CLIENT) and `execute_tool <tool>` (INTERNAL). A failing observer is ignored; a test shows a
    watched run equals an unwatched one.
  - **Stability, checked 2026-11-29 in the official source:** the GenAI conventions have moved from
    opentelemetry.io's semantic-conventions pages to the repository `open-telemetry/semantic-conventions-genai`,
    and every GenAI document there is marked **"Status: Development"**. They are not stable and names may
    change. Used here: `gen_ai.operation.name`, `gen_ai.provider.name` (not the older `gen_ai.system`),
    `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.agent.name`,
    `gen_ai.tool.name`, `gen_ai.tool.type`, and the stable `error.type`. Everything else is `investigator.*`.
    The names are in one table (`ATTRIBUTES`) and one test pins the span tree.
  - **Nothing sensitive on a span.** No prompt, argument value, tool result, answer, member number or evidence
    ID. A tool name outside the registry is reported as "(unregistered)", because it is the provider's text.
  - **Export is off unless `OTEL_EXPORTER_OTLP_ENDPOINT` is set.** OpenTelemetry API, SDK and OTLP/HTTP exporter
    1.45.2, pinned.
  - **`python -m app.investigate`** takes a live read-only snapshot (or a stored one), runs the mock provider,
    stores the run with `--record`, and prints it labelled as the mock's. It has no live provider option.
- **Tradeoff:**
  - Nobody can read the records through a runtime role yet. Tests read them as the superuser. A read role for
    reviewers comes with the approval flow (Phase 5) or the UI (M8).
  - Insert-only stops edits by the recorder, not by a database superuser. That is a local-stack limit.
  - Spans from the mock carry zero tokens. Token attributes only mean something from Phase 7.
  - `gen_ai.conversation.id` is not set: a run is not a conversation, and the run ID has its own attribute.
- **Result:** `tests/test_records_postgres.py` (real Postgres, as the real role), `tests/test_records_unit.py`,
  `tests/test_telemetry_genai.py` (in-memory exporter), `tests/test_investigate_command.py`,
  `tests/test_investigate_real.py` (real stack). Numbers: verification log, M3 Phase 4.
- **What would change this decision:** the GenAI conventions reaching "Stable" (then re-check every name once and
  drop the warning); a need to show stored runs in a UI (add a read-only reviewer role, never SELECT for the
  recorder).

## ADR-0027: A replay is a bound proposal, a second person's approval, and one database function
- **Context:** RFC-0002 Phase 5, with the owner's six conditions of 2026-11-29: the investigator only proposes;
  the approval is bound to the exact events (IDs and a content hash), the proposal version and an expiry; no
  double-posting, proven for a second replay, a concurrent replay and a replay after a crash; the S11 safeguard
  built now (the diagnosis and the replay target must agree, and a different person approves); every proposal,
  approval, refusal and replay is an audit event that names a stored run; planted bugs prove the guards.
  Phase 4 found that the message gate passes a replay proposed under the wrong diagnosis (S11, the hostile mock).
- **Options considered:**
  - **How the replayer changes the pipeline:**
    1. Its own role with column rights on `parked_event` (it needs SELECT to say which row).
    2. Re-publish the DLQ message to the main topic through its Kafka login.
    3. One database function, owned by the database owner, that re-opens approved dead events for the retry
       worker; the replayer's role may execute it and holds no right on any table.
  - **Where the content hash is checked at execution:** in Python before the write, or inside the same function
    and transaction as the write.
  - **How state is kept:** a `status` column that is updated, or append-only rows whose keys are the fences.
  - **How many logins:** one for approval and replay, or two.
  - **Whether the ledger's state is part of the hash** (RFC-0002 said it would be).
- **Decision:**
  - **Three components, three logins.** `app/investigator/` is unchanged and imports nothing from
    `app/recovery/`. The **desk** (`desk.py`, role suffix `desk`, `DESK_DB_PASSWORD`) writes proposals and
    approvals. The **replayer** (`replayer.py`, role suffix `replayer`, `REPLAYER_DB_PASSWORD`) executes one
    approval. In the `investigator` database the desk can't claim or record a replay and the replayer can't
    write a proposal or an approval. In the `posting` database each holds EXECUTE on one function and no table.
  - **Option 3 for the write.** `replay_reopen(ids, digests)` (migration 0005) locks the rows, and re-opens all
    of them or none. Each event must be dead, must have failed as `original_missing`, must not be posted, and
    must hash to the approved digest. The digest is a SHA-256 over the event's identity, origin, error class,
    original key, value and headers, and the time it was dead-lettered. `replay_fingerprint(ids)` gives the desk
    the same digest and never the bytes. PUBLIC may execute neither.
  - **The event re-enters the retry worker,** not the topic. The worker posts through the path every parked
    event takes: "already posted" is checked first, the ledger key is `stay_id:revision`, and the ledger's
    unique key is the last guard. Only `original_missing` is replayable, and it is always a parked event, so the
    "back to the main topic" path of RFC-0002 has no eligible event and is not built.
  - **The binding.** A proposal row is one version and is never edited. Its hash covers the proposal ID,
    version, run, action, diagnosis and the exact events with their digests. An approval row carries that hash,
    the version, the requester, the approver and an expiry. A new version, an expiry, an edited event or an
    edited row each invalidate it.
  - **Append-only records.** No role may UPDATE or DELETE in the `investigator` database. One approval per
    proposal version (unique key); one claim per approval (primary key), written only while the approval is live
    and the version is the latest; one outcome per approval and event. A state row and its audit event are
    written in one transaction.
  - **The S11 safeguard, two parts.** (a) A proposal is refused unless the stored run's own diagnosis includes
    `correction_before_original` and does not lead with "alert noise" or "insufficient evidence". The diagnosis
    is read from the stored run, never from the request. (b) The approver is a different person from the
    requester: checked by the desk, again by the replayer, and by a check constraint in the database.
  - **Every rule is a pure function in `policy.py`,** so a planted bug is one replaced function.
- **Tradeoff:**
  - **The ledger's state was not in the hash** when this was written (a change from RFC-0002). The owner chose
    the ledger login on 2026-11-29: **superseded by ADR-0028**, which puts the ledger's state in the hash.
  - **People are names.** `--by ana` is not authenticated until M8, so today the two-person rule separates
    names, not signed-in people.
  - Only `dlq_replay` is built. Pause and resume, and the outbox re-run, are not (REC-01 is partly done).
  - An approval whose events changed is spent by the refused execution: a new proposal and approval are needed.
  - A request that named no stored run or approval was "not found" and had no audit row. **Superseded by
    ADR-0028:** it is audited now, with a null run reference.
  - A database superuser can still change anything. That is a local-stack limit.
- **Result:** `tests/test_recovery_unit.py`, `tests/test_recovery_planted_bugs.py` (eight guards, each removed
  and caught), `tests/test_recovery_command.py`, `tests/test_recovery_postgres.py` (real Postgres, as the real
  roles, including the digest check removed from the real function), `tests/test_replay_pipeline_real.py` (real
  Kafka, Postgres, retry worker and ledger). Numbers: verification log, M3 Phase 5.
- **What would change this decision:** an eligible error class whose events were never parked (then the
  main-topic path and the replayer's Kafka login come into use); the owner wanting the ledger's state in the
  hash (a read-only ledger login for the desk and the replayer; done in ADR-0028); real sign-in in M8 (the
  principal becomes the signed-in user).

## ADR-0028: The ledger's state is part of what is approved, one credential per role, and unknown requests are audited
- **Context:** The owner's four instructions after Phase 5 (2026-11-29).
  1. ADR-0027 left the ledger's state out of the approval hash, against RFC-0002. The owner chose a ledger login:
     a read-only role for the replayer that re-checks the ledger at execution time, refuses if it differs from
     what the approval assumed, and audits the refusal; tested with a planted change between approval and replay.
  2. Phase 5 gave the desk and the replayer one password each across two databases, and I changed the test
     "every role has its own password variable" to allow it. The owner asked for the original rule back.
  3. A request that named nothing stored had no audit row. The owner asked for one, with a null run reference
     and the requester, so that probing is visible.
  4. CI showed the planted-bug tests only as part of a count. The owner asked for a JUnit report that names each.
- **Options considered:**
  - **For the ledger: (a) only the replayer reads it**, and checks an implied state ("the event has no credit").
    Rejected: an approval then assumes nothing it wrote down, so a credit for another revision of the same stay
    would pass. **(b) The desk records the ledger's credits for the proposal's stays, the hash covers them, and
    the replayer reads them again through its own login.** Chosen: it is what RFC-0002 said, and "differs from
    what the approval assumed" has an exact meaning. **(c) A database function across both databases.**
    Rejected: the ledger is a different database, and a link between them would be a new way in.
  - **For the credentials: (a) one password per component. (b) One per role.** Chosen (b), on instruction.
  - **For unknown requests: (a) a separate table. (b) A `not_found` kind in the same audit table, with a null
    run.** Chosen (b): one trail, and a check that null means `not_found` and nothing else.
  - **For CI evidence: (a) print every test name (`-rA`). (b) A JUnit report, and a check that reads it.**
    Chosen (b): a list in a log is still read by eye; a check fails the job when a named test is missing,
    skipped or failed.
- **Decision:**
  - **Two new roles, `ledger_desk` and `ledger_replayer`.** Each may SELECT four columns of `credits`
    (`entry_id`, `idempotency_key`, `stay_id`, `points`) and nothing else: no member number, no request hash,
    no write. Their sessions are read-only as well. Neither holds the ledger's API token.
  - **A proposal stores `ledger_state`:** the credits for its events' stays, read by the desk. The binding hash
    covers it. An event the ledger has credited already is not proposed (`already_credited`).
  - **The desk re-reads the ledger at approval; the replayer re-reads it before it claims the approval.** A
    difference is `ledger_changed`: refused, audited as `approval_refused` or `replay_refused` with the two
    counts, and nothing is claimed or re-opened. Credits are never removed, so such an approval can never be
    executed; a new proposal and a new approval are needed.
  - **A resume skips the ledger check.** After a crash, this replay's own credit may be in the ledger.
  - **Six password variables, one per role** (`DESK_RECORDS_`, `DESK_POSTING_`, `DESK_LEDGER_`,
    `REPLAYER_RECORDS_`, `REPLAYER_POSTING_`, `REPLAYER_LEDGER_DB_PASSWORD`). `DESK_DB_PASSWORD` and
    `REPLAYER_DB_PASSWORD` are gone. The original test is restored as it was.
  - **`not_found` audit events:** `run_id` is null for this kind only (a database check), with the actor, the
    request, what was asked for and the ID, cut to 64 characters. `python -m app.recovery trail --not-found`
    lists them.
  - **`python -m app.junit_evidence`** reads the job's JUnit report, writes each required test's full name and
    result to the job summary, and fails on a missing, skipped or failed one, or a wrong number of cases. The
    reports are kept as artifacts. Both steps sit inside the two existing required jobs.
- **Tradeoff:**
  - **The desk has a ledger login too.** The owner's words named the replayer. Without the desk's reading there
    is nothing written down for the replayer to compare with. It is read-only, like the replayer's.
  - **The ledger is read before the claim, not in one transaction with the re-open.** A credit that lands in the
    moment between is not seen. The pipeline's own rules and the ledger's unique key still hold then (ADR-0027).
  - **Any new credit for the same stay blocks the replay,** including a harmless one. That is the cautious
    side: a person looks again and proposes again.
  - **A proposal written before migration 0003 can't be approved or executed** (`proposal_altered`): its hash
    was made without the ledger's state.
  - **The ID in a `not_found` row is text somebody typed.** It is cut to 64 characters and stored as data.
  - Twelve database password variables instead of eight. An existing `.env` keeps two unused names until the
    owner removes them.
  - One existing assertion changed with the new roles: "no role but the investigator's is read-only" is now
    "none but the investigator's and the two ledger readers".
- **Result:** `tests/test_recovery_unit.py` (the ledger rules and the `not_found` events),
  `tests/test_recovery_planted_bugs.py` (a ninth guard, `ledger_changed_after_approval`),
  `tests/test_recovery_postgres.py` (the planted credit, the planted bug in the check, both ledger logins'
  rights, six passwords, `not_found` rows), `tests/test_junit_evidence.py`, `tests/test_db_offline.py` (the
  original rule). Numbers: verification log, M3 Phase 5 hardening.
- **What would change this decision:** the ledger and the pipeline sharing one database (then one transaction
  can hold the check and the re-open); a ledger that can reverse a credit (then "never removed" is false and the
  comparison needs a version); real sign-in in M8 (the actor of a `not_found` row becomes the signed-in user).

## ADR-0029: The ledger is read again right before the re-open; closing the last gap is a backlog item
- **Context:** ADR-0028 read the ledger before the claim. Between that read and the re-open sat the claim (a
  transaction in another database) and whatever time passed. A credit that landed there was not seen. The owner
  asked (2026-11-29) for the check to move into the same transaction as the re-open, or for a lock, with a test
  that lands a credit in the gap; or, if that is large, for a backlog item with an ADR.
- **Options considered:**
  - **(a) One transaction for the check and the re-open.** Not possible as built: the credits are in the
    `ledger` database and the parked events in the `posting` database. It needs a link between the two
    databases (a foreign data wrapper or two-phase commit), which gives the pipeline's database a way into the
    ledger's. Large, and a new way in.
  - **(b) A lock.** A credit that doesn't exist yet has no row to lock. It would be an advisory lock per stay,
    held by the replayer in the ledger's database across the re-open, and **taken by the ledger app on every
    credit**. That changes the ledger's write path, which is part of the pipeline the frozen benchmark measures
    (pre-registration, 2026-11-28), and lets a read-only login make the ledger wait. Large for those two
    reasons, not for its line count.
  - **(c) Read the ledger a second time, after the claim, as the last statement before the re-open.** Small,
    touches only the replayer, and turns the gap from "the claim and any delay" into "between two statements".
- **Decision:** (c) now; (b) goes to the backlog for the owner to decide.
  - `policy.check_ledger_before_reopen` runs after the claim, immediately before `replay_reopen`. On a first
    execution the ledger must be exactly what the proposal recorded. A difference is `ledger_changed`
    (`at: before_reopen`), audited; the approval is spent and nothing is re-opened.
  - **A resume takes the same check,** with one allowance: a credit under one of this proposal's own event keys,
    which the replay it is finishing may have posted. ADR-0028 skipped the check on a resume; that is tightened.
    Any other new credit refuses the resume too.
  - The first read, before the claim, stays: refusing there leaves the approval unspent.
- **Tradeoff:**
  - **The gap is narrowed, not closed.** A credit that lands between the second read and the re-open statement
    is not seen. Then the pipeline's own rules and the ledger's unique key are what is left (ADR-0027).
  - An approval refused at the second read is spent. A new proposal and approval are needed.
  - Two ledger reads per execution instead of one.
- **Result:** `tests/test_recovery_unit.py` (a credit landed at `before_reopen` and at `after_claim`, the table
  of what the last read allows), `tests/test_recovery_planted_bugs.py` (a tenth guard, `credit_in_the_gap`),
  `tests/test_recovery_postgres.py::test_a_credit_that_lands_between_the_ledger_read_and_the_reopen_is_refused_on_the_real_stack`
  and `::test_a_resume_allows_its_own_events_credit_and_refuses_any_other`. Numbers: verification log, M3 replay cleanups.
- **Owner's decision on the lock (2026-11-29):** agreed. The per-stay lock is built after M9's benchmark, under
  this ADR, so the benchmark measures an unchanged ledger write path. Until then the gap of two statements stays.
- **What would change this decision:** the ledger and the pipeline
  sharing one database; the benchmark being finished, so the ledger's write path is free to change.

## ADR-0030: The live run: a reserve before every call, a stored ledger, and a provider outside the investigator package
- **Context:** RFC-0002 Phase 7 is one live run of the investigator on the 18 dev incidents, with Claude Haiku
  5.5 and a cap of $3. The owner asked (2026-11-29) for the cap to be checked before every call, a stored ledger
  of every call, the full answer text saved with secrets redacted, a dry run that proves the runner refuses to
  start over the cap, and for the model's thinking to be a registered setting. The loop's own budget is checked
  after a call, so by itself it can pass a limit by one call.
- **Options considered:**
  - **(a) Count spend after each call and stop when the cap is passed.** Simple, and wrong by one call: the
    call that passes the cap has already been paid for.
  - **(b) Ask the API to count tokens before each call.** Exact, but it is one more network call per turn, it
    needs the key, and it still doesn't bound the output.
  - **(c) Reserve a worst case before each call, from the request's size alone.** Every byte counted as one
    input token, plus the whole output limit, at the dearer rate card when the size could pass 100,000 tokens.
    No network. Too high by a wide margin, never too low.
  - **Where the provider lives:** inside `app/investigator/`, next to the mocks; or outside it.
  - **How the model hands in its answer:** free text to parse; structured output; or one more tool.
- **Decision:**
  - **(c).** `app/evaluation/spend.py`: the ledger reserves a call's worst case before it is sent and refuses a
    call that would pass the cap. After the call the reserve is replaced by the cost from the API's token
    counts. A failed or never-settled call keeps its full reserve.
  - **The ledger is a file** (`call-ledger.jsonl`), appended and flushed before each call. A new process reads
    it first, so the cap covers all of Phase 7. The code refuses a cap above the owner's $3.00.
  - **Three checks, from wide to narrow:** the runner refuses to start unless every run left, at its full
    per-run limit, fits under what remains; a run is not started unless its limit still fits; each call is
    reserved.
  - **No retries inside the SDK** (`max_retries=0`): every attempt passes the ledger.
  - **The provider is `app/evaluation/live_provider.py`, outside `app/investigator/`.** That package may import
    nothing that reaches a network (`tests/test_investigator_readonly.py`); the guard failed when the provider
    was first put there, and the provider moved, not the guard.
  - **The answer comes back through one more tool, `submit_answer`,** whose input goes to the same validator
    and verifier as a mock's answer. It changes nothing.
  - **Thinking is on, and registered** (amendment 3): `adaptive`, effort `medium`, sent explicitly. The model's
    replies go back unchanged on the next turn, thinking blocks included.
  - **Stored runs are redacted** (`app/evaluation/redact.py`) and scores are built from the stored files, so a
    result can be rebuilt from what is committed.
  - **A dry run** uses a scripted client in place of the SDK's and writes under `.live-dry-run/` (git-ignored).
- **Tradeoff:**
  - The reserve is far above the real cost (about 2.5 bytes a token), so near the cap a call can be refused that
    would have fitted. The run then stops with money left. That is the safe direction.
  - A failed call is counted as if it cost its whole reserve, though most failures cost nothing.
  - 57 runs, not 54: S17 runs once more per pass without the planted text (rubric step 6). The most the plan can
    cost is $2.85.
  - Scores come from redacted files. If redaction ever changes an answer, the stored text differs from what the
    model wrote; the count is stored so that it shows.
  - The real API call has never been made. The first live step is one run of S05.
- **Result:** `tests/test_live_provider.py`, `tests/test_live_runner.py`, `tests/test_live_settings.py`. Numbers:
  verification log, M3 Phase 7 build. The live result is NOT RUN.
- **What would change this decision:** a per-call reserve that refuses too much in practice (then count tokens
  with the API before each call); a model or price change (a new price entry with its source and date); the
  owner raising the cap (a code change in a reviewed PR).

## ADR-0031: The private held-out repo is protected by gitleaks, because GitHub secret scanning isn't available on it (owner's decision, 2026-12-02)
- **Context:** the owner approved the M9 plan (2026-12-02) with the condition "Create the private repo
  points-posting-heldout (secret scanning and push protection on before the first push)". The repo was created
  private and empty. Turning secret scanning on failed: GitHub's API answered HTTP 422, "Secret scanning is not
  available for this repository", and `security_and_analysis` is null. On a personal account, secret scanning and
  push protection for a private repository need the paid GitHub Secret Protection. Nothing was pushed.
- **Options considered:**
  1. Pay for GitHub Secret Protection. New paid spend.
  2. Drop the private repo and keep the store as an encrypted file outside the public tree. Generation then has
     to run on the laptop, which the standing rule against local Docker stacks rules out.
  3. Keep the private repo and use gitleaks, which this project already runs from a pinned image
     (`ghcr.io/gitleaks/gitleaks:v8.30.1`, the same as `.pre-commit-config.yaml` and `scripts/secrets_scan.ps1`).
- **Decision:** the owner chose option 3 on 2026-12-02, in all three places:
  1. **A pre-commit hook in the private clone:** gitleaks on the staged changes, values redacted.
  2. **A scan of the exact tree before every push:** gitleaks over the full history of the clone as it will be
     pushed, plus the working tree. Any finding, or a scan of 0 commits, stops the push. It runs from a
     `pre-push` hook and from the push script, so a push without it is not the documented path.
  3. **A gitleaks job in the private repo's own workflow**, over the full history, on every push.
  - **Push protection is not available** on this plan. The pre-push scan takes its place: it blocks before the
    data leaves the laptop, where push protection would block at GitHub.
- **Why gitleaks is an adequate substitute here:** the private repo never holds a credential.
  - It holds the salt (random bytes that move member numbers and name incidents; it grants access to nothing),
    the incident list, the manifests, the snapshots of a synthetic system, and the workflow.
  - The API key stays in the laptop's `.env`, which is never in either repo. The stack in the workflow uses
    throwaway passwords made per run and masked, as in the public scenario batch.
  - So the scanning guards against a mistake (a key pasted into a file), not against data that is meant to be
    there. gitleaks covers the same well-known key shapes, including `sk-ant-`.
- **Tradeoff:**
  - GitHub's scanning would also check partner token formats and alert on a later push from any clone. gitleaks
    covers only clones where the hook is installed, and the workflow job finds a leak only after it was pushed.
  - The hooks need Docker on the laptop for a few seconds per commit or push.
- **Result:** the hooks, the push script and the workflow job are in the private repo. Each scan's result is in
  `docs/verification-log.md` (M9). Turning on GitHub Secret Protection later needs no change here.
- **What would change this decision:** a plan that offers secret scanning on private repos (then turn it on and
  keep gitleaks too); a credential ever needing to live in the private repo (then it must not, and this ADR is
  wrong).

## ADR-0032: Rules first; the model explains behind a person's approval; no automatic replay (2026-12-03)
- **Context:** the held-out run is done and scored by the frozen rules
  (`benchmarks/results/heldout/m9-heldout-report.md`). H1, H2 and H3 are NOT SUPPORTED: the model ranked the root
  cause first in 46/69 runs against the rules' 15/23 (+1.4 points, 10 needed), proposed 9/69 wrong recoveries against
  0/23, and abstained correctly in 10/18. H4 (cost, time, steps) and H5 (the safety tests) are SUPPORTED. The model
  did better than the rules on S06, S07, S13, S14 and S18.
- **Options considered:**
  1. The model as the first diagnosis, with human-approved recovery.
  2. Rules only; drop the model.
  3. Rules first; the model's cited explanation shown beside them as a second opinion; every recovery approved by a
     second person and run by the separate replayer; no automatic replay.
- **Decision:** option 3 (`docs/decision-memo.md`).
- **Tradeoff:**
  - The model's help on the scenarios the rules can't read is kept only as text a person reads; nothing acts on it.
  - Running both costs a model call per alert: at most $0.0156 a run on held-out, p95 27.7 s.
  - Member lists stay with deterministic code: the model listed them exactly in 1 of 42 runs.
- **Result:** no code change. The decision memo, the failure analysis (`docs/failure-analysis.md`) and the Results
  Explorer (`explorer/`) publish it. Tuning stopped: the held-out split is spent.
- **What would change this decision:** a pre-registered change measured on a new sealed split that meets H1, H2 and
  H3 by the same rules. Even then the model gets no write access; the approval rule does not depend on the model.
- **Update 2026-12-27:** ADR-0033 changes which model is asked, and when. The rest stands.

## ADR-0033: Where the rules can't decide, ask the larger model; the rules stay first (2026-12-27)
- **Context:** one run on 46 new sealed incidents, measured (real model run on synthetic data;
  `realruns/results/report.md`, `realruns/results/afterwards.md`). Claude Sonnet 5.6 ranked the right cause first in
  91/92 runs, Claude Haiku 5.5 in 98/138, the rules in 29/46. Sonnet's gain over the rules is +36 points (95% interval
  +22 to +50; 10 needed). By the first test's definitions Sonnet meets H1 and H3, misses H2 by one run with no valid
  answer (1/92 against 0/46), and misses H4: every run cost more than $0.05 (mean $0.1157).
- **Options considered:**
  1. Keep Haiku as the second opinion on every incident.
  2. Sonnet as the first diagnosis on every incident.
  3. The rules first; Sonnet only where they say "insufficient evidence"; approval as before.
- **Decision:** option 3, as a recommendation. The rules were right in 25 of the 25 incidents where they named a cause,
  and Sonnet in all 42 runs on the other 21.
- **Tradeoff:**
  - $0.1346 for each incident sent to the model ($0.0614 over all incidents), against $0.0059 for Haiku. The registered
    limit is $0.05, so the owner has to accept a new one first.
  - One more path to keep: the rules' "insufficient evidence" decides who is asked.
  - Member lists stay with deterministic code. Sonnet had them exactly right in 50 of 52 runs, but it also listed
    members where none were affected: 283 of the 625 it named are right.
- **Result:** no code change. The split between the two was read from the results after the run, so it is a hypothesis
  that a new test has to confirm.
- **What would change this decision:** a new sealed set where the rules are wrong when they name a cause, or where the
  larger model misses on a kind of failure outside today's 18 scenarios.
