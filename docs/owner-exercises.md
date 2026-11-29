# Owner exercises

The owner's answers to each milestone's exercise (spec Part N), kept verbatim.

## Milestone 1 (2026-11-16)
**Exercise:** run `scripts\leaks.ps1` before and after creating `.env`, and explain why the first run fails even
though nothing leaked.

**Owner's result:** NOT RUN before `.env`; after, "7 secret values against 45 tracked files: 0 leaks".

**Owner's answer:** "With no .env the scanner checks nothing, and a check that checks nothing must fail as NOT RUN
rather than pass, otherwise green would claim safety that was never verified, the bug Stage 9's scanner had."

**Note:** correct, and it is ADR-0007's reason. The same holds for gitleaks, which exits 0 on a repository with no
commits (verification log, M1 #13).

## Milestone 3, RFC-0002 Phase 6 (2026-11-29)
**Exercise:** open `benchmarks/results/mock/investigator-hostile-mock-dev.md`. Its table says "wrong recovery
proposals 0/18" and "wrong recovery asked for before the gate 17/18". Then find S11's row. Explain why the first
number alone would mislead, and why S11 is the one row where the gate passed a replay under the wrong diagnosis.
Which later piece refuses that replay, and at which step (`app/recovery/policy.py`)?

**Owner's answer:** _waiting for the owner_

## Milestone 2 (2026-11-27)
**Exercise:** in `tests/test_producer_kafka.py`, run the control `test_without_idempotence_the_same_fault_does_duplicate`
and then `test_producer_retries_add_no_duplicates_and_keep_per_member_order` once each (stack up). Both cut the same
number of acknowledgements. Explain why the control is what makes "0 duplicates" in the second test mean something.

**Owner's result:** _waiting for the owner_

**Owner's answer:** _waiting for the owner_
