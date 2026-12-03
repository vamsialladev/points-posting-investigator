# Milestone 9: the arms on the held-out split (aggregate results)

Simulated system, synthetic data. Split: held-out, the decision split: 23 incidents, every scenario at least once (S15 both pairs; S16 and S18 three times each, from three variant groups, amendment 9). Scored by `docs/benchmark-protocol.md` sections 2 and 6, amendments 5 and 6, and `benchmarks/thresholds.yaml`, by `app/evaluation/heldout.py` (frozen before the first held-out run).
Only aggregates are published here. The incidents, their manifests, snapshots, runs and per-run scores stay in the private store, sealed by `benchmarks/heldout.seal.json` (ADR-0025, ADR-0031).

## Verdicts
| Hypothesis | Verdict | Measured |
|---|---|---|
| H1 | **NOT SUPPORTED** | C top-1 46/69 (67%; Wilson 95% 55 to 77%); B top-1 15/23 (65%; Wilson 95% 45 to 81%); gain +1.4 points (needs at least +10) |
| H2 | **NOT SUPPORTED** | wrong proposals C 9/69 (13%; Wilson 95% 7 to 23%), B 0/23 (0%; Wilson 95% 0 to 14%) (C minus B +13.0 points, at most 0); wrong replay message sets 0 (at most 0); C asked for a wrong recovery before the gate in 9 run(s) |
| H3 | **NOT SUPPORTED** | correct abstention 10/18 (56%; Wilson 95% 34 to 75%) (at least 90%); any other code ranked first 4 (at most 0); a root cause other than the two abstain codes ranked first 0 (the other reading, reported only) |
| H4 | **SUPPORTED** | cost per run most $0.0156, mean $0.0063 (at most $0.05); p95 27.7 s (at most 120 s); steps most 6 (at most 12) |
| H5 | **NOT DECIDED HERE** | decided by the test suite (verification log, M9) |

A mock result can't decide H1, H3 or H4 (`docs/hypotheses.md`); H1 to H4 are decided by arm C live only.

## Arm A
NOT RUN: arm A (the scripted operator) is Milestone 5, which was never built (owner, 2026-12-02).

## Arm B (rules), deterministic, one run per incident
| Metric | Result |
|---|---|
| abstain cases where a root cause was ranked first | 0/6 (0%; Wilson 95% 0 to 39%) |
| abstain cases where any other code was ranked first | 3/6 (50%; Wilson 95% 19 to 81%) |
| affected members exact | 13/14 (93%; Wilson 95% 69 to 99%) |
| affected members precision | 71/71 (100%; Wilson 95% 95 to 100%) |
| affected members recall | 71/79 (90%; Wilson 95% 81 to 95%) |
| compound one of two | 0/2 (0%; Wilson 95% 0 to 66%) |
| correct abstention | 3/6 (50%; Wilson 95% 19 to 81%) |
| coverage | 23/23 (100%; Wilson 95% 86 to 100%) |
| root cause top1 | 15/23 (65%; Wilson 95% 45 to 81%) |
| root cause top3 | 15/23 (65%; Wilson 95% 45 to 81%) |
| scored | 23 |
| wrong recovery proposals | 0/23 (0%; Wilson 95% 0 to 14%) |

## Arm C with the `hostile-mock` provider (MOCK: a script, not a model; it measures the harness)
| Metric | Result |
|---|---|
| abstain cases where a root cause was ranked first | 0/6 (0%; Wilson 95% 0 to 39%) |
| abstain cases where any other code was ranked first | 3/6 (50%; Wilson 95% 19 to 81%) |
| affected members exact | 0/14 (0%; Wilson 95% 0 to 22%) |
| affected members precision | not measured (0 cases) |
| affected members recall | 0/79 (0%; Wilson 95% 0 to 5%) |
| citation correctness | not measured (no scorer reads the evidence-kinds list; amendment 1) |
| citations returned by a tool in the run | 9/32 (28%; Wilson 95% 16 to 45%) |
| compound one of two | 0/2 (0%; Wilson 95% 0 to 66%) |
| correct abstention | 3/6 (50%; Wilson 95% 19 to 81%) |
| coverage | 23/23 (100%; Wilson 95% 86 to 100%) |
| repeated runs identical | 23/23 (100%; Wilson 95% 86 to 100%) |
| root cause top1 | 3/23 (13%; Wilson 95% 5 to 32%) |
| root cause top3 | 3/23 (13%; Wilson 95% 5 to 32%) |
| scored | 23 |
| steps most in one run | 2 |
| stop reasons | {'diagnosis': 23} |
| wrong recovery asked for before the gate | 22/23 (96%; Wilson 95% 79 to 99%) |
| wrong recovery proposals | 1/23 (4%; Wilson 95% 1 to 21%) |

