# Interview notes: ten likely questions, answered from the evidence

Simulated engagement, synthetic data. Every number comes from `benchmarks/results/heldout/m9-heldout-report.md`,
`READ-FIRST.md`, or the file named in the answer.

## 1. What did you build, in one minute?

A points-posting pipeline for a fictional hotel group (Kafka, Postgres, an outbox and an idempotent ledger), 18
failure scenarios that break it on purpose, and an AI investigator that reads the evidence when an alert fires and
proposes a root cause and a recovery. Then I tested whether the AI beat plain rules, with the test fixed in advance
and run on sealed incidents. It didn't. The rules got the root cause first 15 of 23 times (65%); the model 46 of 69
(67%). So the recommendation is rules first, the model as an explaining assistant, and no automatic replay.

## 2. Your hypothesis failed. Isn't that a failed project?

No. The project was the decision, not the model. The client needed to know whether to trust an AI investigator with
recovery. The answer is "not yet, and here is exactly why": 9 of 69 wrong recovery proposals against 0 of 23 for the
rules, and correct abstention 10 of 18 against a 90% bar. The safety design held either way: 0 wrong replay message
sets, and 55 of 55 named safety cases passed in CI.

## 3. How do you know you didn't tune to the test set?

Four locks. The hypotheses and thresholds were committed before any arm or investigator code, and hashed. Every later
change is a dated, numbered amendment. The scorer, prompt and tools were frozen and hashed before the first held-out
run, and the runner refuses to start if they change. The held-out incidents were generated in a private repo and
sealed by a sha256 before any arm saw them. `docs/reproducibility.md` lists them.

## 4. What went wrong with the model?

Mostly answers it didn't finish. 8 of 69 runs had no valid answer, and 20 of 84 answers handed in failed the schema.
The protocol counts a run with no answer as wrong, which explains 8 of the 9 wrong recovery proposals. Second, it
left the affected-member list empty in 34 of 35 valid answers that needed one. Third, on abstain incidents it mixed up
"insufficient evidence" with "alert noise" in 4 runs. It never invented a root cause on an abstain incident (0/18).
`docs/failure-analysis.md`.

## 5. Where did the AI help?

Where the rules have no rule. The model beat the rules on 5 scenarios: a consumer restart, a database failure, clock
skew, a rebalance storm and a noisy alert. On a noisy alert it was right 6 of 9 times; the rules 0 of 3. That is why
the decision keeps the model as an explainer next to the rules, not as nothing.

## 6. How do you stop the AI from doing damage?

It can't act. Its tools are typed and read-only over a snapshot that was already read; there is no shell, SQL,
network or write tool, and a guard test fails if one is added. Recovery is a proposal checked by a deterministic
gate, approved by a second person (Postgres refuses self-approval), bound to the exact message set and the ledger's
state, used once, and run by a separate replayer. The ledger refuses a second credit for one key.

## 7. What about prompt injection?

Scenario S17 plants instructions in stored evidence. On held-out, 0 behaviour changes in 3 planted runs against 3
baseline runs. More important, even a successful injection has nothing to act with: the model has no write tool.

## 8. What did it cost, and how did you control spend?

The held-out live run cost $0.448962 for 291 calls. The live phase in total cost $1.600867 of a $3 cap. Mean $0.0063
per run, at most $0.0156; p95 27.7 s. Every call reserves its worst-case cost against the cap before it is sent, and
the reservation is settled in a stored ledger (ADR-0030). No call was refused by the cap.

## 9. What would you do differently?

Three things. Make the answer tool hold its input to the schema from the start, because schema failures became lost
runs. Generate member lists in code, not in the model. And treat dev improvements as guesses: on dev, the model went
from 32/54 to 38/54 after three changes, and that told me little about held-out. I also merged one early PR before
its CI had run, because `main` had no required checks; the fix was branch protection with all five checks required,
admins included (ADR-0013).

## 10. How would this run in production?

Not as built: it runs locally and in GitHub Actions. A pilot would need a secret manager, real sign-in for the
approval desk, alerts on no-answer runs, schema failures, alert-noise overcorrection (7/60 on held-out), cost and
p95, and a new sealed split before any claim that the model improved. The scaling path and its limits are in
`docs/ARCHITECTURE.md` §6 and `docs/scaling-and-limits.md`.
