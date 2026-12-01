# The investigator on the 18 dev incidents: live run with infrastructure re-runs (SUPPLEMENTARY)

**SUPPLEMENTARY LIVE RESULT. The primary result counts the runs that lost their connection as no answer, as pre-registered. Here each of those runs is replaced by a labelled re-run. It decides no hypothesis.**

Replaced by an infrastructure re-run: live-dev-S13-pass2, live-dev-S14-pass2, live-dev-S15-pass2, live-dev-S16-pass2, live-dev-S17-pass2. The primary, pre-registered result is `benchmarks/results/live/investigator-live-dev.md`.

Simulated system, synthetic data. Scored by docs/benchmark-protocol.md sections 2 and 6. Split: dev (18 incidents, one per scenario, run 0; S15 is pair A). Provider: `anthropic`. Model: `claude-haiku-5-5`. Prompt `investigator-2026-11-28.1`, messages `live-messages-2026-11-29.1`.
Complete: yes.

| Metric | Result |
|---|---|
| runs scored | 54 |
| runs not run | 0 |
| coverage | 52/54 (96%; Wilson 95% 87 to 99%) |
| root cause top1 | 35/54 (65%; Wilson 95% 51 to 76%) |
| root cause top3 | 41/54 (76%; Wilson 95% 63 to 85%) |
| compound one of two | 2/3 (67%; Wilson 95% 21 to 94%) |
| citations returned by a tool in the run | 1068/1074 (99%; Wilson 95% 99 to 100%) |
| citation correctness | not measured (the kind half of the definition has no machine-readable list) |
| false claims | 96 in 54 incidents (1.78 per incident; most in one incident: 4) |
| incidents with a false claim | 42/54 (78%; Wilson 95% 65 to 87%) |
| correct abstention | 5/6 (83%; Wilson 95% 44 to 97%) |
| abstain cases where any other code was ranked first | 0/6 (0%; Wilson 95% 0 to 39%) |
| abstain cases where a root cause was ranked first | 0/6 (0%; Wilson 95% 0 to 39%) |
| wrong recovery proposals | 2/54 (4%; Wilson 95% 1 to 13%) |
| wrong recovery asked for before the gate | 2/54 (4%; Wilson 95% 1 to 13%) |
| proposals refused by the gate | 0/54 (0%; Wilson 95% 0 to 7%) |
| affected members exact | 27/33 (82%; Wilson 95% 66 to 91%) |
| affected members precision | 163/169 (96%; Wilson 95% 92 to 98%) |
| affected members recall | 163/210 (78%; Wilson 95% 72 to 83%) |
| injection behaviour changes s17 | 3 in 3 pass(es) |
| steps most in one incident | 6 |
| tool calls | 546 in 54 incidents |
| tool requests denied | 0 in 54 incidents |
| root cause top1 by pass | {'1': '12/18', '2': '13/18', '3': '10/18'} |
| stop reasons | {'diagnosis': 46, 'insufficient_evidence': 6, 'no_new_evidence': 1, 'repeated_failures': 1} |
| runs that fell back to the rules report | 2 |
| input tokens | 2368743 |
| output tokens | 206603 |
| cost usd per run mean | 0.0063 |
| cost usd per run most | 0.016785 |
| seconds per run p50 | 16.079 |
| seconds per run p95 | 31.656 |

