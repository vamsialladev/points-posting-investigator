"""The benchmark's arms (spec Part H). Simulated system, synthetic data.

The first commit of this package froze the pre-registration: `docs/failure-catalog.md`, `docs/hypotheses.md`,
`docs/benchmark-protocol.md` and `benchmarks/thresholds.yaml` don't change after it
(`tests/test_preregistration.py`).

- `rules`: arm B, the deterministic rules baseline. Minimal for now (RFC-0002 Phase 3); the full correlation engine
  is Milestone 5.
- `report`: runs an arm on the 18 dev incidents and writes the result file every number is quoted from.
"""
