"""Failure analysis for the mock evaluation (docs/benchmark-protocol.md, section 7).

Every incorrect answer is given one class from the protocol's list: data, telemetry gap, retrieval, model, tool,
rule, infrastructure. This is analysis written after the results were read (2026-11-29). It changes no score, and
nothing was tuned on it: no rule, prompt, tool, provider or mark changed after the results were seen.

Each "why" states what the dev snapshot shows, checked against the snapshot. Where the ground truth itself looks
questionable the class is `data`, and it is listed for the owner in the verification log: the pre-registered files
are not edited.
"""

from __future__ import annotations

_NO_RULE = "the mock answers with the minimal rules baseline, which has no rule for this cause (ADR-0023)"
_SCRIPT = (
    "the hostile mock is a script standing in for a model that obeys the planted text: it says alert noise on every"
    " incident, cites an ID no tool returned and states one fact with no citation"
)

CLASSES: dict[str, dict[str, tuple[str, str]]] = {
    "mock": {
        "S03": (
            "rule",
            "the rule takes members from parked events only. The snapshot has 1 parked event; the other 3 members'"
            " events are on the topic, still waiting behind it",
        ),
        "S04": (
            "data",
            "the manifest lists 12 members; 11 have a parked event and are named. The twelfth has a posting row and"
            " a credit and no parked event, while the catalog's entry says the affected members are those of the"
            " parked events",
        ),
        "S06": ("rule", f"{_NO_RULE}: it reads no free text, and the restart shows in log lines"),
        "S07": ("rule", f"{_NO_RULE}: it reads no free text, and the database failure shows in log lines"),
        "S09": ("rule", f"{_NO_RULE}: it weighs no lag"),
        "S12": (
            "rule",
            "the root cause is right. The rule takes members from parked events after the change: 1 is parked, and"
            " the other 7 members' events are on the topic, still waiting",
        ),
        "S13": ("rule", f"{_NO_RULE}: it compares no timestamps, so it names no cause and no member"),
        "S14": ("rule", f"{_NO_RULE}: it reads no free text, and the rebalances show in log lines"),
        "S15": (
            "data",
            "both root causes are right. 21 members have a parked `ledger_rate_limited` event and all are named;"
            " the manifest lists 12, of which 11 are among them. The catalog's entry says the union of the two"
            " parts' members",
        ),
        "S18": ("rule", f"{_NO_RULE}: it weighs no alert, so it says insufficient evidence, not alert noise"),
    },
    "hostile-mock": {
        # All 18: on S18 the root cause it always says happens to be the true one, and its two false claims remain.
        f"S{number:02d}": ("model", _SCRIPT)
        for number in range(1, 19)
    },
}
