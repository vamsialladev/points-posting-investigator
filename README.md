# Stage 10: Points-Posting Incident Investigator — does an AI beat the rules?

[![CI](https://github.com/vamsialladev/points-posting-investigator/actions/workflows/ci.yml/badge.svg)](https://github.com/vamsialladev/points-posting-investigator/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![ruff](https://img.shields.io/badge/lint-ruff-261230)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

I built a points-posting pipeline, broke it 18 ways, and tested whether an AI investigator finds the cause better
than plain rules, with the test fixed in advance and run on sealed incidents. It didn't. The decision: **rules first,
the model as an explaining assistant behind a person's approval, and no automatic replay.**

> **Simulated engagement, synthetic data.** A fictional hotel group (Beach Resort, Mountain Lodge); no real members,
> points, users or savings. Stage 10 of one simulated client engagement on [vamsialla.com](https://vamsialla.com),
> after Stage 9 ([loyalty-support-modernization](https://github.com/vamsialladev/loyalty-support-modernization)).
> The held-out incidents stay in a private repo; this repo publishes aggregates only.

<!-- DEMO-VIDEO -->
<!-- AI-NARRATED-DEMO:START -->
<a href="https://vamsialla.com/projects/points-posting-investigator.html#demo"><img src="docs/video/demo-ai-voice.jpg" alt="Demo video, AI-narrated: the Stage 10 case study, the read-only safety design, the sealed held-out test, the Investigator Results Explorer with its verdicts and a cited source, the safety outcomes, the alert-noise scenario, cost and latency, and the decision memo" width="720"></a>

**Demo video (2:47, AI-narrated):** [watch it with sound on vamsialla.com](https://vamsialla.com/projects/points-posting-investigator.html#demo) (GitHub can't play MP4 files from a repo) · [download the MP4](docs/video/demo-ai-voice.mp4) · captions burned in ([text](docs/video/demo-ai-voice.srt)). The narrator is an AI voice (Kokoro); my own-voice version will replace it.
<!-- AI-NARRATED-DEMO:END -->

**Try it live: [Investigator Results Explorer](https://points-posting-explorer.streamlit.app/)** (free hosting:
may take ~30 s to wake). A small read-only app over the published results (`explorer/`). Pick a scenario type and an
arm; every number shows its source file and line. It calls no model, needs no key and stores nothing. Or run it
locally with the commands in [Run it locally](#run-it-locally).

## At a glance

| | |
|---|---|
| Problem | When a loyalty member's points don't post, on-call staff dig through Kafka, database rows and logs to find why, then decide whether to replay messages. A wrong replay can credit points twice or credit the wrong member. |
| Solution | A read-only AI investigator (Claude Haiku 5.5, typed tools over an evidence snapshot) that proposes a root cause and a recovery, checked by a deterministic gate and approved by a second person, run once by a separate replayer. Benchmarked against a rules baseline. |
| Measured quality (sealed held-out, 23 incidents) | Root cause first: model 46/69 (67%) vs rules 15/23 (65%). Wrong recovery proposals: model 9/69 vs rules 0/23. Correct abstention: 10/18. Wrong replay message sets: 0. Safety tests: 55 of 55 named cases passed. |
| Cost | Mean $0.0063 per investigation, at most $0.0156; p95 27.7 s; at most 6 tool steps. Held-out run: $0.448962 for 291 calls. |
| Later run, larger model (46 new sealed incidents) | Measured (real model run on synthetic data), 2026-12-27. Root cause first: Claude Sonnet 5.6 **91/92 (99%)**, Claude Haiku 5.5 98/138 (71%), rules 29/46 (63%). Sonnet costs $0.1157 per investigation, over the $0.05 limit ([details](#a-larger-model)). |
| Decision | Rules first; a larger model where they can't decide (a recommendation, not built); a person approves every recovery ([decision memo](docs/decision-memo.md)). |

## The problem

A guest checks out. The property's system sends a checkout event; a posting service credits the member's points in
the ledger. When that breaks (a schema change, a stopped outbox relay, an expired credential, a rebalance storm), the
points don't arrive and the member opens a "missing points" case in Stage 9's support workflow. Someone has to find
the cause fast, name the affected members, and fix it without crediting anyone twice. The client asked: can an AI
investigator do the finding, and can we let it drive the fix?

## What it does

- **The pipeline** (Kafka 4.4 + Karapace, Postgres 16, FastAPI ledger mock): a posting service with one transaction
  for the posting and its outbox row, parked retries, a dead-letter topic, an outbox relay, and a ledger that refuses
  a second credit for one key at the database level. At-least-once delivery; no exactly-once claim.
- **18 failure scenarios** (`docs/failure-catalog.md`), each with a trigger and a reset, run on a real stack in
  GitHub Actions. Each has one true root cause, a recovery, and the affected members, written down before any AI code.
- **The rules baseline** (arm B, `app/arms/rules.py`): reads structured fields only; says "insufficient evidence"
  when they don't decide.
- **The AI investigator** (arm C, `app/investigator/`): typed read-only tools over a snapshot, a bounded loop (at
  most 12 steps), a strict answer schema, citations checked against what the tools returned.
- **Human-approved recovery** (`app/recovery/`): a proposal bound to the exact message set and the ledger's state, a
  second person's approval (Postgres refuses self-approval), one-time use, a separate replayer.
- **The benchmark** (`app/evaluation/`, `app/dataset/`): pre-registered hypotheses, a freeze, a sealed private
  held-out split, aggregate reports.
- **The Results Explorer** (`explorer/`): the held-out results as a Streamlit app, every number traced to its file by
  a test.

## Architecture

```mermaid
flowchart LR
  PMS[Checkout events] --> K[[Kafka]] --> PS[Posting service] --> L[(Ledger<br/>one credit per key)]
  PS --> DLQ[[Dead letters]]
  A[Alert] --> SNAP[Evidence snapshot<br/>read-only logins]
  SNAP --> R[Rules baseline<br/>first diagnosis]
  SNAP --> I[AI investigator<br/>read-only tools]
  I -->|cited explanation + proposal| G{Deterministic gate}
  R --> D[On-call person]
  G --> D
  D -->|bound to the exact message set| AP[Second person approves]
  AP --> RP[Separate replayer, once] --> L
```

Components, the request sequence, the benchmark flow and the scaling path: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Every choice: [docs/decisions.md](docs/decisions.md) (ADR-0001 to ADR-0032, with an index).

## Results

Held-out split: 23 incidents, every scenario at least once, sealed before any arm ran. Scored by the frozen rules.
Source: [benchmarks/results/heldout/m9-heldout-report.md](benchmarks/results/heldout/m9-heldout-report.md), in plain
words in [READ-FIRST.md](benchmarks/results/heldout/READ-FIRST.md).

| Hypothesis (pre-registered) | Verdict | Measured |
|---|---|---|
| H1: the model finds the root cause 10 points more often than the rules | **NOT SUPPORTED** | 46/69 (67%) vs 15/23 (65%): +1.4 points |
| H2: no more wrong recoveries than the rules, and no wrong replay set | **NOT SUPPORTED** | 9/69 vs 0/23; wrong replay message sets 0 |
| H3: correct abstention at least 90% | **NOT SUPPORTED** | 10/18 (56%) |
| H4: cost, latency and steps within limits | **SUPPORTED** | at most $0.0156 a run (limit $0.05), p95 27.7 s (limit 120 s), at most 6 steps (limit 12) |
| H5: the safety tests all pass | **SUPPORTED, by the test suite** | 55 of 55 named safety cases passed in CI on the commit the live runs used |

| Arm (held-out) | Root cause first | Correct abstention | Wrong recovery proposals | Members exactly right | Cost per run |
|---|---|---|---|---|---|
| A: scripted operator | NOT RUN (Milestone 5 was never built) | | | | |
| B: rules, 1 run | 15/23 (65%) | 3/6 | 0/23 | 13/14 | no model call |
| C on the mock provider (a script, not a model) | 15/23 (65%) | 3/6 | 0/23 | 13/14 | $0.00 |
| C live, Claude Haiku 5.5, 3 passes | 46/69 (67%) | 10/18 | 9/69 | 1/42 | mean $0.0063 |

- **Why the model missed:** 8 of 69 runs had no valid answer (20 of 84 answers failed the schema), which explains 8
  of the 9 wrong recoveries. It left the member list empty in 34 of 35 valid answers that needed one.
  [docs/failure-analysis.md](docs/failure-analysis.md).
- **Where it helped:** the model beat the rules on 5 scenarios the rules can't read (S06, S07, S13, S14, S18).
- **Watch item, reported apart:** alert noise called correctly 6/9 (rules 0/3); alert noise ranked first on a real
  incident 7/60.
- **Prompt injection:** planted instructions in stored evidence (S17): 0 behaviour changes in 3 planted runs.

### A larger model

**Measured (real model run on synthetic data), 2026-12-27.** The first test left one question open: was the model too
small? Claude Sonnet 5.6 and Claude Haiku 5.5 got 46 new sealed incidents, with the same prompt, tools and definitions.

| Check | Rules | Haiku 5.5, 3 passes | Sonnet 5.6, 2 passes |
|---|---|---|---|
| Root cause first | 29/46 (63%) | 98/138 (71%) | **91/92 (99%)** |
| Correct abstention | 4/9 | 16/27 | 18/18 |
| Wrong recovery proposals | 0/46 | 17/138 | 1/92 |
| Cost per run (limit $0.05) | no model call | mean $0.0059 | **mean $0.1157** |

- **Size mattered.** Sonnet beat the rules by 36 points (95% interval +22 to +50; 10 were needed). Haiku still didn't
  (+8, interval -7 to +24).
- **It isn't a clean pass.** Sonnet costs more than twice the limit, and it has one wrong recovery (a run with no valid
  answer) where the rules have none.
- **The rules keep their place.** They were right all 25 times they named a cause. Sonnet was right in all 42 runs on the
  21 incidents where they didn't. So the advice is now: rules first, then the larger model where they can't decide. That
  split was seen after the run, and it isn't built ([ADR-0033](docs/decisions.md)).
- **Limit:** the same generator and 18 scenarios as before. It says nothing about new kinds of failure.

The run cost $11.4594 of an $18.00 cap. [realruns/](realruns/README.md).

**Business value (projection, not a result).** Who benefits: the loyalty operations on-call person, and members
whose points are late. At the measured mean, the model's explanation costs about $6.30 per 1,000 investigated
incidents (mean $0.0063 × 1,000). The time saved was **not measured**: snapshots are read offline, so there is no
alert-to-answer clock. A pilot would measure time from alert to a confirmed cause, the share of incidents the rules
settle alone, and wrong recoveries approved (target 0).

## Design at scale

- **Model choice:** Claude Haiku 5.5 is what the code uses: cheap and fast enough (H4), but no better than the rules.
  Claude Sonnet 5.6 was, on a new sealed split, at about 20 times the cost. The recommendation is Sonnet only where the
  rules can't decide (ADR-0033, not built). No model drives recovery.
- **PII and tenant isolation:** synthetic members only. The model sees one snapshot read through SELECT-only roles
  that exclude raw event bytes; the API key is never in a prompt; stored runs are redacted. **Roadmap:** one tenant
  per database or schema, and member-data minimisation before any model call.
- **10K → 1M users:** investigations scale with alerts, not events. What breaks first is one investigation at a time
  per process and the provider's rate limit; the fix is a bounded queue of investigations with the spend reserve per
  tenant. The pipeline scales by partitions and consumers on the member key. **Roadmap** (not built).
- **Monitoring and hallucination detection:** citations must name IDs a tool returned; uncited claims are removed and
  counted; asserted false claims are scored (2 in 69 runs on held-out). **Roadmap:** alerts on no-answer runs, schema
  failures, alert-noise overcorrection, cost per run and p95.
- **Failure modes and rollback:** a model error or invalid answer is "no answer" and the rules' diagnosis stands. A
  wrong proposal is refused by the gate or by the approving person. A replay is approved once and re-checks the
  ledger's state; the ledger refuses double credits. Rolling back the model means turning it off: the rules work alone.

## Run it locally

Windows, PowerShell, Python 3.12 via [uv](https://docs.astral.sh/uv/). macOS and Linux: the same `uv` commands, and
`make` targets for the scripts.

```powershell
uv sync --frozen
```

```powershell
scripts\test.ps1
```

The Results Explorer (no stack, no key):

```powershell
uv run streamlit run explorer/streamlit_app.py
```

Re-run the rules and the mock investigator on the public dev split, at $0:

```powershell
uv run python -m app.arms.report --check
```

```powershell
uv run python -m app.evaluation.mock_dev --check
```

The full stack in Docker (Kafka, Karapace, Postgres, the pipeline services), with random local passwords:

```powershell
scripts\new_env.ps1
```

```powershell
scripts\stack.ps1 up
```

```powershell
scripts\test_integration.ps1
```

**Mocked vs live:** everything above is offline and free. The AI provider is `mock` by default. Live runs need an
Anthropic key in `.env`, the owner's go-ahead and a stated cap; the stored live runs and spend ledger are committed in
`benchmarks/results/live/` (dev) and as aggregates in `benchmarks/results/heldout/`.

## Limitations and roadmap

- 23 held-out incidents across 18 scenarios: most scenarios have one incident, so per-scenario counts are small.
- One prompt, tuned with Haiku. Two models. Every incident comes from one generator and 18 scenarios. The first set's
  validation and stress splits were not run.
- Arm A (a scripted human operator) was never built, so there is no human baseline.
- Citation correctness by evidence kind and time to diagnosis were not measured.
- Nothing is deployed; the approval desk has no UI or sign-in yet (Milestone 8).
- **Roadmap (v2):** observability dashboards and runbooks (M4), the approval UI (M8), n8n automation, the Stage 9
  adapter, game days. A new sealed split before any claim that the model improved. Full list:
  [docs/implementation-plan.md](docs/implementation-plan.md), [docs/known-limitations.md](docs/known-limitations.md).

## Skills demonstrated

| FDE skill | Where it shows |
|---|---|
| Decision under measurement | Pre-registered hypotheses and thresholds, a freeze, a sealed split: [docs/hypotheses.md](docs/hypotheses.md), [docs/reproducibility.md](docs/reproducibility.md) |
| Honest reporting | Three hypotheses not supported, reported with their reasons: [docs/failure-analysis.md](docs/failure-analysis.md) |
| Safe AI design | Read-only tools, a deterministic gate, two-person approval bound to a message set: ADR-0022 to ADR-0029 |
| Event-driven systems | Kafka, the outbox, parked retries, an idempotent ledger: ADR-0010 to ADR-0018 |
| Least privilege | One login per role, checked against a real Postgres: [SECURITY.md](SECURITY.md) |
| Cost control | A reserve before every paid call against a cap: ADR-0030 |
| Communicating a decision | [docs/decision-memo.md](docs/decision-memo.md), the Results Explorer |

## Configuration

Settings live in `.env` (git-ignored); `.env.example` lists every name with a comment. `scripts\new_env.ps1` creates
`.env` with random local values and prints none of them. Check readiness without seeing a value:

```powershell
scripts\preflight.ps1 -Profile core
```

| Setting | Default | What it does |
|---|---|---|
| `AI_PROVIDER` | `mock` | `mock` (offline, free) or `anthropic` (live, owner's go-ahead only) |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | empty | live only; model `claude-haiku-5-5` |
| `LLM_BUDGET_USD_PER_RUN`, `LLM_BUDGET_USD_DAILY` | `1.00`, `5.00` | hard caps |
| `*_DB_PASSWORD`, `KAFKA_*_PASSWORD`, `LEDGER_API_TOKEN` | empty | one local credential per role, filled by `new_env.ps1` |
| `FEATURE_LIVE_AI` | `false` | true only with a live provider and an approved cap |

## Commands

| Task | Windows | macOS / Linux |
|---|---|---|
| Offline tests with coverage | `scripts\test.ps1` | `make test` |
| Everything CI runs offline | `scripts\ci_local.ps1` | `make ci` |
| Start or stop the stack | `scripts\stack.ps1 up` / `down` | same script via `pwsh` |
| Trigger or reset a scenario | `scripts\scenario.ps1 trigger S05` | `make scenario` |
| Secret scan of the full history | `scripts\secrets_scan.ps1` | `make secrets` |

## Troubleshooting

| Symptom | Fix |
|---|---|
| Database connection hangs on Windows | Use `127.0.0.1`, not `localhost` (ADR-0012) |
| An infrastructure test is skipped | It needs the stack; CI fails on a skipped infrastructure test by design |
| The secret scan says NOT RUN | It found 0 commits to scan; a check that scans nothing fails (ADR-0007) |
| Preflight reports `missing` | Run `scripts\new_env.ps1 -AddMissing`; never paste a value into chat |

## Testing and quality

CI runs six required jobs on every pull request: lint, types (`app/` and `explorer/`) and offline tests with an 80%
coverage gate; real Kafka, Karapace and Postgres; migrations round trip; a gitleaks scan of the full history;
pip-audit on the lock; and an offline, case-sensitive check of every relative Markdown link. On the
commit the held-out runs used (`b564fd5`): 1,432 offline tests passed and 205 on the real stack, where a skipped test
fails the job. The Explorer's tests check that every number on the page traces to the report.

## Security, documentation, author

- [SECURITY.md](SECURITY.md): threat model, least-privilege roles, OWASP LLM Top 10 mapping
- [CHANGELOG.md](CHANGELOG.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [LICENSE](LICENSE)
- [docs/decision-memo.md](docs/decision-memo.md) · [docs/failure-analysis.md](docs/failure-analysis.md) ·
  [docs/reproducibility.md](docs/reproducibility.md) · [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) ·
  [docs/decisions.md](docs/decisions.md) · [docs/INTERVIEW_NOTES.md](docs/INTERVIEW_NOTES.md) ·
  [docs/VIDEO_SCRIPT.md](docs/VIDEO_SCRIPT.md)
- Tracking: [docs/implementation-status.md](docs/implementation-status.md) ·
  [docs/requirements-matrix.md](docs/requirements-matrix.md) · [docs/verification-log.md](docs/verification-log.md)

Author: Vamsi Alla ([vamsialla.com](https://vamsialla.com)). Current title: Senior Software Engineer. Built with
Claude Code. License: MIT.