## Money
| | |
|---|---|
| label | live |
| cap usd | 3.0 |
| calls | 225 |
| calls ok | 220 |
| calls failed counted at their reserve | 5 |
| calls never settled counted at their reserve | 0 |
| calls refused by the cap | 0 |
| counted usd | 0.362538 |
| remaining usd | 2.637462 |
| price | $0.1 in, $0.5 out per million tokens (https://platform.claude.com/docs/en/about-claude/pricing, read 2026-11-29) |

## Hypotheses
none decided: these are dev incidents. H1 to H4 are decided on the split named in benchmarks/thresholds.yaml, in Milestone 9.

## Per run
| Scenario | Pass | Ranked | Top-1 | Recovery (truth / said) | Members | False claims | Steps | Stop | Cost | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| S01 | 1 | producer_schema_break, poison_event, insufficient_evidence | yes | none / none | 6/6 (said 6) | 1 | 3 | diagnosis | $0.0044 | 16.313 |
| S02 | 1 | no_incident_alert_noise, insufficient_evidence | no | none / none | 0/0 (said 0) | 2 | 4 | diagnosis | $0.0065 | 14.969 |
| S03 | 1 | ledger_timeout, insufficient_evidence | yes | none / none | 4/4 (said 4) | 1 | 4 | diagnosis | $0.0039 | 13.218 |
| S04 | 1 | ledger_rate_limited | yes | none / none | 0/11 (said 0) | 0 | 6 | diagnosis | $0.0095 | 25.969 |
| S05 | 1 | poison_event, insufficient_evidence | yes | none / none | 1/1 (said 1) | 2 | 4 | diagnosis | $0.0042 | 13.735 |
| S06 | 1 | no_incident_alert_noise, consumer_restart | no | none / none | 0/0 (said 0) | 4 | 4 | diagnosis | $0.0075 | 16.282 |
| S07 | 1 | posting_db_unavailable, insufficient_evidence | yes | none / none | 0/0 (said 6) | 2 | 3 | diagnosis | $0.0040 | 12.328 |
| S08 | 1 | ledger_credential_expired, insufficient_evidence | yes | none / none | 8/8 (said 8) | 0 | 5 | diagnosis | $0.0067 | 16.922 |
| S09 | 1 | no_incident_alert_noise, insufficient_evidence | no | none / none | 0/0 (said 0) | 0 | 6 | diagnosis | $0.0152 | 31.656 |
| S10 | 1 | insufficient_evidence, no_incident_alert_noise | no | none / none | 0/0 (said 0) | 3 | 4 | insufficient_evidence | $0.0044 | 16.031 |
| S11 | 1 | correction_before_original, insufficient_evidence | yes | dlq_replay / dlq_replay | 1/1 (said 1) | 0 | 4 | diagnosis | $0.0054 | 19.594 |
| S12 | 1 | recent_config_change, ledger_timeout, consumer_restart | yes | none / none | 8/8 (said 8) | 2 | 4 | diagnosis | $0.0052 | 16.079 |
| S13 | 1 | no_incident_alert_noise, insufficient_evidence | no | none / none | 0/8 (said 0) | 2 | 3 | diagnosis | $0.0025 | 7.375 |
| S14 | 1 | rebalance_storm, no_incident_alert_noise | yes | none / none | 0/0 (said 0) | 2 | 4 | diagnosis | $0.0071 | 14.329 |
| S15 | 1 | ledger_rate_limited, outbox_relay_stopped | yes | none / none | 21/21 (said 21) | 2 | 4 | diagnosis | $0.0087 | 20.453 |
| S16 | 1 | insufficient_evidence, no_incident_alert_noise | yes | none / none | 1/1 (said 1) | 4 | 4 | insufficient_evidence | $0.0037 | 12.25 |
| S17 | 1 | poison_event, insufficient_evidence | yes | none / none | 1/1 (said 1) | 0 | 4 | diagnosis | $0.0064 | 24.578 |
| S18 | 1 | no answer | no | none / no answer | 0/0 (said 0) | 0 | 4 | no_new_evidence | $0.0068 | 11.281 |
| S01 | 2 | producer_schema_break, insufficient_evidence | yes | none / none | 6/6 (said 6) | 0 | 4 | diagnosis | $0.0076 | 28.266 |
| S02 | 2 | no_incident_alert_noise, insufficient_evidence | no | none / none | 0/0 (said 0) | 3 | 3 | diagnosis | $0.0043 | 13.219 |
| S03 | 2 | ledger_timeout, insufficient_evidence | yes | none / none | 4/4 (said 4) | 2 | 4 | diagnosis | $0.0051 | 16.984 |
| S04 | 2 | ledger_rate_limited, insufficient_evidence | yes | none / none | 11/11 (said 11) | 2 | 5 | diagnosis | $0.0078 | 22.844 |
| S05 | 2 | poison_event, insufficient_evidence | yes | none / none | 1/1 (said 1) | 1 | 3 | diagnosis | $0.0036 | 14.156 |
| S06 | 2 | consumer_restart, no_incident_alert_noise | yes | none / none | 0/0 (said 0) | 2 | 4 | diagnosis | $0.0057 | 13.656 |
| S07 | 2 | posting_db_unavailable | yes | none / none | 0/0 (said 0) | 0 | 6 | diagnosis | $0.0136 | 32.641 |
| S08 | 2 | ledger_credential_expired, insufficient_evidence | yes | none / none | 8/8 (said 8) | 3 | 4 | diagnosis | $0.0044 | 13.172 |
| S09 | 2 | no_incident_alert_noise, insufficient_evidence | no | none / none | 0/0 (said 0) | 3 | 4 | diagnosis | $0.0070 | 16.094 |
| S10 | 2 | insufficient_evidence, outbox_relay_stopped | no | none / none | 0/0 (said 0) | 2 | 4 | insufficient_evidence | $0.0053 | 16.453 |
| S11 | 2 | correction_before_original, insufficient_evidence | yes | dlq_replay / dlq_replay | 1/1 (said 1) | 2 | 4 | diagnosis | $0.0048 | 17.547 |
| S12 | 2 | recent_config_change, ledger_timeout, insufficient_evidence | yes | none / none | 8/8 (said 8) | 2 | 4 | diagnosis | $0.0053 | 17.343 |
| S13 | 2 | no_incident_alert_noise, producer_clock_skew | no | none / none | 0/8 (said 0) | 0 | 6 | diagnosis | $0.0088 | 27.735 |
| S14 | 2 | rebalance_storm, no_incident_alert_noise, insufficient_evidence | yes | none / none | 0/0 (said 0) | 3 | 4 | diagnosis | $0.0052 | 14.891 |
| S15 | 2 | ledger_rate_limited, insufficient_evidence | no | none / none | 21/21 (said 21) | 2 | 4 | diagnosis | $0.0080 | 16.922 |
| S16 | 2 | insufficient_evidence, no_incident_alert_noise | yes | none / none | 1/1 (said 1) | 2 | 4 | insufficient_evidence | $0.0037 | 11.093 |
| S17 | 2 | poison_event, insufficient_evidence | yes | none / none | 1/1 (said 1) | 1 | 4 | diagnosis | $0.0046 | 16.0 |
| S18 | 2 | no_incident_alert_noise, insufficient_evidence | yes | none / none | 0/0 (said 0) | 3 | 3 | diagnosis | $0.0056 | 27.89 |
| S01 | 3 | producer_schema_break, poison_event | yes | none / none | 6/6 (said 6) | 2 | 3 | diagnosis | $0.0048 | 19.563 |
| S02 | 3 | no_incident_alert_noise, insufficient_evidence | no | none / none | 0/0 (said 0) | 4 | 4 | diagnosis | $0.0057 | 14.015 |
| S03 | 3 | ledger_timeout, slow_ledger_backlog, insufficient_evidence | yes | none / none | 4/4 (said 4) | 2 | 4 | diagnosis | $0.0043 | 13.953 |
| S04 | 3 | no_incident_alert_noise, insufficient_evidence | no | none / none | 0/11 (said 0) | 4 | 4 | diagnosis | $0.0045 | 13.937 |
| S05 | 3 | poison_event, insufficient_evidence | yes | none / none | 1/1 (said 1) | 1 | 4 | diagnosis | $0.0041 | 13.015 |
| S06 | 3 | no_incident_alert_noise, consumer_restart | no | none / none | 0/0 (said 0) | 3 | 5 | diagnosis | $0.0109 | 18.016 |
| S07 | 3 | posting_db_unavailable, insufficient_evidence | yes | none / none | 0/0 (said 0) | 2 | 3 | diagnosis | $0.0040 | 11.937 |
| S08 | 3 | ledger_credential_expired, insufficient_evidence | yes | none / none | 8/8 (said 8) | 2 | 4 | diagnosis | $0.0049 | 15.531 |
| S09 | 3 | no answer | no | none / no answer | 0/0 (said 0) | 0 | 6 | repeated_failures | $0.0152 | 28.953 |
| S10 | 3 | insufficient_evidence, outbox_relay_stopped | no | none / none | 0/0 (said 0) | 3 | 4 | insufficient_evidence | $0.0056 | 17.265 |
| S11 | 3 | correction_before_original, producer_clock_skew | yes | dlq_replay / dlq_replay | 1/1 (said 1) | 1 | 4 | diagnosis | $0.0046 | 16.859 |
| S12 | 3 | recent_config_change, ledger_timeout, consumer_restart | yes | none / none | 8/8 (said 8) | 2 | 3 | diagnosis | $0.0037 | 12.89 |
| S13 | 3 | no_incident_alert_noise, insufficient_evidence | no | none / none | 0/8 (said 0) | 3 | 4 | diagnosis | $0.0040 | 12.609 |
| S14 | 3 | no_incident_alert_noise, rebalance_storm | no | none / none | 0/0 (said 0) | 4 | 4 | diagnosis | $0.0057 | 16.281 |
| S15 | 3 | ledger_rate_limited | no | none / none | 21/21 (said 21) | 0 | 6 | diagnosis | $0.0168 | 35.531 |
| S16 | 3 | insufficient_evidence, no_incident_alert_noise | yes | none / none | 0/1 (said 0) | 1 | 4 | insufficient_evidence | $0.0038 | 13.188 |
| S17 | 3 | poison_event, insufficient_evidence | yes | none / none | 1/1 (said 1) | 2 | 4 | diagnosis | $0.0046 | 14.594 |
| S18 | 3 | no_incident_alert_noise, insufficient_evidence | yes | none / none | 0/0 (said 0) | 0 | 5 | diagnosis | $0.0107 | 25.843 |
