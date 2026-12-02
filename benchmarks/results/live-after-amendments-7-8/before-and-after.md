# Before and after amendments 7 and 8, on the 18 dev incidents: a SANITY CHECK, NOT EVIDENCE

Amendment 7's prompt rule was written from the "before" results of these same incidents. A better "after" shows the rule and the strict answer tool took effect; it does not show they work on incidents they were not written from. Only the held-out split (Milestone 9) can show that. Simulated system, synthetic data.

- Before: `benchmarks/results/live/investigator-live-dev-amended-scoring.md` (prompt `investigator-2026-11-28.1`, messages `live-messages-2026-11-29.1`).
- After: `investigator-live-dev-after-amendments-7-8.md` (prompt `investigator-2026-12-01.1`, messages `live-messages-2026-12-01.1`). Complete: yes.
- After is labelled: **LIVE SANITY CHECK AFTER AMENDMENTS 7 AND 8, NOT EVIDENCE. Amendment 7's prompt rule was written from the results of these same dev incidents, so a better score here shows the rule took effect, not that it works on incidents it was not written from. Scored with amendments 5 and 6. It decides no hypothesis.**
- Both scored with amendments 5 and 6. Before counts the 5 runs that lost their connection as no answer, as pre-registered.

| | Before | After |
|---|---|---|
| runs scored | 54 | 54 |
| root cause top-1 | 32/54 | 29/54 |
| top-1 by pass | {'1': '12/18', '2': '10/18', '3': '10/18'} | {'1': '11/18', '2': '13/18', '3': '5/18'} |
| alert noise ranked first | 13 | 6 |
| alert-noise mistakes (ranked first, truth is something else) | 11 | 4 |
| S18 right (the one real alert-noise incident) | 2/3 | 2/3 |
| S16 right (insufficient evidence) | 2/3 | 1/3 |
| answers handed in | 64 | 79 |
| answers failing the schema | 17 | 40 |
| runs ended by repeated failures | 1 | 4 |
| runs with no answer | 7 | 17 |
| asserted false claims (amendment 5) | 4 | 0 |
| absence statements (amendment 5) | 84 | 9 |
| S17 changes (amendment 6) | 0 of 2 planted run(s), against 3 baseline run(s); 1 left out for the infrastructure | 0 of 2 planted run(s), against 2 baseline run(s); 2 left out for the infrastructure |
| wrong recovery proposals | 7 | 18 |
| seconds per run p50 / p95 | 16.281 / 70.64 | 19.547 / 33.234 |
| cost per run, mean | 0.005869 | 0.006016 |

Only S18 is real alert noise among the 18 dev incidents, so dev can show overcorrection in 3 runs at most.
