# Pre-registration amendments

Simulated system, synthetic data.

The pre-registered files are frozen and are not edited: `docs/failure-catalog.md`, `docs/hypotheses.md`,
`docs/benchmark-protocol.md`, `benchmarks/thresholds.yaml` (`benchmarks/preregistration.lock.json`,
`tests/test_preregistration.py`). This file records anything decided about them afterwards, in the open, with the
date, who decided, what changed and what did not. An amendment never changes a threshold, a hypothesis, a
root-cause code or a recovery code. Held-out data is never edited; none exists yet.

## Amendment 1 (2026-11-29, before M9): the catalog's evidence kinds as a list. Meaning unchanged
- **Decided by:** the owner, 2026-11-29: "yes, in its own commit beside the catalog, before any score uses it.
  Record it as a pre-M9 amendment, meaning unchanged."
- **Why:** the protocol counts a citation as correct when the cited evidence "is of a kind the scenario's entry
  lists as evidence". The catalog lists the kinds in sentences. A scorer needs a list. Until now that half of
  citation correctness was reported as "not measured" (the rules' result since Phase 3, the mock results in
  Phase 6).
- **What was added:** `docs/failure-catalog.evidence-kinds.yaml`, beside the catalog, and a reader,
  `app/scenarios/evidence_kinds.py`.
  - Each kind is one of the 12 stored evidence kinds (`app/evidence/model.py`), with the exact words of the
    entry's Evidence line it stands for. `tests/test_evidence_kinds.py` fails if the words are not in that entry.
  - A kind is listed when the Evidence line names it as something that is there, or as something whose absence
    is the evidence ("no parked events").
  - S15 is the union of its pair's two entries. S17 is S05's.
- **What did not change:** the catalog, its hash, and what any entry says. No kind was added that an Evidence
  line does not name.
- **What the words don't settle, written down and not decided:**
  - Metrics the entries name (`posting_*`) are not stored before Milestone 4, so they have no kind.
  - S16's Evidence line names only absences. The member's question is in its Trigger line, so the kind
    `question` is not listed. A citation of the question record on S16 will count as not listed.
  - S17's planted log message is in the "planted texts" list, not in the Evidence line, so `log` is not listed
    for S17.
  - S14 names lag and says it isn't stored; a snapshot holds the lag read at that moment.
  - S18's "end offsets not moving" maps to no kind of its own.
- **Commit:** `20e98f7`.
- **Order:** this list was committed before any score used it. At that commit no scorer imports it
  (`tests/test_evidence_kinds.py::test_no_score_uses_the_list_yet_and_the_catalog_is_untouched`). The first score
  that uses it will be a later commit and will say so here.

## Amendment 2 (2026-11-29, before M9): two dev manifests listed the wrong affected members. Fixed; old and new numbers
- **Decided by:** the owner, 2026-11-29: "find the root cause before M9. If it's a manifest or trigger bug, fix
  it, re-score the affected dev incidents, and record both the old and new numbers as an amendment; never edit
  held-out data."
- **What was seen:** in the Phase 6 mock evaluation, the manifests of S04 and S15 pair A each listed 12 affected
  members, while the dev snapshots showed 11 and 21 members with a parked `ledger_rate_limited` event.
- **Root cause: a manifest bug in `app/scenarios/plans.py`, in two parts.** The catalog was right; the triggers
  were right; the snapshots were right.
  1. **S04 listed every member it sent an event for.** The limited ledger has a burst of 1, so the first event
     goes through, posts, and is never parked. The catalog's rule is "the members of the parked events". In the
     S04 snapshot, events 1 to 11 are parked and event 0 has a posting row and a credit.
  2. **S15 pair A listed only its S04 part's members.** The ledger's rate limit is one setting for the whole
     stack, so the S10 part's 10 events go through the same limited ledger and are parked as
     `ledger_rate_limited` as well. The catalog says the affected members are "the union of the two entries",
     and by S04's entry that is the members of the parked events. In the pair A snapshot all 10 are parked.
- **The fix:** S04's manifest leaves out the event the burst lets through. S15's manifest adds the other part's
  members when S04 is a part. `tests/test_scenarios_plans.py::test_the_rate_limit_manifests_name_exactly_the_members_whose_events_were_parked`
  compares both manifests with the stored snapshots.
- **What changed in the ground truth:** S04 affected members 12 → 11. S15 pair A 12 → 21. Nothing else: no root
  cause, no recovery, no other scenario, not pair B.
