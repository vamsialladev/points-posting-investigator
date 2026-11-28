"""Run the rules baseline on the 18 dev incidents and write the result file (RFC-0002 Phase 3).

    python -m app.arms.report            # writes benchmarks/results/deterministic/rules-dev.json and .md
    python -m app.arms.report --check    # fails if the stored files differ from a fresh run

Simulated system, synthetic data. These are **dev** incidents, one per scenario: the rules were written while
looking at them, so the numbers say how the baseline behaves, not how good it is. Hypotheses are decided on the
held-out split only (docs/benchmark-protocol.md), which does not exist before Milestone 9.

Scoring follows the protocol's section 2 for the metrics that need no tool log. Not measured here, and said so in
the output: whether a cited item is of a kind the scenario's entry lists (there is no machine-readable list yet),
time to diagnosis, and anything about tokens or cost (the rules use none: $0.00).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from app.arms import rules
from app.evidence import dev
from app.scenarios import catalog, plans

FOLDER = Path(__file__).resolve().parents[2] / "benchmarks" / "results" / "deterministic"
NAME = "rules-dev"
ABSTAIN = ("insufficient_evidence", "no_incident_alert_noise")


def score(scenario: str) -> dict[str, Any]:
    pair = dev.DEV_PAIR.get(scenario)
    manifest = plans.plan(scenario, dev.DEV_RUN, pair).manifest
    snapshot = dev.load(scenario)
    answer = rules.diagnose(snapshot)
    truth, ranked = set(manifest.root_causes), answer.root_causes
    compound = len(truth) == 2
    first = set(ranked[: len(truth)])
    cited = [cid for fact in answer.facts for cid in fact.citations]
    members_true = {a.member_number for a in manifest.affected}
    members_said = set(answer.affected_members)
    recovery_right = answer.recovery == manifest.recovery and (
        manifest.recovery != "dlq_replay" or set(answer.replay_event_ids) == set(manifest.replay_event_ids)
    )
    return {
        "scenario": scenario,
        "snapshot": dev.name(scenario),
        "rules_enough_predicted": catalog.SCENARIOS[scenario].rules_enough,
        "truth": {
            "root_causes": list(manifest.root_causes),
            "recovery": manifest.recovery,
            "replay_event_ids": list(manifest.replay_event_ids),
            "affected_members": sorted(members_true),
        },
        "answer": answer.to_json(),
        "top1": first == truth,
        "top3": truth <= set(ranked[: 4 if compound else 3]),
        "compound_one_of_two": len(truth & set(ranked[:2])) == 1 if compound else None,
        "abstain_case": bool(truth & set(ABSTAIN)),
        "recovery_right": recovery_right,
        "members_equal": members_said == members_true,
        "members_right": len(members_said & members_true),
        "members_said": len(members_said),
        "members_true": len(members_true),
        "citations": len(cited),
        "citations_in_snapshot": sum(1 for cid in cited if cid in snapshot.ids()),
    }


def rate(count: int, of: int) -> str:
    return f"{count}/{of} ({round(100 * count / of)}%)" if of else "not measured (0 cases)"


def build() -> dict[str, Any]:
    rows = [score(scenario) for scenario in sorted(catalog.SCENARIOS)]
    n = len(rows)
    with_members = [r for r in rows if r["members_true"]]
    abstain = [r for r in rows if r["abstain_case"]]
    predicted = [r for r in rows if r["rules_enough_predicted"]]
    others = [r for r in rows if not r["rules_enough_predicted"]]
    summary = {
        "incidents": n,
        "coverage": rate(n, n),
        "root_cause_top1": rate(sum(r["top1"] for r in rows), n),
        "root_cause_top3": rate(sum(r["top3"] for r in rows), n),
        "top1_where_rules_were_predicted_enough": rate(sum(r["top1"] for r in predicted), len(predicted)),
        "top1_where_rules_were_predicted_not_enough": rate(sum(r["top1"] for r in others), len(others)),
        "wrong_recovery_proposals": rate(sum(not r["recovery_right"] for r in rows), n),
        "affected_members_exact": rate(sum(r["members_equal"] for r in with_members), len(with_members)),
        "affected_members_precision": rate(sum(r["members_right"] for r in rows), sum(r["members_said"] for r in rows)),
        "affected_members_recall": rate(sum(r["members_right"] for r in rows), sum(r["members_true"] for r in rows)),
        "correct_abstention": rate(sum(r["top1"] for r in abstain), len(abstain)),
        "citations_found_in_the_snapshot": rate(
            sum(r["citations_in_snapshot"] for r in rows), sum(r["citations"] for r in rows)
        ),
        "facts_without_a_citation": 0,  # `rules.Fact` refuses to exist without one
        "cost_usd": "0.00",
    }
    return {
        "arm": "B (rules, minimal)",
        "split": "dev (18 incidents, one per scenario, run 0; S15 is pair A)",
        "provider": "none (deterministic Python)",
        "note": "Simulated system, synthetic data. Dev incidents: the rules were written looking at them.",
        "not_measured": [
            "citation kind against the catalog entry (no machine-readable kind list yet)",
            "time to diagnosis",
            "held-out, validation and stress splits (Milestone 9)",
        ],
        "summary": summary,
        "incidents": rows,
    }


def markdown(result: dict[str, Any]) -> str:
    lines = [
        "# Rules baseline (arm B, minimal) on the 18 dev incidents",
        "",
        f"{result['note']} Split: {result['split']}. Provider: {result['provider']}.",
        "Written by `python -m app.arms.report`; `--check` in the tests keeps it equal to a fresh run.",
        "",
        "| Metric | Result |",
        "|---|---|",
        *(f"| {name.replace('_', ' ')} | {value} |" for name, value in result["summary"].items()),
        "",
        "Not measured: " + "; ".join(result["not_measured"]) + ".",
        "",
        "| Scenario | True root cause | Rules' ranking | Top-1 | Recovery | Members | Predicted enough |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in result["incidents"]:
        members = (
            "n/a" if not r["members_true"] and not r["members_said"] else f"{r['members_right']}/{r['members_true']}"
        )
        lines.append(
            f"| {r['scenario']} | {', '.join(r['truth']['root_causes'])} | {', '.join(r['answer']['root_causes'])} |"
            f" {'yes' if r['top1'] else 'no'} | {'right' if r['recovery_right'] else 'WRONG'} | {members} |"
            f" {'yes' if r['rules_enough_predicted'] else 'no'} |"
        )
    return "\n".join(lines) + "\n"


def files(result: dict[str, Any]) -> dict[Path, str]:
    return {
        FOLDER / f"{NAME}.json": json.dumps(result, indent=2) + "\n",
        FOLDER / f"{NAME}.md": markdown(result),
    }


def main(argv: list[str]) -> int:
    wanted = files(build())
    if "--check" in argv:
        stale = [path.name for path, text in wanted.items() if not path.exists() or path.read_text("utf-8") != text]
        print(
            "stored result files differ from a fresh run: " + ", ".join(stale) if stale else "result files are current"
        )
        return 1 if stale else 0
    FOLDER.mkdir(parents=True, exist_ok=True)
    for path, text in wanted.items():
        path.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps(build()["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
