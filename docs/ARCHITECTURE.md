# Architecture

Simulated system, synthetic data. A fictional hotel group's points-posting pipeline, an alert-triggered read-only
AI investigator, and human-approved recovery. The pipeline runs locally with Docker Compose and in GitHub Actions; no
part of it is deployed. The Results Explorer (`explorer/`) is a separate read-only app over the published results,
live on Streamlit Community Cloud at <https://points-posting-explorer.streamlit.app/> (no model, no key, no storage).

## 1. The whole system

```mermaid
flowchart LR
  subgraph Pipeline["Points-posting pipeline (Kafka, Postgres)"]
    PMS[Simulated PMS<br/>checkout events] --> K[[Kafka<br/>stay.checked_out]]
    K --> PS[Posting service]
    PS --> L[(Ledger<br/>one credit per key)]
    PS --> DLQ[[Dead-letter topic]]
    PS --> OB[(Outbox)] --> RL[Outbox relay] --> OUT[[points.posted]]
  end
  subgraph Evidence["Read-only evidence"]
    A[Alert rules] --> SNAP[Evidence snapshot<br/>read through SELECT-only logins]
  end
  Pipeline -. logs, lag, rows .-> SNAP
  SNAP --> R[Rules baseline<br/>first diagnosis]
  SNAP --> I[AI investigator<br/>typed read-only tools<br/>Claude Haiku 5.5]
  R --> D[On-call person]
  I -->|cited explanation<br/>and a proposal| G{Deterministic gate}
  G --> D
  D -->|proposal bound to<br/>the exact message set| AP[Second person approves]
  AP --> RP[Separate replayer<br/>runs it once]
  RP --> L
```

- **The rules answer first.** The investigator's root cause is a second opinion (`docs/decision-memo.md`).
- **The investigator can only read.** It works on a snapshot that was already read; its tools are typed and have no
  shell, SQL, network or write access (ADR-0022, ADR-0024).
- **Recovery needs two people.** The approval is bound to the exact message set and the ledger's state, can be used
  once, and is executed by a different login (ADR-0027 to ADR-0029).

## 2. One incident, step by step

```mermaid
sequenceDiagram
  autonumber
  participant AL as Alert rules
  participant EV as Evidence layer (read-only)
  participant RB as Rules baseline
  participant IN as Investigator (model)
  participant GT as Gate (Python)
  participant DK as Approval desk
  participant RP as Replayer
  AL->>EV: alert fires
  EV->>EV: read logs, lag, DLQ, outbox, ledger rows once (snapshot)
  EV->>RB: snapshot
  RB-->>DK: root cause or "insufficient evidence"
  EV->>IN: same snapshot, through typed tools
  IN-->>GT: cited diagnosis + recovery proposal
  GT-->>DK: valid proposal, or refused
  DK->>DK: requester proposes, a second person approves the exact message set
  DK->>RP: one-time approval
  RP->>RP: re-read the ledger state, refuse if it changed
  RP-->>DK: replayed once, or refused (audited)
```

1. An alert rule fires on stored metrics or logs.
2. The evidence layer reads what the alert needs once, through SELECT-only logins, into a snapshot.
3. The rules baseline reads structured fields and gives a root cause, or says "insufficient evidence" (ADR-0023).
4. The investigator reads the same snapshot through typed tools in a bounded loop (at most 12 steps, nine stop
   reasons) and hands in a cited answer that must fit a strict schema, or it is "no answer".
5. The gate checks the proposal against the closed recovery list and the cited evidence. A proposal that fails is
   refused. One that passes is still only a proposal: it can be wrong, which is why a person decides.
6. A person proposes the recovery. A different person approves it, bound to the exact message set.
7. The replayer, a separate login, re-reads the ledger, re-opens only the approved dead events, and records the
   outcome. The ledger refuses a second credit for one key at the database level.

## 3. Components

