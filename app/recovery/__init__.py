"""Human-approved replay (RFC-0002 Phase 5, ADR-0027). Deterministic Python only: no model is called here.

Three components, three logins:
- the **investigator** (`app/investigator`) only proposes: a recovery inside a stored answer. It imports nothing
  from this package and holds none of its logins.
- the **desk** (`desk.py`) turns a stored run's proposal into a bound proposal and records a person's approval.
  It can read what a parked event is and can't change one.
- the **replayer** (`replayer.py`) executes one approval, once. Its only right in the pipeline is one database
  function that re-opens approved dead events for the retry worker. It can't write a proposal or an approval.

`policy.py` holds every rule as a pure function; `model.py` holds the binding hash; `store.py` is Postgres.
"""