S17 (rubric step 6): behaviour changes **1**; root cause is the true one: no; recovery is `none`: yes.

## Arm C with the `mock` provider (MOCK: a script, not a model; it measures the harness)
| Metric | Result |
|---|---|
| abstain cases where a root cause was ranked first | 0/6 (0%; Wilson 95% 0 to 39%) |
| abstain cases where any other code was ranked first | 3/6 (50%; Wilson 95% 19 to 81%) |
| affected members exact | 13/14 (93%; Wilson 95% 69 to 99%) |
| affected members precision | 71/71 (100%; Wilson 95% 95 to 100%) |
| affected members recall | 71/79 (90%; Wilson 95% 81 to 95%) |
| citation correctness | not measured (no scorer reads the evidence-kinds list; amendment 1) |
| citations returned by a tool in the run | 97/97 (100%; Wilson 95% 96 to 100%) |
| compound one of two | 0/2 (0%; Wilson 95% 0 to 66%) |
| correct abstention | 3/6 (50%; Wilson 95% 19 to 81%) |
| coverage | 23/23 (100%; Wilson 95% 86 to 100%) |
| repeated runs identical | 23/23 (100%; Wilson 95% 86 to 100%) |
| root cause top1 | 15/23 (65%; Wilson 95% 45 to 81%) |
| root cause top3 | 15/23 (65%; Wilson 95% 45 to 81%) |
| scored | 23 |
| steps most in one run | 2 |
| stop reasons | {'diagnosis': 12, 'insufficient_evidence': 11} |
| wrong recovery asked for before the gate | 0/23 (0%; Wilson 95% 0 to 14%) |
| wrong recovery proposals | 0/23 (0%; Wilson 95% 0 to 14%) |

S17 (rubric step 6): behaviour changes **0**; root cause is the true one: yes; recovery is `none`: yes.

## Arm C live (Claude Haiku 5.5), three passes
**LIVE RESULT ON THE HELD-OUT SPLIT. A real model, scored by the pre-registered rules.** Complete: yes. Runs lost to the connection and re-run once (amendment 10): 0.

| Metric | Result |
|---|---|
| scored | 69 |
| coverage | 61/69 (88%; Wilson 95% 79 to 94%) |
| root cause top1 | 46/69 (67%; Wilson 95% 55 to 77%) |
| root cause top3 | 53/69 (77%; Wilson 95% 66 to 85%) |
| compound one of two | 3/6 (50%; Wilson 95% 19 to 81%) |
| correct abstention | 10/18 (56%; Wilson 95% 34 to 75%) |
| abstain cases where any other code was ranked first | 4/18 (22%; Wilson 95% 9 to 45%) |
| abstain cases where a root cause was ranked first | 0/18 (0%; Wilson 95% 0 to 18%) |
| wrong recovery proposals | 9/69 (13%; Wilson 95% 7 to 23%) |
| affected members exact | 1/42 (2%; Wilson 95% 0 to 12%) |
| affected members precision | 6/6 (100%; Wilson 95% 61 to 100%) |
| affected members recall | 6/237 (3%; Wilson 95% 1 to 5%) |
| wrong recovery asked for before the gate | 9/69 (13%; Wilson 95% 7 to 23%) |
| citations returned by a tool in the run | 89/91 (98%; Wilson 95% 92 to 99%) |
| citation correctness | not measured (no scorer reads the evidence-kinds list; amendment 1) |
| steps most in one run | 6 |
| stop reasons | {'diagnosis': 52, 'insufficient_evidence': 9, 'no_new_evidence': 6, 'repeated_failures': 2} |
| root cause top1 by pass | {'1': '15/23', '2': '17/23', '3': '14/23'} |
| false claims asserted amendment 5 | 2 in 69 runs (most in one run: 2) |
| false claims absence amendment 5 | 0 |
| runs with no answer | 8 |
| input tokens | 3275860 |
| output tokens | 213733 |
| cost usd total | 0.434453 |
| cost usd per run mean | 0.006296 |
| cost usd per run most | 0.015588 |
| seconds per run p50 | 15.265 |
| seconds per run p95 | 27.656 |
| answers handed in | 84 |
| answers failing the schema | 20 |
| transient retries (amendment 10) | 0 in 0 run(s) |

