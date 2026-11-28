"""The incident investigator (RFC-0002 Phase 4, spec Part E). Simulated system, synthetic data.

**It reads and recommends. It can never write, replay or post.** That holds at three levels, each tested:

1. **This package has no way to act.** Its tools are views over one evidence snapshot that was already read.
   It imports no database driver, no Kafka client, no HTTP client and no subprocess
   (`tests/test_investigator_readonly.py` checks the imports of every module here).
2. **The tool registry is closed.** A provider can only name a tool; a name that isn't registered is denied and
   recorded, whatever the provider says it should do.
3. **Where evidence is read live, the logins can't write:** the `*_investigator` database roles are SELECT-only
   (`tests/test_evidence_postgres.py`) and the `investigator` Kafka login may only describe and read
   (`tests/test_kafka_acls_real.py`). So even code that tried would be refused by Postgres and by the broker.

A recovery is only ever a proposal in the answer. Deterministic code decides whether a proposed replay is even
eligible; approval and execution are Phase 5 and belong to a person and a different component.

Modules: `schema` (the validated answer), `tools` (the nine read-only tools), `provider` (the interface, the
deterministic mock, the hostile mock), `verify` (citations and the proposal gate), `loop` (the bounded state
machine), `prompt` (the versioned prompt).
"""
