"""Amendment 8 (2026-12-01, before M9): the answer tool is strict, with the closed lists as enums. Offline.

Strict tool use makes the API hold the model's input to the schema. It accepts only part of JSON Schema, so the
copy the API sees drops the length and count limits. These tests check that the copy is well formed, that the
enums are the closed lists, and that the validator in code still refuses everything it refused before.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from app.evaluation import live_provider as live
from app.evaluation import spend
from app.investigator import schema
from app.scenarios import catalog


def objects(node: Any, path: str = "$") -> list[tuple[str, dict[str, Any]]]:
    """Every schema node (not property-name maps), with where it is."""
    found: list[tuple[str, dict[str, Any]]] = []
    if isinstance(node, dict):
        found.append((path, node))
        for name, child in node.get("properties", {}).items():
            found += objects(child, f"{path}.{name}")
        if "items" in node:
            found += objects(node["items"], f"{path}[]")
        for key in ("anyOf", "allOf"):
            for index, child in enumerate(node.get(key, ())):
                found += objects(child, f"{path}.{key}{index}")
    return found


def test_the_tool_is_strict_and_its_schema_is_in_the_strict_subset():
    tool = live.answer_tool()
    assert tool["strict"] is True and tool["name"] == live.ANSWER_TOOL
    nodes = objects(tool["input_schema"])
    assert len(nodes) > 10
    for path, node in nodes:
        assert set(node) <= live.STRICT_KEYWORDS, (path, set(node) - live.STRICT_KEYWORDS)
        if node.get("type") == "object":
            assert node["additionalProperties"] is False, path
    assert "$ref" not in json.dumps(tool) and "$defs" not in json.dumps(tool)


def test_the_codes_are_enums_of_the_closed_lists():
    properties = live.answer_schema()["properties"]
    assert properties["hypotheses"]["items"]["properties"]["code"]["enum"] == sorted(catalog.ROOT_CAUSES)
    assert properties["recovery"]["properties"]["code"]["enum"] == sorted(catalog.RECOVERIES)


def test_the_fields_and_required_lists_are_the_validators():
    """Nothing is added or taken away: the strict copy has the same fields and the same required ones."""
    full = live._standalone(schema.Answer.model_json_schema())
    strict = live.answer_schema()
    assert set(strict["properties"]) == set(full["properties"])
    assert strict["required"] == full["required"] == ["summary", "hypotheses"]


GOOD = {"summary": "x", "hypotheses": [{"code": "poison_event", "because": "x"}]}


@pytest.mark.parametrize(
    "broken",
    [
        GOOD | {"facts": "a list of facts written as one string"},  # S09 pass 3 in the primary live run
        GOOD | {"hypotheses": [{"code": code, "because": "x"} for code in sorted(catalog.ROOT_CAUSES)[:5]]},
        GOOD | {"summary": "x" * 601},
        GOOD | {"hypotheses": []},
        GOOD | {"hypotheses": [{"code": "made_up", "because": "x"}]},
        GOOD | {"recovery": {"code": "dlq_replay"}},
        GOOD | {"confidence": 0.9},
    ],
)
def test_the_validator_in_code_still_refuses_what_the_api_copy_no_longer_limits(broken):
    with pytest.raises(ValidationError):
        schema.parse(broken)
    assert schema.parse(GOOD).root_causes == ("poison_event",)


class Recording:
    def __init__(self) -> None:
        self.messages = self
        self.sent: list[dict[str, Any]] = []

    def create(self, **arguments: Any) -> Any:
        self.sent.append(arguments)
        return SimpleNamespace(
            id="m",
            model=arguments["model"],
            stop_reason="tool_use",
            content=[{"type": "tool_use", "id": "t", "name": live.ANSWER_TOOL, "input": GOOD}],
            usage=SimpleNamespace(
                input_tokens=10, output_tokens=10, cache_read_input_tokens=0, cache_creation_input_tokens=0
            ),
        )


def test_every_call_sends_the_strict_answer_tool_and_only_it_is_strict(tmp_path):
    from app.evaluation import mock_dev
    from app.evidence import dev
    from app.investigator import loop

    client = Recording()
    ledger = spend.Ledger(tmp_path / "ledger.jsonl", 1.0, spend.DRY_RUN)
    talking = live.LiveProvider(client, "claude-haiku-5-5", ledger, run_id="strict-check")
    loop.investigate(dev.load("S05"), mock_dev.QUESTION, talking, run_id="strict-check")
    assert client.sent
    for arguments in client.sent:
        strict = [tool["name"] for tool in arguments["tools"] if tool.get("strict")]
        assert strict == [live.ANSWER_TOOL]
        assert next(t for t in arguments["tools"] if t["name"] == live.ANSWER_TOOL) == live.answer_tool()
