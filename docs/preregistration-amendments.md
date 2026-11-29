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
- **Order:** this list was committed before any score used it. At that commit no scorer imports it
  (`tests/test_evidence_kinds.py::test_no_score_uses_the_list_yet_and_the_catalog_is_untouched`). The first score
  that uses it will be a later commit and will say so here.
