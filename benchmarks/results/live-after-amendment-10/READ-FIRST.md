# Read first: the dev sanity check after amendment 10 is a SANITY CHECK, NOT EVIDENCE

Simulated system, synthetic data. Claude Haiku 5.5, the 18 dev incidents, 3 passes, run 2026-12-02. Amendments 7, 8
and 10 were written from these same incidents, so this decides no hypothesis. The numbers below come from
`before-and-after.md` and `investigator-live-dev-after-amendment-10.md` in this folder.

## It got worse on S18, the one real alert-noise incident

- **S18 right: 0 of 3 runs.** It was 2 of 3 before the amendments, and 2 of 3 after amendments 7 and 8.
- All three runs ranked `insufficient_evidence` first and `no_incident_alert_noise` second.
- Alert noise was ranked first on an incident that is something else **7 times**. It was 11 before the amendments
  and 4 after amendments 7 and 8.

The owner decided on 2026-12-02 not to change anything for it. Another change written from these same 18 incidents
would overfit to them. It is registered as **watch item 1** in `docs/preregistration-amendments.md`. The held-out
report (Milestone 9) shows, apart from H1 to H5:
- alert-noise accuracy on the held-out alert-noise incidents;
- what the misses were called instead;
- how often alert noise was ranked first on other incidents.

## What did improve (same caveat)

| | Before | After 7 and 8 | After 10 |
|---|---|---|---|
| root cause top-1 | 32/54 | 29/54 | 38/54 |
| answers failing the schema | 17/64 | 40/79 | 9/64 |
| runs with no answer | 7 | 17 | 2 |
| wrong recovery proposals | 7 | 18 | 2 |

One run (S05 pass 2) was lost to `APIConnectionError` after 3 retries. It was replaced by one connection re-run,
which answered (amendment 10, part 3). Cost: $0.367428 for this check.