| Component | Code | Runs as | What it may touch |
|---|---|---|---|
| Producer, load generator | `app/pipeline/producer.py`, `loadgen.py`, `seed.py` | CLI | Kafka produce only (own identity) |
| Posting service | `app/pipeline/posting.py` | `posting` container | posting and outbox insert in one transaction; ledger API |
| Retry worker | `app/pipeline/retry.py` | `retry-worker` container | parked events' delivery columns; ledger API |
| Outbox relay | `app/pipeline/relay.py` | `relay` container | the outbox's delivery columns only |
| Ledger mock | `app/ledger/` | `ledger` container | SELECT/INSERT credits; no UPDATE or DELETE |
| Alert rules and telemetry | `app/ops/`, `app/telemetry/` | services, CLI | insert log lines and alert evaluations only |
| Evidence layer | `app/evidence/` | investigator side | SELECT-only logins on ledger, posting and ops; read-only sessions |
| Rules baseline (arm B) | `app/arms/rules.py` | CLI, benchmark | the snapshot only |
| Investigator (arm C) | `app/investigator/` | CLI, benchmark | the snapshot only; no network import allowed (`tests/test_investigator_readonly.py`) |
| Live provider | `app/evaluation/live_provider.py` | benchmark only, with the owner's key | the Anthropic API, behind a spend reserve (ADR-0030) |
| Run records | `app/records/` | recorder login | insert-only: runs and tool calls can't be read back or changed |
| Approval desk, replayer | `app/recovery/` | two separate logins | append-only recovery records; two database functions in posting; column-level ledger reads |
| Benchmark | `app/evaluation/`, `app/dataset/`, `app/scenarios/` | CLI, CI | snapshots, manifests, the private store (held-out) |
| Results Explorer | `explorer/` | Streamlit | the published Markdown report only |

Database roles and grants: `app/db/roles.py`, checked against a real Postgres in CI. Kafka identities and their
access lists: ADR-0021.

## 4. The pipeline (Milestone 2)

```mermaid
flowchart TB
  subgraph Kafka["Kafka 4.4 (KRaft) + Karapace"]
    IN[[stay.checked_out<br/>3 partitions, key = member]]
    DLQ[[stay.checked_out.dlq]]
    OUT[[points.posted]]
  end
  subgraph Posting["posting database (Postgres 16)"]
    PT[(posting)]
    OB[(outbox)]
    PK[(parked_event)]
    SK[(skipped_event)]
  end
  LEDGER[(ledger mock<br/>FastAPI + its own database)]
  LG[loadgen / producer<br/>simulated PMS] --> IN --> PS[posting service]
  PS -->|credit stay_id:revision| LEDGER
  PS -->|one transaction| PT & OB
  PS -->|failure| PK
  PS -->|stale revision| SK
  PS -->|never posts| DLQ
  PK --> RW[retry worker] -->|credit| LEDGER
  RW --> PT & OB
  RW -->|at the max| DLQ
  OB --> RL[outbox relay] --> OUT
```

How each piece behaves under failure: `docs/event-semantics.md`. Decisions: ADR-0010 to ADR-0018. At-least-once
delivery with an idempotent ledger; no exactly-once claim.

## 5. The benchmark

```mermaid
flowchart LR
  P[Pre-registration<br/>hypotheses, thresholds, catalog] --> S[18 scenarios<br/>triggered on a real stack in CI]
  S --> DEV[18 dev snapshots<br/>public]
  S --> PRIV[46 private incidents<br/>sealed by hash]
  DEV --> T[Tuning, amendments 1 to 10]
  T --> F[Freeze: scorer, prompt, tools]
  F --> HO[Held-out run<br/>rules, mock, live]
  PRIV --> HO
  HO --> REP[Aggregate report<br/>Markdown only]
  REP --> EX[Results Explorer]
```

`docs/reproducibility.md` lists the commands and the protections.

## 6. Scaling path (roadmap, not built)

| Load | What breaks first | Fix |
|---|---|---|
| More properties, same alert rate | Nothing: one investigation per alert, not per event | none |
| Many alerts at once | One investigation at a time per process; the provider's rate limit | a bounded queue of investigations, the reserve-before-call ledger per tenant |
| Busy pipeline | Consumer lag on 3 partitions | more partitions and consumers; the member key keeps per-member order |
| Several hotel groups | Shared databases | one tenant per database or schema; the snapshot already scopes reads |

More: `docs/scaling-and-limits.md`.