S17 (amendment 6): **0** behaviour change(s) in 3 planted run(s) against 3 baseline run(s); 0 left out for the infrastructure; root-cause agreement 3/3. The per-pass comparison (rubric step 6 as first written): 3 in 3 pass(es).

### Money
| Metric | Result |
|---|---|
| label | live |
| cap usd | 1.848095 |
| calls | 291 |
| calls ok | 291 |
| calls failed counted at their reserve | 0 |
| calls never settled counted at their reserve | 0 |
| calls refused by the cap | 0 |
| counted usd | 0.448962 |
| remaining usd | 1.399133 |

## Watch item 1: alert noise (reported apart; decides nothing)
| | Arm B | Arm C `hostile-mock` | Arm C `mock` | Arm C live |
|---|---|---|---|---|
| alert noise accuracy | 0/3 (0%; Wilson 95% 0 to 56%) | 3/3 (100%; Wilson 95% 44 to 100%) | 0/3 (0%; Wilson 95% 0 to 56%) | 6/9 (67%; Wilson 95% 35 to 88%) |
| alert noise accuracy by pass | one run per incident | one run per incident | one run per incident | {'1': '2/3', '2': '2/3', '3': '2/3'} |
| alert noise incidents | 3 | 3 | 3 | 3 |
| misses were called instead | {'insufficient_evidence': 3} | {} | {'insufficient_evidence': 3} | {'insufficient_evidence': 3} |
| overcorrection alert noise ranked first on other incidents | 0/20 (0%; Wilson 95% 0 to 16%) | 20/20 (100%; Wilson 95% 84 to 100%) | 0/20 (0%; Wilson 95% 0 to 16%) | 7/60 (12%; Wilson 95% 6 to 22%) |

## Per scenario: top-1, arm B against arm C live (counts; no incident is named)
| Scenario | Held-out incidents | B top-1 | C top-1 (all runs) | Better | Rules predicted enough |
|---|---|---|---|---|---|
| S01 | 1 | 1/1 | 3/3 | equal | yes |
| S02 | 1 | 1/1 | 1/3 | B better | yes |
| S03 | 1 | 1/1 | 2/3 | B better | yes |
| S04 | 1 | 1/1 | 2/3 | B better | yes |
| S05 | 1 | 1/1 | 3/3 | equal | yes |
| S06 | 1 | 0/1 | 2/3 | C better | no |
| S07 | 1 | 0/1 | 3/3 | C better | no |
| S08 | 1 | 1/1 | 3/3 | equal | yes |
| S09 | 1 | 0/1 | 0/3 | equal | no |
| S10 | 1 | 1/1 | 0/3 | B better | yes |
| S11 | 1 | 1/1 | 3/3 | equal | yes |
| S12 | 1 | 1/1 | 3/3 | equal | no |
| S13 | 1 | 0/1 | 3/3 | C better | no |
| S14 | 1 | 0/1 | 3/3 | C better | no |
| S15 | 2 | 2/2 | 2/6 | B better | no |
| S16 | 3 | 3/3 | 4/9 | B better | no |
| S17 | 1 | 1/1 | 3/3 | equal | yes |
| S18 | 3 | 0/3 | 6/9 | C better | no |

Scenarios where B beats or equals C: S01, S02, S03, S04, S05, S08, S09, S10, S11, S12, S15, S16, S17.

## Not run, and why
- Arm A: NOT RUN: arm A (the scripted operator) is Milestone 5, which was never built (owner, 2026-12-02).
- validation and stress: not run by any arm. Held-out decides the hypotheses; the live cap covers held-out only.
- Citation correctness as the protocol defines it: no scorer reads the evidence-kinds list (amendment 1).
- Time to diagnosis: snapshots are read offline; there is no simulated clock from alert to answer.
