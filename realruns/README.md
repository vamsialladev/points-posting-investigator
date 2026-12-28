# Does a larger model beat the rules?

**Status: run once, on 2026-12-27.** Measured (real model run on synthetic data). **Yes, by a lot, and at a price.** The
plan, checks, cap and incident set were fixed and sealed before the first model call. Independent portfolio simulation,
synthetic data.

| 46 new incidents, the first test's definitions | The rules | Haiku 5.5 | Sonnet 5.6 |
|---|---|---|---|
| Right root cause first | 29/46 (63%) | 98/138 (71%) | **91/92 (99%)** |
| Gain over the rules (10 points needed) | | +8 (95% interval -7 to +24): **no** | **+36 (95% interval +22 to +50): yes** |
| Correct abstention | 4/9 | 16/27 | 18/18 |
| Wrong recovery proposals | 0/46 | 17/138 | 1/92 |
| Mean cost per investigation (registered limit $0.05) | no model call | $0.0059 | $0.1157 |

- All 230 runs were saved, no call was lost, and the run cost $11.4594 of the $18.00 cap.
- **Two wrong-recovery counts.** [results/report.md](results/report.md) shows 0 for both models, because it counts only a
  recovery that was proposed. The first test also counts a run with no valid answer. The table above uses the first
  test's count ([results/afterwards.md](results/afterwards.md)).
- **The rules are never wrong when they name a cause here** (25 of 25). On the 21 incidents where they don't, Sonnet was
  right in all 42 runs. That split was looked at after the run, so it's a hypothesis, not a result with a mark.
- **Is 99% believable?** Nothing sent to the model held the cause's code or a scenario number. But the incidents come
  from the same generator and the same 18 scenarios. It says nothing about new kinds of failure.
- The decision that follows: ADR-0033 and [the decision memo](../docs/decision-memo.md).

Milestone 9 compared plain rules with an AI investigator on the smallest Claude model. On root causes they were about
level. One question stayed open: is that the model's size? This run asks it. The owner approved it on 2026-12-26 with an
$18.00 cap.

## What runs

- **46 new incidents** (18, 23 and 5 in the generator's three private splits). They have their own salt, came from the
  real stack in GitHub Actions, and nobody has scored them. The first private set is never scored again. The new set
  lives in a private repository. Only its hash is here (`new-set.seal.json`).
- **Claude Haiku 5.5**, 3 passes (138 runs), **Claude Sonnet 5.6**, 2 passes (92 runs), and **the rules**, once.
- Everything the freeze covers stays as it was in Milestone 9: prompt, tools, loop, verifier, message format, thinking
  and effort settings, rules and marks. A real run refuses to start if `benchmarks/freeze.lock.json` doesn't match.

## What decides it

**Mark:** the model names the right root cause first at least **10 points** more often than the rules, on all 46
incidents. This is hypothesis 1's registered mark. The 95% interval redraws whole incidents and is shown next to it. A
gain with an interval that includes 0 is reported as such.

Reported without a new mark: recoveries, wrong recoveries, saying "not enough evidence", affected members, citations,
false claims, cost and time, and Sonnet against Haiku.

## What differs from Milestone 9, decided before the run

- A run may cost $0.60 and take 300 seconds, for both models. The registered limits are $0.05 and 120 seconds. With
  those, a slower and dearer model would fail on the limit, and the run would say nothing about its diagnosis. The report
  counts the runs that pass the registered limits.
- All three private splits are played, so the comparison has 46 incidents instead of 23.
- No second pass of the planted-text scenario without its text. Milestone 9 measured that.
- A refusal by the model counts as a failed turn, because an empty reply can't be sent back.
- One of the 46 snapshots disagreed with its manifest when it was generated. It was generated again, not relabelled. No
  arm had seen it.

## Limits

- The incidents come from the same generator and the same 18 scenarios the rules were written for. That favours the
  rules.
- 46 incidents can show a large gain. They can't show a small one.
- One prompt, tuned with Haiku. Sonnet gets no tuning of its own.

## Commands

```text
python -m realruns estimate   # checks the seal, the freeze and the private set. Sends nothing
python -m realruns dry        # the whole program with a stand-in, on the 18 public dev incidents. Sends nothing
python -m realruns run        # the real run. Needs ANTHROPIC_API_KEY in the environment. It is never printed
python -m realruns report     # writes the report again from the saved answers
python -m realruns.afterwards # the same answers by the first test's definitions
```

The private set is looked for next to this repository, in `stage10-new-set`, or where `STAGE10_NEW_SET` points. All
answers stay there, because they name incidents. Only totals are published.

The cap is held below the SDK, where a request leaves the machine (`meter.py`): the highest price a request could cost
is set aside first, and a request that doesn't fit is never sent. If a run stops, the same command goes on where it
ended, and the money already spent still counts.
