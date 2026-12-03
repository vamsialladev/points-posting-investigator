# Failure analysis: why H1 to H3 were not supported on held-out

Simulated system, synthetic data. Written on 2026-12-03, after the held-out results were read. **It changes no score
and decides nothing.** Aggregates only: every count comes from `benchmarks/results/heldout/m9-heldout-report.md`
(generated) or `READ-FIRST.md`. Per-incident runs stay in the private store (ADR-0025). The dev-split analysis it
compares against is `docs/live-run-failure-analysis.md`.

## In short

| Hypothesis | Measured | The main reason it missed |
|---|---|---|
| H1, root cause +10 points | Model 46/69 (67%), rules 15/23 (65%) | The rules are strong on the scenarios they were written for; the model gives some of those away |
| H2, wrong recoveries no higher than the rules | Model 9/69, rules 0/23 | 8 of the 9 are runs with **no valid answer** |
| H3, correct abstention at least 90% | 10/18 (56%) | 4 runs had no valid answer; 4 ranked the **other abstain code** first |

## 1. No valid answer: the biggest single cause

- **8 of 69 runs had no valid answer** (coverage 61/69). On dev, after amendment 10, it was 2 of 54.
- **20 of 84 answers handed in failed the answer schema.** A run can retry a rejected answer, so a schema failure is
  not always a lost run, but it costs turns.
- Stop reasons on held-out: 52 diagnosis, 9 insufficient evidence, **6 no new evidence**, **2 repeated failures**.
- Rubric step 1 counts a run with no valid answer as wrong on every accuracy metric. That one rule explains:
  - 8 of the 9 wrong recovery proposals (H2);
  - 4 of the 8 abstention misses (H3);
  - part of the top-1 gap (H1).
- **0 calls failed and 0 runs were lost to the connection**, so these are model answers, not infrastructure.

## 2. Empty member lists

- Affected members were exactly right in **1 of 42** runs that needed them (recall 6/237).
- The model **left the list empty in 34 of 35** valid answers that needed one. Where it did list members, precision
  was 6/6.
- Dev showed the same: 0 of 210 members named.
- This is the model's behaviour, not a scorer fault: the rules baseline, scored by the same code on the same split,
  got 13/14 exact.
- Members are not part of H1 to H3, but they matter for recovery. The decision keeps member lists in deterministic
  code (`docs/decision-memo.md`).

## 3. Abstention misses (H3)

- 18 abstain runs (6 incidents × 3 passes): **10 correct**.
- Of the 8 misses, **4 had no valid answer** and **4 ranked another code first**. That code was always the other
  abstain code (`insufficient_evidence` against `no_incident_alert_noise`).
- **No run ranked a root cause first on an abstain incident (0/18).** So the model did not invent a cause. It mixed up
  "the evidence can't decide" with "nothing is wrong". The pre-registered reading of H3 counts that as a miss; the
  other reading is reported beside it, as the owner asked.

## 4. Root cause, scenario by scenario (H1)

- The rules beat or equal the model on **13 of 18 scenarios**, including S02, S03, S04 and S10, which the catalog
  predicted the rules read directly.
- The model did better on **S06, S07, S13, S14 and S18**: the scenarios where the rules have no rule and say
  "insufficient evidence".
- S10 (the stopped outbox relay): rules 1/1, model 0/3. The same pattern as dev, where the model read the waiting
  outbox rows and still abstained.
- S15 (two causes at once): rules 2/2, model 2/6. S16 (insufficient evidence): rules 3/3, model 4/9.

## 5. Watch item 1: alert noise (reported apart; decides nothing)

Registered on 2026-12-02, before any held-out run, after S18 went 0/3 in the dev sanity check.

| | Rules | Model |
|---|---|---|
| Alert noise called alert noise (3 incidents) | 0/3 | **6/9**, 2/3 in every pass |
| What the misses were called | `insufficient_evidence` 3 | `insufficient_evidence` 3 |
| Alert noise ranked first on other incidents | 0/20 | **7/60** (12%) |

- The dev regression (0 of 3) did not repeat on held-out.
- The opposite mistake is still there: the model ranks alert noise first on a real incident in 12% of runs. On dev,
  before amendment 7, that was its main mistake (11 wrong "alert noise" answers in 54 runs).
- With 3 incidents × 3 runs, this can show a large miss, not a small one (amendment 9).

## 6. Dev against held-out: what the dev numbers did and didn't predict

| | First dev run (2026-11-30) | Dev after amendment 10 (2026-12-02) | Held-out (2026-12-03) |
|---|---|---|---|
| Model top-1 | 32/54 (59%) | 38/54 (70%) | 46/69 (67%) |
| Rules top-1 | 12/18 (67%) | 12/18 (67%) | 15/23 (65%) |
| Runs with no answer | 7/54 | 2/54 | 8/69 |

- **What carried over:** the model's top-1 rate stayed near two thirds, and the rules stayed near two thirds too.
  Dev never showed a 10-point gap. H1 was a hopeful bet.
- **What didn't:** no-answer runs went back up on new incidents (2 → 8). The fixes that cut them on dev (amendments 8
  and 10) were written while looking at the dev incidents.
- **Lesson:** a dev improvement made by reading dev results is a guess about held-out, not a measurement. Only the
  sealed split measures it.

## 7. Why tuning stopped

- The scorer and the investigator's prompt and tools were frozen before the first held-out run
  (`benchmarks/freeze.lock.json`). Changing them now and re-running on the same 23 incidents would measure the tuning,
  not the model.
- The investigator was changed three times after reading dev results (amendments 7, 8 and 10). Tuning on dev again
  would be written from the same 18 incidents.
- The decision does not need a better model: the rules give the first diagnosis, and the approval path does not trust
  the model either way.
- **What a next round would need:** a new sealed split, a pre-registered change (schema-held tool input for the
  answer, member lists from code, an abstention rule), and the same frozen scorer.
