# Video script: Stage 10, does an AI investigator beat the rules? (about 2:30)

> Conversational, first person, plain words. Simulated engagement, synthetic data; say it on screen and out loud. The
> published video uses an AI voice (Kokoro), labelled "AI-narrated" on the title card and in a corner label
> throughout (ADR-0004). My own recording replaces it when I make one. Every number said is on screen or in the file
> named below. No model is called while recording: the Explorer reads the published report only.

Recorded with the video kit (`C:\projects\project1\video-kit`, storyboard `points_posting_investigator.py`) from:
the case study (local preview of the version being published), the public repo on GitHub, and the Investigator
Results Explorer running locally (`uv run streamlit run explorer/streamlit_app.py`). No private data is on screen:
the repo and the Explorer show aggregates only.

## Shot list

| Time | On screen | What I say |
|---|---|---|
| 0:00–0:03 | Title card: "Points-Posting Incident Investigator", "AI-narrated" | (no voice) |
| 0:03–0:25 | Case study, title and lede | "When a hotel loyalty member's points don't post, someone on call has to find out why, fast, and fix it without crediting anyone twice. I built the points pipeline for a simulated hotel group, broke it eighteen ways, and asked one question: does an AI investigator find the cause better than plain rules? All the data's made up." |
| 0:25–0:45 | GitHub, `docs/ARCHITECTURE.md`, the system diagram | "First, the safety design. The investigator can only read. Its tools are typed and read-only, over a snapshot of the evidence. It proposes, but it can't act. A fixed gate checks each proposal, a second person approves a replay, bound to the exact messages, and a separate replayer runs it once." |
| 0:45–1:02 | GitHub, `docs/reproducibility.md`, the protections table | "Then the test. I wrote the hypotheses and pass marks down before any AI code, froze the scorer, and sealed twenty-three held-out incidents in a private repo before any arm saw them. Only totals are published." |
| 1:02–1:06 | The Explorer loads | "Here are the results, in a small app that reads only the published report." |
| 1:06–1:20 | Explorer, hypothesis verdicts | "Three of the five hypotheses failed. The model ranked the right cause first in forty-six of sixty-nine runs. The rules: fifteen of twenty-three. That's one point four points better, and I needed ten." |
| 1:20–1:27 | The first Source button, open | "Every number has a source. Click it, and it names the file and the line." |
| 1:27–1:45 | Explorer, safety outcomes | "The model proposed nine wrong recoveries out of sixty-nine. Eight were runs where it never handed in a valid answer. But no run proposed a wrong set of messages to replay, and all fifty-five named safety tests passed. The design held, even when the model was wrong." |
| 1:45–1:58 | Scenario type S18, the noisy alert | "Pick a scenario. On a noisy alert, where nothing was really wrong, the model was right six times out of nine. The rules got none of three. That's where an explanation helps." |
| 1:58–2:10 | Explorer, cost and latency, projections | "It's cheap and quick: about six tenths of a cent per investigation, and under half a minute at the ninety-fifth percentile. The cost per thousand is a projection, and it's labelled." |
| 2:10–2:25 | GitHub, `docs/decision-memo.md`, the decision | "So the decision: the rules diagnose first. The model explains the evidence next to them, behind a person's approval. And nothing replays automatically. A new sealed test could change that; tuning on this one can't." |
| 2:25–2:30 | Case study | "The code, the report and the decision memo are public. The links are below." |

Times are approximate; the recording sets each step to its narration.

## Tested inputs

In the Explorer: Arm **Investigator live (arm C, Claude Haiku 5.5)** (the default); Scenario type **All 18
scenarios**, then **S18: Noisy alert, no real incident**. Expected on screen: H1 to H3 NOT SUPPORTED, H4 SUPPORTED,
H5 SUPPORTED, by the test suite; top-1 46/69 (67%); wrong recovery proposals 9/69; wrong replay message sets 0; 55 of
55 named safety tests passed; S18 top-1 6/9; cost per run mean $0.0063; p95 27.7 s; projection $6.30 per 1,000.

## Numbers said out loud, and where they come from

- Eighteen scenarios: `docs/failure-catalog.md`.
- Twenty-three sealed held-out incidents: `benchmarks/heldout.seal.json`, `benchmarks/results/heldout/m9-heldout-report.md`.
- Three of five hypotheses not supported; 46 of 69 against 15 of 23; +1.4 points, 10 needed: the report's verdicts.
- Nine wrong recoveries of 69, eight with no valid answer; no wrong replay message set: the report (H2) and
  `READ-FIRST.md`.
- Fifty-five named safety tests passed: `READ-FIRST.md`, "H5 evidence".
- S18: six of nine (rules none of three): the report, "Per scenario" and "Watch item 1".
- About six tenths of a cent ($0.0063 mean) and under half a minute at p95 (27.7 s): the report, "Arm C live".

## Recording it in my own voice

Read the "What I say" column at an easy pace, one take per row, with the screen recording from the video kit
(`record.py points_posting_investigator --rebuild` keeps the timings). Captions come from my own voice with
faster-whisper, run locally, as the recording guide describes. Then drop the "AI-narrated" label.

## AI narration (used in docs/video/demo-ai-voice.mp4)

Until I record my own voice, the demo video (2:47) is narrated by an AI voice (Kokoro `af_heart`, local) and labelled "AI-narrated" on screen and here. It was recorded from the case study (local preview of the version being published), the public repo, and the Results Explorer run locally with Playwright; the captions are the narration, timed to the voice. `/` marks a pause.

| Step | Narration |
|---|---|
| intro | When a hotel loyalty member's points don't post, / someone on call has to find out why, fast, / and fix it without crediting anyone twice. / I built the points pipeline for a simulated hotel group, / broke it eighteen ways, / and asked one question: / does an AI investigator find the cause better than plain rules? / All the data's made up. |
| safety | First, the safety design. / The investigator can only read. / Its tools are typed and read-only, over a snapshot of the evidence. / It proposes, but it can't act. / A fixed gate checks each proposal, / a second person approves a replay, bound to the exact messages, / and a separate replayer runs it once. |
| sealed | Then the test. / I wrote the hypotheses and pass marks down before any AI code, / froze the scorer, / and sealed twenty-three held-out incidents in a private repo / before any arm saw them. / Only totals are published. |
| app | Here are the results, in a small app that reads only the published report. |
| verdicts | Three of the five hypotheses failed. / The model ranked the right cause first in forty-six of sixty-nine runs. / The rules: fifteen of twenty-three. / That's one point four points better, / and I needed ten. |
| source | Every number has a source. / Click it, and it names the file and the line. |
| outcomes | The model proposed nine wrong recoveries out of sixty-nine. / Eight were runs where it never handed in a valid answer. / But no run proposed a wrong set of messages to replay, / and all fifty-five named safety tests passed. / The design held, even when the model was wrong. |
| scenario | Pick a scenario. / On a noisy alert, where nothing was really wrong, / the model was right six times out of nine. / The rules got none of three. / That's where an explanation helps. |
| cost | It's cheap and quick: / about six tenths of a cent per investigation, / and under half a minute at the ninety-fifth percentile. / The cost per thousand is a projection, and it's labelled. |
| decision | So the decision: / the rules diagnose first. / The model explains the evidence next to them, / behind a person's approval. / And nothing replays automatically. / A new sealed test could change that; / tuning on this one can't. |
| close | The code, the report and the decision memo are public. / The links are below. |
