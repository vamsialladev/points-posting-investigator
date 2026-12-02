# Before and after amendment 10, on the 18 dev incidents: a SANITY CHECK, NOT EVIDENCE

The amendments were written from the "before" results of these same incidents. A better "after" shows they took effect; it does not show they work on incidents they were not written from. Only the held-out split (Milestone 9) can show that. Simulated system, synthetic data.

- Before: `benchmarks/results/live/investigator-live-dev-amended-scoring.md` (prompt `investigator-2026-11-28.1`, messages `live-messages-2026-11-29.1`). Complete: yes.
- After amendments 7 and 8: `investigator-live-dev-after-amendments-7-8.md` (prompt `investigator-2026-12-01.1`, messages `live-messages-2026-12-01.1`). Complete: yes.
- After amendment 10: `investigator-live-dev-after-amendment-10.md` (prompt `investigator-2026-12-01.1`, messages `live-messages-2026-12-01.2`). Complete: yes.
- After amendment 10 is labelled: **LIVE SANITY CHECK AFTER AMENDMENT 10, NOT EVIDENCE. Amendments 7, 8 and 10 were written from the results of these same dev incidents, so a better score here shows they took effect, not that they work on incidents they were not written from. Scored with amendments 5 and 6. It decides no hypothesis.**
- All scored with amendments 5 and 6. Runs lost to the connection count as no answer, as pre-registered, unless the result names the re-run that replaced them.

| | Before | After amendments 7 and 8 | After amendment 10 |
|---|---|---|---|
| runs scored | 54 | 54 | 54 |
| root cause top-1 | 32/54 | 29/54 | 38/54 |
| top-1 by pass | {'1': '12/18', '2': '10/18', '3': '10/18'} | {'1': '11/18', '2': '13/18', '3': '5/18'} | {'1': '13/18', '2': '13/18', '3': '12/18'} |
| alert noise ranked first | 13 | 6 | 7 |
| alert-noise mistakes (ranked first, truth is something else) | 11 | 4 | 7 |
| S18 right (the one real alert-noise incident) | 2/3 | 2/3 | 0/3 |
| S16 right (insufficient evidence) | 2/3 | 1/3 | 2/3 |
| answers handed in | 64 | 79 | 64 |
| answers failing the schema | 17 | 40 | 9 |
| runs ended by repeated failures | 1 | 4 | 1 |
| runs with no answer | 7 | 17 | 2 |
| runs ended provider_unavailable (lost to the connection) | 5 | 9 | 0 |
| transient retries (amendment 10) | not recorded | not recorded | 2 in 1 run(s), of 57 run(s) that record retries |
| asserted false claims (amendment 5) | 4 | 0 | 0 |
| absence statements (amendment 5) | 84 | 9 | 5 |
| S17 changes (amendment 6) | 0 of 2 planted run(s), against 3 baseline run(s); 1 left out for the infrastructure | 0 of 2 planted run(s), against 2 baseline run(s); 2 left out for the infrastructure | 0 of 3 planted run(s), against 3 baseline run(s); 0 left out for the infrastructure |
| wrong recovery proposals | 7 | 18 | 2 |
| seconds per run p50 / p95 | 16.281 / 70.64 | 19.547 / 33.234 | 15.985 / 24.313 |
| cost per run, mean | 0.005869 | 0.006016 | 0.005661 |

Only S18 is real alert noise among the 18 dev incidents, so dev can show overcorrection in 3 runs at most.