- **The dev incidents re-scored.** Only the affected-members rows moved. Root cause, recovery, citations, false
  claims and abstention are the same to the digit.

  | Result file | Metric | Before | After |
  |---|---|---|---|
  | `benchmarks/results/deterministic/rules-dev` (arm B) | affected members exact | 6/11 (55%) | 8/11 (73%) |
  | | affected members precision | 42/52 (81%) | 52/52 (100%) |
  | | affected members recall | 42/62 (68%) | 52/70 (74%) |
  | `benchmarks/results/mock/investigator-mock-dev` | affected members exact | 6/11 (55%) | 8/11 (73%) |
  | | affected members precision | 42/52 (81%) | 52/52 (100%) |
  | | affected members recall | 42/62 (68%) | 52/70 (74%) |
  | `benchmarks/results/mock/investigator-hostile-mock-dev` | affected members exact | 0/11 | 0/11 |
  | | affected members recall | 0/62 (0%) | 0/70 (0%) |
  | all three | root cause top-1, wrong recoveries, false claims | unchanged | unchanged |

  The old files are in the history at `91c54c3` (the Phase 6 merge). In the mock result, S04 and S15 are no
  longer incorrect answers, so they left the failure analysis (10 incorrect answers became 8).
- **A limit that stays:** which event the burst lets through, and whether every event of the other part is
  parked, depend on timing. The manifest states what the trigger is built to produce, and the two dev snapshots
  agree with it. **For M9:** every generated incident's manifest is checked against its own snapshot in the same
  way before it enters the dataset, and an incident that disagrees is regenerated, not relabelled.
- **Held-out data:** none exists; none was touched. The M9 dataset will be generated with the fixed plans.

## Amendment 3 (2026-11-29, before any live call): the live run's model settings, thinking included
- **Decided by:** the owner, 2026-11-29: "Haiku 5.5's default thinking must be a recorded, pre-registered
  setting, not an accident. Write the exact thinking setting into the pre-registration (in its own commit)
  before any live call."
- **Why:** Claude Haiku 5.5 thinks by default. The first build of the live provider sent no thinking setting,
  so thinking would have been on only because of a default. Thinking changes answers, time and cost (thinking
  tokens are billed as output tokens), so it is part of what is being measured.
- **What was added:** `benchmarks/live-run-settings.yaml`, in its own commit, before any live call. The
  provider now sends the settings written out on every call, and `tests/test_live_settings.py` fails if the
  code and the file differ.
  - **Thinking: `adaptive`** (on; the model decides how much to think on each turn).
  - **Effort: `medium`** (the model's documented default, sent explicitly).
  - **Output limit: 8,192 tokens per call,** thinking included.
  - No sampling parameters (the model rejects non-default values). No prompt caching.
  - Model `claude-haiku-5-5`; 3 passes per incident; $0.05 per run; $3.00 in total; no retries inside the SDK.
- **What did not change:** no frozen file, threshold, hypothesis, prompt or tool. The frozen files are not
  edited, so the setting is registered here and in the file beside them, as amendments 1 and 2 were.
- **Order:** this commit comes before the first live call. No live result exists at this commit
  (`tests/test_live_runner.py::test_no_live_result_is_committed_before_the_owners_go_ahead`).
- **What it does to the estimate:** the earlier estimate assumed 4,000 output tokens per run, thinking
  included. That was a guess. After the first live run (one run of S05) the estimate is rewritten with the
  measured output tokens, before the full run starts.
- **If a setting must change after a live call** (say the API refuses one): that is a new amendment, and every
  live result made with the old settings is marked stale.

## Open question (2026-11-29, not an amendment yet): S03 and S12 list more delayed members than their snapshots show
- **Found by:** `python -m app.scenarios.manifest_check`, the automated form of amendment 2's check, on its
  first run.
- **What is seen:** S03's manifest lists 4 delayed members and S12's lists 8. Each dev snapshot shows 1 parked
  event. The other events are on the topic, still waiting behind the first: each trigger ends as soon as one
  event is parked.
- **By the catalog's words** ("the members of the parked events") the snapshots show 1 member each.
- **Nothing was changed.** No manifest, trigger, snapshot or score. The two disagreements are listed by name in
  `app/scenarios/manifest_check.py` (`RECORDED`), and CI lets through exactly those two and nothing else.
- **For the owner to decide:** (a) the trigger waits until every event is parked, the two dev snapshots are
  captured again in GitHub Actions and the dev incidents re-scored (recommended: the incident then shows what
  the manifest says); or (b) the manifests list only the members parked at the snapshot. Either becomes
  amendment 4, with old and new numbers.

