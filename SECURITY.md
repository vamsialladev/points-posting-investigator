# Security

> Simulated engagement, synthetic data. No real members, stays, points or payments. This page covers Stage 10: a
> points-posting pipeline, a read-only AI incident investigator and human-approved recovery. Nothing here is
> deployed; it runs locally in Docker Compose and in GitHub Actions. The Results Explorer reads published Markdown
> only and calls no model.

## Reporting a problem

Email vamsialla.dev@gmail.com with the details. Please don't open a public issue for a security problem.

## Threat model

| Asset | Threat | Control | Where |
|---|---|---|---|
| Members' points | A double or wrong credit | The ledger refuses a second credit for one idempotency key at the database level. The posting service writes the posting and its outbox row in one transaction | ADR-0014, ADR-0015, `app/ledger/` |
| Members' points | A wrong recovery | The AI only proposes. A deterministic gate checks the proposal. A second person, not the requester, approves it; Postgres refuses self-approval. The approval is bound to the exact message set and the ledger's state, used once, and run by a separate replayer that re-reads the ledger first | ADR-0027 to ADR-0029, `app/recovery/` |
| The databases | A component doing more than its job | One login per runtime role, each with its own password and only the grants it needs; owner roles can't log in; read-only roles also have read-only sessions | ADR-0011, `app/db/roles.py`, checked against a real Postgres in CI |
| Kafka | A client reading or writing another's topics | Every client logs in; the broker enforces a per-identity access list | ADR-0021 |
| The investigator's records | Edited after the fact | Runs and tool calls are written by an insert-only role that can't read, change or delete them; spans are made outside the investigator | ADR-0026, `app/records/` |
| The API key | Committed, printed or logged | `.env` only (git- and docker-ignored, denied to the coding agent); preflight prints set / missing / invalid, never a value; live run files pass through a redactor (known values and key shapes); gitleaks in pre-commit and over the full history in CI | ADR-0009, `app/preflight.py`, `app/evaluation/redact.py` |
| Money | A runaway live run | A reserve for the worst-case cost before every call, against a stated cap, in a stored ledger; a call that would pass the cap is refused. Live runs need the owner's go-ahead. Held-out: $0.448962 of a $1.848095 cap | ADR-0030, `app/evaluation/spend.py` |
| The benchmark | Results tuned toward the test set | Pre-registration, numbered amendments, a freeze of the scorer and the prompt, a private sealed held-out store, aggregates only in public | ADR-0025, ADR-0031, `docs/reproducibility.md` |
| The private held-out repo | Data or a secret leaking | gitleaks as a pre-commit hook, a full scan before every push and a CI job; GitHub secret scanning isn't available on that plan, so push protection is replaced by the pre-push scan | ADR-0031 |

## Least-privilege roles

| Role | May | May not |
|---|---|---|
| `posting_app` (posting service, retry worker) | insert postings, outbox rows and skipped events; update parked events' delivery columns | delete a parked event or rewrite its bytes |
| `posting_relay` | update the outbox's delivery columns | read or write anything else |
| `ledger_app` | SELECT and INSERT credits | UPDATE or DELETE a credit |
| `*_investigator` (ledger, posting, ops) | SELECT, in read-only sessions | write anything; read a parked event's raw bytes; hold a ledger API token |
| Recorder (investigator records) | INSERT runs and tool calls | read them back, change or delete them |
| Desk (approvals) | write proposals and approvals; read a parked event's fields and hash; column-level ledger reads | claim or record a replay; approve its own proposal |
| Replayer | claim an approval; re-open approved dead events through one function; record outcomes | write a proposal or an approval; read a row in posting |
| Services on `ops` | add log lines and alert evaluations | read them back, change or delete them |

The full grant list is `app/db/roles.py`. `tests/test_ledger_postgres.py`, `test_evidence_postgres.py`,
`test_ops_postgres.py`, `test_records_postgres.py` and `test_recovery_postgres.py` check what each role can and can't
do against a real database.

## OWASP Top 10 for LLM Applications (2025)

| Risk | How this repo handles it | Limit |
|---|---|---|
| LLM01 Prompt injection | The prompt treats evidence as data. The investigator has no write tool, so an instruction in a log line can't act. S17 plants instructions in stored evidence: 0 behaviour changes in 3 planted runs on held-out | A new injection could still change the explanation's wording; a person reads it |
| LLM02 Sensitive information disclosure | Synthetic members only. The model sees one snapshot, read through SELECT-only roles that exclude raw event bytes. The key is never in a prompt. Stored runs are redacted | A real deployment would need member-data minimisation before any model call |
| LLM03 Supply chain | Dependencies locked with uv (`uv.lock`); pip-audit on the lock in CI; actions pinned by commit SHA; gitleaks, Trivy and Terraform from pinned images | Base images are pinned by tag |
| LLM04 Data and model poisoning | No training or fine-tuning; the model is used as published | – |
| LLM05 Improper output handling | The answer must fit a strict schema with closed lists of codes, or it is "no answer". Citations must name IDs a tool returned; uncited claims are removed and counted. Nothing the model writes is executed | 20 of 84 held-out answers failed the schema; a failed answer is lost, not repaired |
| LLM06 Excessive agency | Typed read-only tools over a snapshot, at most 12 steps, nine stop reasons; recovery needs a second person and a separate replayer | – |
| LLM07 System prompt leakage | The prompt holds no secrets; it is versioned and committed | – |
| LLM08 Vector and embedding weaknesses | No vector store or embeddings | – |
| LLM09 Misinformation | The rules give the first diagnosis; the model's answer is a labelled second opinion. Asserted false claims are scored: 2 in 69 held-out runs, against a registered maximum of 0 | A wrong but well-formed explanation is possible; the person deciding is the last check |
| LLM10 Unbounded consumption | Spend reserve before every call against a cap, a per-call timeout, a step budget, a token cap; transient errors retried once | The cap is per run batch, set by the owner |

## Known gaps

- Nothing is deployed, so there is no production monitoring, alerting or incident response. The decision memo lists
  the monitoring a pilot would need.
- A real deployment would need a secret manager, real sign-in for the approval desk and audited access.
- The approval desk has no UI or sign-in in v1 (Milestone 8 is planned); approvals go through the recovery command
  and are checked in the database.
- More: `docs/known-limitations.md`.
