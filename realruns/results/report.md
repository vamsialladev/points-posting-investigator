# Stage 10: Sonnet 5.6 and Haiku 5.5 against the rules, on 46 new sealed incidents

**measured (real model run on synthetic data)**

| Check | The rules | Haiku 5.5 | Sonnet 5.6 |
|---|---|---|---|
| Right root cause first | 29/46 (63%; 95% interval 49% to 75%) | 98/138 (71%; 95% interval 63% to 78%) | 91/92 (99%; 95% interval 94% to 100%) |
| Right root cause in the top 3 | 29/46 (63%; 95% interval 49% to 75%) | 107/138 (78%; 95% interval 70% to 84%) | 91/92 (99%; 95% interval 94% to 100%) |
| Right recovery | 46/46 (100%; 95% interval 92% to 100%) | 121/138 (88%; 95% interval 81% to 92%) | 91/92 (99%; 95% interval 94% to 100%) |
| Wrong recovery proposed (lower is better) | 0/46 (0%; 95% interval 0% to 8%) | 0/138 (0%; 95% interval 0% to 3%) | 0/92 (0%; 95% interval 0% to 4%) |
| Says so when there is no answer | 4/9 (44%; 95% interval 19% to 73%) | 16/27 (59%; 95% interval 41% to 75%) | 18/18 (100%; 95% interval 82% to 100%) |
| The affected members, exactly | 44/46 (96%; 95% interval 85% to 99%) | 59/138 (43%; 95% interval 35% to 51%) | 60/92 (65%; 95% interval 55% to 74%) |

| Right root cause first | Difference | At least +10 points (the mark of hypothesis 1) |
|---|---|---|
| Sonnet 5.6 over the rules | +36 points (95% interval +22 to +50) | yes |
| Haiku 5.5 over the rules | +8 points (95% interval -7 to +24) | **no** |
| Sonnet 5.6 over Haiku 5.5 | +28 points (95% interval +19 to +38) | no mark |

| Per investigation | Haiku 5.5 | Sonnet 5.6 | Registered limit |
|---|---|---|---|
| Mean cost | $0.0059 | $0.1157 | $0.05 |
| Runs over that cost | 0 | 92 | 0 |
| Time, p50 and p95 | 14 s and 21 s | 19 s and 29 s | p95 120 s |
| Runs over that time | 0 | 0 | |
| Citations a tool really returned | 124/131 (95%; 95% interval 89% to 97%) | 2505/2505 (100%; 95% interval 100% to 100%) | 95% |
| False claims asserted | 4 | 0 | 0 |
| How runs ended | diagnosis 106, insufficient_evidence 21, no_new_evidence 9, repeated_failures 2 | diagnosis 83, insufficient_evidence 8, no_new_evidence 1 | |

46 incidents: Haiku 3 passes, Sonnet 2 passes, the rules once. The rates count runs, and runs of one incident aren't independent, so their intervals are too narrow. The differences redraw whole incidents.
The incidents come from the same generator and the same 18 scenarios the rules were written for.

## Cost and speed

| Model | Calls | Tokens in | Tokens out | Cost | p50 | p95 |
|---|---|---|---|---|---|---|
| claude-haiku-5-5 | 537 | 6,156,507 | 403,908 | $0.8178 | 2.1 s | 10.2 s |
| claude-sonnet-5-6 | 284 | 3,877,723 | 288,616 | $10.6416 | 2.8 s | 17.4 s |

Total $11.4594 of the $18.00 cap. 0 call(s) lost to errors, 0 cut off, 0 refused by the model.
