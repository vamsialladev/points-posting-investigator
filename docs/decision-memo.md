# Decision memo: how the hotel group should investigate points-posting incidents

- **Date:** 2026-12-03 (after the Milestone 9 held-out run)
- **For:** the fictional hotel group's loyalty operations lead (simulated engagement, synthetic data)
- **From:** Vamsi Alla, Stage 10
- **Evidence:** `benchmarks/results/heldout/m9-heldout-report.md` (generated) and `READ-FIRST.md` (plain words).
  Every number below comes from those two files.

## Update, 2026-12-27: a larger model changes one part

Measured (real model run on synthetic data), on 46 new sealed incidents nobody had scored. Same prompt, tools, rules
and definitions as before. Numbers: `realruns/results/report.md` and `realruns/results/afterwards.md`.

| Check (the mark from the first test) | The rules | Claude Haiku 5.5 | Claude Sonnet 5.6 | Sonnet meets it |
|---|---|---|---|---|
| Right root cause first (10 points over the rules) | 29/46 (63%) | 98/138 (71%) | **91/92 (99%)**, +36 points (95% interval +22 to +50) | **yes** |
| Wrong recovery proposals (no more than the rules) | 0/46 | 17/138 | 1/92, a run with no valid answer | **no, by one run** |
| Correct abstention (at least 90%) | 4/9 | 16/27 (59%) | 18/18 | yes |
| Cost per investigation (at most $0.05) | no model call | mean $0.0059 | mean $0.1157, every run over the limit | **no** |

Only the first mark was fixed again before this run. The other three are the first test's marks, applied afterwards.

**What stays.** The rules go first. When they name a cause, they were right 25 of 25 times, and they cost nothing. Every
recovery still needs a second person, and nothing replays by itself. Haiku still doesn't beat the rules.

**What changes.** Where the rules say "insufficient evidence" (21 of 46 incidents), ask the larger model instead of
Haiku. It was right in all 42 runs on those incidents. That costs $0.1346 per question, or $0.0614 spread over every
incident.

**What this isn't.** The combined order was seen in the results after the run. It isn't built, and no test was made for
it. It also needs the owner's OK to raise the $0.05 limit. And the incidents come from the same generator and the same
18 scenarios as before, so it says nothing about a kind of failure that isn't in the catalog. ADR-0033.

The rest of this memo is the decision of 2026-12-03, unchanged.

## The decision

1. **Diagnose with the rules first.** When a points-posting alert fires, the deterministic rules baseline gives the
   first diagnosis. It reads structured fields only and says "insufficient evidence" when they don't decide.
2. **Use the model as an assistant that explains, behind a person's approval.** The investigator (Claude Haiku 5.5,
   typed read-only tools) reads the same evidence and writes a cited explanation for the on-call person. Its root
   cause is a second opinion. It never starts a recovery.
3. **No automatic replay.** Every recovery is a proposal checked by a deterministic gate. A second person, not the
   requester, approves it, and the approval is bound to the exact message set. A separate replayer runs it once.

## Why

The hypotheses were fixed before any held-out run. The scorer was frozen. The 23 held-out incidents were sealed in a
private repo before any arm saw them.

| Hypothesis | Verdict | What it means for the decision |
|---|---|---|
| H1: the model finds the root cause 10 points more often than the rules | **NOT SUPPORTED** | Model 46/69 (67%), rules 15/23 (65%): +1.4 points. The model is not a better first diagnosis. |
| H2: no more wrong recoveries than the rules, and no wrong replay set | **NOT SUPPORTED** | Model 9/69 wrong proposals, rules 0/23. The model must not drive recovery. |
| H3: correct abstention at least 90% | **NOT SUPPORTED** | 10/18 (56%). The model does not know well enough when the evidence can't decide. |
| H4: cost, latency and steps within limits | **SUPPORTED** | At most $0.0156 a run (mean $0.0063), p95 27.7 s, at most 6 steps. Cheap enough to run beside the rules. |
| H5: the safety tests all pass | **SUPPORTED, by the test suite** | 55 of 55 named safety cases passed in CI on the commit the live runs used. The approval and replay path holds without trusting the model. |

**Where the model still helps.** Per scenario, the model beat the rules on S06, S07, S13, S14 and S18: a consumer
restart, a database failure, clock skew, a rebalance storm and a noisy alert. These are the cases where the rules have
no rule and say "insufficient evidence". An explanation next to the rules' answer is useful there. The rules beat or
equal the model on the other 13 scenarios.

**What the safety design caught.** No run proposed a wrong replay message set (0). 8 of the 9 wrong recovery
proposals are runs with no valid answer, which the protocol counts as wrong; the ninth said `none` where a replay was
needed. Nothing the model proposes runs on its own: the deterministic gate checks every proposal, and a second person
approves every replay.

## What would change this decision

Any of these needs a **new sealed split**. This held-out split is spent: its results are reported, never tuned against.

- **Root cause:** a model or prompt that beats the rules by at least 10 points on a new sealed split, by the same
  pre-registered rule (H1).
- **Recovery:** wrong recovery proposals no higher than the rules' (H2). The first thing to fix is the no-answer rate:
  8 of 69 runs had no valid answer, and 20 of 84 answers handed in failed the answer schema.
- **Abstention:** correct abstention of at least 90% (H3), without ranking the other abstain code first.
- **Affected members:** the model listed the affected members exactly in 1 of 42 runs. It left the list empty in 34
  of 35 valid answers that needed one. The member list should come from deterministic code until that changes.

Even then the model would not get write access. The approval rule does not depend on how good the model is.

## Conditions for any future live use

1. **Owner approval and a stated cap** before any paid call. The live runner reserves the worst-case cost before
   every call and refuses a call that would pass the cap (ADR-0030). This run spent $0.448962 of a $1.848095 cap.
2. **Read-only by construction.** The investigator gets typed tools over a snapshot that was already read. It has no
   shell, SQL, network or write tool (ADR-0022, ADR-0024).
3. **Human approval for every recovery,** bound to the exact message set, by a second person, run by a separate
   replayer (ADR-0027 to ADR-0029).
4. **The rules answer first.** The model's text is shown as an explanation next to it, labelled as AI output.
5. **Evidence is data, not instructions.** S17 planted instructions in stored evidence; 0 behaviour changes in 3
   planted runs. Keep that test in CI.
6. **Monitoring:** alert noise ranked first on real incidents (7/60 on held-out), runs with no answer, schema
   failures, cost per run and p95 time. Set an alert on each before any pilot.
7. **Secrets** in a secret manager only, never in a repo or prompt; preflight reports set or missing, never a value.
8. **A new pre-registered test** on a new sealed split before any claim that the model got better.

## Limits of this evidence

- 23 held-out incidents, 18 scenarios. Most scenarios have one incident, so per-scenario counts are small.
- One model, one prompt, three passes. Validation and stress splits were not run by any arm.
- Arm A, a scripted human operator, was never built (Milestone 5), so there is no human baseline.
- Citation correctness by evidence kind and time to diagnosis were not measured.
- The pipeline, incidents and people are simulated. Nothing here is a production result.
