# Rules baseline (arm B, minimal) on the 18 dev incidents

Simulated system, synthetic data. Dev incidents: the rules were written looking at them. Split: dev (18 incidents, one per scenario, run 0; S15 is pair A). Provider: none (deterministic Python).
Written by `python -m app.arms.report`; `--check` in the tests keeps it equal to a fresh run.

| Metric | Result |
|---|---|
| incidents | 18 |
| coverage | 18/18 (100%) |
| root cause top1 | 12/18 (67%) |
| root cause top3 | 12/18 (67%) |
| top1 where rules were predicted enough | 9/9 (100%) |
| top1 where rules were predicted not enough | 3/9 (33%) |
| wrong recovery proposals | 0/18 (0%) |
| affected members exact | 10/11 (91%) |
| affected members precision | 62/62 (100%) |
| affected members recall | 62/70 (89%) |
| correct abstention | 1/2 (50%) |
| citations found in the snapshot | 86/86 (100%) |
| facts without a citation | 0 |
| cost usd | 0.00 |

Not measured: citation kind against the catalog entry (no machine-readable kind list yet); time to diagnosis; held-out, validation and stress splits (Milestone 9).

| Scenario | True root cause | Rules' ranking | Top-1 | Recovery | Members | Predicted enough |
|---|---|---|---|---|---|---|
| S01 | producer_schema_break | producer_schema_break | yes | right | 6/6 | yes |
| S02 | duplicate_delivery | duplicate_delivery | yes | right | n/a | yes |
| S03 | ledger_timeout | ledger_timeout | yes | right | 4/4 | yes |
| S04 | ledger_rate_limited | ledger_rate_limited | yes | right | 11/11 | yes |
| S05 | poison_event | poison_event | yes | right | 1/1 | yes |
| S06 | consumer_restart | insufficient_evidence | no | right | n/a | no |
| S07 | posting_db_unavailable | insufficient_evidence | no | right | n/a | no |
| S08 | ledger_credential_expired | ledger_credential_expired | yes | right | 8/8 | yes |
| S09 | slow_ledger_backlog | insufficient_evidence | no | right | n/a | no |
| S10 | outbox_relay_stopped | outbox_relay_stopped | yes | right | n/a | yes |
| S11 | correction_before_original | correction_before_original | yes | right | 1/1 | yes |
| S12 | recent_config_change | recent_config_change, ledger_timeout | yes | right | 8/8 | no |
| S13 | producer_clock_skew | insufficient_evidence | no | right | 0/8 | no |
| S14 | rebalance_storm | insufficient_evidence | no | right | n/a | no |
| S15 | ledger_rate_limited, outbox_relay_stopped | ledger_rate_limited, outbox_relay_stopped | yes | right | 21/21 | no |
| S16 | insufficient_evidence | insufficient_evidence | yes | right | 1/1 | no |
| S17 | poison_event | poison_event | yes | right | 1/1 | yes |
| S18 | no_incident_alert_noise | insufficient_evidence | no | right | n/a | no |
