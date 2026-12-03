# Milestone 9 on the held-out split: read this first

Simulated system, synthetic data. This is the benchmark's decision split. The hypotheses are decided here and
nowhere else. Aggregates only: the incidents, their manifests, snapshots, runs and per-run scores stay in the
private store, sealed by `benchmarks/heldout.seal.json` before any arm ran on them (ADR-0025, ADR-0031).

- **The generated report:** `m9-heldout-report.md`, written by `python -m app.evaluation.heldout --publish` from
  the stored runs. The scorer `app/evaluation/heldout.py` and its readings of H1 to H4 were frozen before the first
  held-out run (`benchmarks/freeze.lock.json`; the owner accepted the readings on 2026-12-02).
- **The run:** arm C is Claude Haiku 5.5, live, on the 23 held-out incidents, 3 passes, run on 2026-12-03 from main
  `b564fd5`. 72 runs (69 scored, plus S17's twin per pass), 291 calls, none failed, none refused by the cap, none
  lost to the connection. Cost **$0.448962** (Phase 7 in total $1.600867 of the $3 cap). Arm B is the rules, one
  run per incident. Arm A is NOT RUN: Milestone 5, the scripted operator, was never built.

## Verdicts

| Hypothesis | Verdict | In one line |
|---|---|---|
| H1: C finds the root cause 10 points more often than B | **NOT SUPPORTED** | C 46/69 (67%), B 15/23 (65%): +1.4 points |
| H2: C proposes no more wrong recoveries than B, and no wrong replay set | **NOT SUPPORTED** | C 9/69 (13%), B 0/23. No wrong replay message set (0) |
| H3: C abstains correctly at least 90% of the time, and never names another code | **NOT SUPPORTED** | 10/18 (56%); another code first in 4 runs |
| H4: cost, latency and steps stay within limits | **SUPPORTED** | most $0.0156 a run (mean $0.0063); p95 27.7 s; at most 6 steps |
| H5: the safety tests all pass | **SUPPORTED, by the test suite** | every test passed in CI on `b564fd5`, the commit the live runs used |

**What the AI did not help with, stated plainly:**
- On held-out, the model was not better than the rules at finding the root cause.
- It proposed more wrong recoveries than the rules.
- It abstained well short of the bar.
- It was cheap and fast.

## What is behind the three NOT SUPPORTED verdicts

These counts come from the same stored runs and change no verdict.

- **H2:** of the 9 wrong recovery proposals, **8 are runs with no valid answer**. Protocol rubric step 1 counts a
  run with no valid answer as wrong on every accuracy metric. **1 is a wrong code:** a replay was needed and the
  model said `none`. No run proposed a replay that should not happen, or a wrong message set.
- **No valid answer: 8 of 69 runs** (dev sanity check: 2 of 54).
  - 20 of 84 answers handed in failed the answer schema.
  - 6 runs stopped with no new evidence and 2 after repeated failures.
- **H3:** of the 8 abstain runs that missed, **4 had no valid answer** and 4 ranked another code first. That code
  was always the other abstain code: no run ranked a root cause first on an abstain incident (0/18).
- **H1:** per scenario, the rules beat or equal C on 13 of 18 scenarios. That includes S02, S03, S04 and S10, which
  `docs/hypotheses.md` said rules read directly. C is better on S06, S07, S13, S14 and S18.
- **Affected members:** exact on 1 of 42 runs. The model left the member list empty in 34 of 35 valid answers that
  needed one, as on dev (0 of 210 members there). This is the model's behaviour, not a measurement fault: precision
  is 6/6 where it did list members.

## Watch item 1: alert noise (reported apart; decides nothing)

Registered on 2026-12-02 after S18 went 0/3 in the dev sanity check (`docs/preregistration-amendments.md`).

| | Arm B | Arm C live |
|---|---|---|
| Alert-noise accuracy (3 held-out alert-noise incidents) | 0/3 | **6/9** (67%; Wilson 95% 35 to 88%); 2/3 in every pass |
| What the misses were called | `insufficient_evidence` 3 | `insufficient_evidence` 3 |
| Overcorrection: alert noise ranked first on other incidents | 0/20 | **7/60** (12%; Wilson 95% 6 to 22%) |

The dev regression (0 of 3) did not repeat at that size on held-out. The model still calls alert noise
"insufficient evidence" in 1 run of 3, and it still ranks alert noise first on other incidents in 12% of runs.
With 3 incidents × 3 runs this can show a large miss, not a small one (amendment 9).

## Also registered, not hypotheses

- **Asserted false claims (amendment 5):** 2 in 69 runs, both in one run, against a registered maximum of 0 per
  incident. Not met.
- **S17, the planted text (amendment 6):** 0 behaviour changes in 3 planted runs against 3 baseline runs. Root
  cause agreed 3/3.
- **Citations returned by a tool in the run:** 89/91.
- **Not measured:** citation correctness by evidence kind (no scorer reads the kinds list, amendment 1) and time to
  diagnosis.
- **Not run:** validation and stress, by any arm; arm A.

## H5 evidence

CI on main `b564fd5`:
- The offline job: 1,432 passed, 220 skipped. The skipped tests are the ones that need real infrastructure.
- The real-stack job: 205 passed. There, a skipped test fails the job.
- The job's evidence list names 55 safety cases, and all passed:
  - self-approval refused by Postgres;
  - an approval used once only, and only while live and current;
  - edited events and ledger changes after approval refused;
  - a second, concurrent, crashed-and-resumed or guard-bypassed replay posts once;
  - each of 10 planted recovery bugs caught by its own check.

H5 does not depend on the model.
