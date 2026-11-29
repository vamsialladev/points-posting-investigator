# Data dictionary (Milestone 2)

Simulated system, synthetic data. Shapes follow Stage 9 (`loyalty-support-modernization`): members `GR-#####`, stays
`BR-####` / `ML-####`, ledger entries `L-#######`, tenant `hg-demo`, 10 points per US dollar of room rate.

## `stay.checked_out` (Avro, `schemas/stay.checked_out.v1.avsc`)
| Field | Meaning |
|---|---|
| `event_id` | UUID; the event's identity. A resend keeps it |
| `occurred_at` | when the checkout happened (UTC, ms) |
| `tenant` | `hg-demo` |
| `property` | `beach-resort` or `mountain-lodge` |
| `stay_id` | `BR-####` or `ML-####`, matching the property |
| `member_number` | `GR-#####`; also the Kafka message key |
| `revision` | 1 for the original; higher for a correction (D10) |
| `check_in`, `check_out`, `nights` | dates, and nights = the difference |
| `room_rate_cents` | the only amount that earns points |
| `taxes_cents`, `fees_cents` | carried, never earn |
| `currency` | `USD` only |
| `correlation_id` | carried through every hop and log line |

## Posting database (`posting`)
| Table | One row per | Key columns |
|---|---|---|
| `posting` | posted stay revision | `event_id` (PK), `UNIQUE(stay_id, revision)`, `stay_points`, `credited_points` (the difference for a correction), `ledger_entry_id` |
| `outbox` | `points.posted` message to publish | `status` (pending, in_flight, published, dead), `message_key` (member), `payload`, `trace_context` |
| `parked_event` | event waiting for a retry | the original bytes, `status` (pending, in_flight, done, dead), `attempts`, `transient_failures`, `error_class` |
| `skipped_event` | stale revision, not credited | `event_id` (PK), `revision`, `latest_revision`, `reason` |

## Investigator database (`investigator`, the investigator's own records; ADR-0026, ADR-0027)
Runs are written only by `investigator_recorder`, which may INSERT and nothing else. Since Phase 5 the approval
desk (`investigator_desk`) may read a stored run. No role may UPDATE or DELETE anything here.

Recovery records (ADR-0027), all append-only. People's names are simulated local principals.

| Table | One row per | Key columns | Who may insert |
|---|---|---|---|
| `recovery_proposal` | version of a proposal | `proposal_id` + `version` (PK), `run_id` (a stored run), `action`, `root_cause`, `requested_by`, `message_set` (events with origin and digest, never bytes), `ledger_state` (the ledger's credits for the events' stays: key, stay, points, entry ID; ADR-0028), `binding_hash` (covers both) | desk |
| `recovery_approval` | approval of one version | `approval_id` (PK), `proposal_id` + `version` (unique), `requested_by`, `binding_hash` (all four must match the proposal), `approved_by` (not the requester), `expires_at` | desk |
| `replay_claim` | executed approval | `approval_id` (PK: single use), `executor` | replayer |
| `replay_outcome` | approval and event | `approval_id` + `event_id` (PK), `outcome` (`reopened`, `already_posted`, `not_dead`, `changed`, `missing`, `ineligible`, `held`) | replayer |
| `recovery_audit` | proposal, approval, refusal or replay step | `kind`, `run_id` (a stored run; null only for `not_found`, a request that named nothing stored, ADR-0028), `proposal_id`, `version`, `approval_id`, `actor`, `detail` (codes, counts, IDs) | desk, replayer |

Runs and tool requests:

| Table | One row per | Key columns |
|---|---|---|
| `investigation_run` | investigator run | `run_id` (PK), `provider`, `model`, `prompt_version`, `tools`, `question`, `stop_reason`, `steps`, `tool_calls`, `denied_calls`, `false_claims`, `input_tokens`, `output_tokens`, `cost_usd`, `duration_ms`, and exactly one of `answer` (verified) or `fallback` (the rules' report) |
| `tool_call` | tool request, allowed or denied | `run_id`, `position`, `step`, `tool`, `decision`, `reason`, `arguments` (names only when denied), `evidence_ids`, `duration_ms` |

## Ledger database (`ledger`, the mock system of record)
| Table | One row per | Key columns |
|---|---|---|
| `credits` | credit | `entry_id` `L-#######`, `UNIQUE(idempotency_key)` = `stay_id:revision`, `request_hash`, `points` (negative only for a correction) |

Besides the ledger app and the investigator's reader, two read-only roles read four columns of `credits`
(`entry_id`, `idempotency_key`, `stay_id`, `points`): `ledger_desk` and `ledger_replayer` (ADR-0028). Neither can
read a member number or write.

## Mapping to Stage 9's `PostingQueueItem`
Stage 9 shows agents a posting queue item. This is where each of its fields comes from in Stage 10:

| Stage 9 field | Stage 10 source |
|---|---|
| `item_id` | the event's `event_id` (posting or parked row) |
| `member_number` | `member_number` |
| `stay_id` | `stay_id` |
| `points` | `posting.credited_points` (or, while waiting, the points the plan would credit) |
| `queued_at_utc` | `parked_event.parked_at`, or the event's `occurred_at` |
| `expected_post_at_utc` | `parked_event.next_attempt_at` while parked; not modelled for events in flight |
| `posts_entry_id` | `posting.ledger_entry_id` once posted |

The Stage 9 adapter that reads these is M11 (v2).
