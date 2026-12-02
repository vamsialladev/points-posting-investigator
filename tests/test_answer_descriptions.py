"""Amendment 10, part 1 (2026-12-01, before M9): the strict answer tool states its limits and rules in words. Offline.

Strict mode drops length and count limits from the copy of the schema the model sees, so the model is told them in
the descriptions instead. The words come from the schema `schema.parse` enforces; these tests fail if a limit or a
cross-field rule is enforced but not stated.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from app.evaluation import live_provider as live
from app.investigator import schema

ROOT = Path(__file__).resolve().parents[1]
LIMITS = tuple(live.LIMIT_WORDS)


def nodes(node: Any, path: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], dict[str, Any]]]:
    found: list[tuple[tuple[str, ...], dict[str, Any]]] = []
    if isinstance(node, dict):
        found.append((path, node))
        for key, value in node.items():
            if key != "description":
                found += nodes(value, (*path, key))
    elif isinstance(node, list):
        for index, item in enumerate(node):
            found += nodes(item, (*path, str(index)))
    return found


def at(node: dict[str, Any], path: tuple[str, ...]) -> dict[str, Any]:
    for key in path:
        node = node[int(key)] if isinstance(node, list) else node[key]
    return node


def test_every_limit_parse_enforces_is_stated_where_the_model_sees_it():
    full = live._standalone(schema.Answer.model_json_schema())
    sent = live.answer_schema()
    stated = 0
    for path, node in nodes(full):
        for key in LIMITS:
            if isinstance(node.get(key), int):
                words = live.LIMIT_WORDS[key](node[key])
                assert words in at(sent, path).get("description", ""), f"{'/'.join(path)}: {words!r} not stated"
                stated += 1
    assert stated >= 20, "the walk found almost no limits: it is not reading the schema"


def test_the_limits_themselves_are_still_not_sent_strict_mode_cannot_take_them():
    sent = live.answer_schema()
    assert not [path for path, node in nodes(sent) if any(key in node for key in LIMITS)]
    assert live.answer_tool()["strict"] is True


def test_the_summary_says_600_characters_the_limit_most_refusals_broke():
    assert "At most 600 characters." in live.answer_schema()["properties"]["summary"]["description"]


def test_every_cross_field_rule_in_the_validators_is_stated():
    """Each `raise ValueError("...")` with a fixed message in schema.py is a rule the schema can't express. The two
    with an f-string name an unknown code; the enums already rule those out."""
    source = (ROOT / "app" / "investigator" / "schema.py").read_text(encoding="utf-8")
    fixed = set(re.findall(r'raise ValueError\("([^"]+)"\)', source))
    assert fixed, "found no validator messages: the pattern no longer matches schema.py"
    assert fixed == {message for _path, _words, message in live.CROSS_FIELD_RULES}
    sent = live.answer_schema()
    for path, words, _message in live.CROSS_FIELD_RULES:
        assert words in at(sent, path)["description"]


@pytest.mark.parametrize(
    ("answer_change", "message"),
    [
        ({"hypotheses": [{"code": "poison_event", "because": "x"}] * 2}, "a root cause is ranked once"),
        (
            {"hypotheses": [{"code": "insufficient_evidence", "because": "x"}], "missing_evidence": []},
            "insufficient_evidence must name the evidence that is missing",
        ),
        ({"recovery": {"code": "none", "replay_event_ids": ["e1"]}}, "a dlq_replay names its messages"),
        ({"recovery": {"code": "dlq_replay", "replay_event_ids": ["e1", "e1"]}}, "a message is named once"),
    ],
)
def test_each_stated_rule_is_one_parse_really_enforces(answer_change, message):
    answer = {"summary": "s", "hypotheses": [{"code": "poison_event", "because": "x"}]} | answer_change
    with pytest.raises(ValueError, match=message):
        schema.parse(answer)


def test_the_message_format_moved_on_and_the_amendment_is_registered():
    assert live.MESSAGE_FORMAT_VERSION == "live-messages-2026-12-01.2"
    amendments = (ROOT / "docs" / "preregistration-amendments.md").read_text(encoding="utf-8")
    assert "## Amendment 10 (2026-12-01, before M9)" in amendments
    assert live.MESSAGE_FORMAT_VERSION in amendments
