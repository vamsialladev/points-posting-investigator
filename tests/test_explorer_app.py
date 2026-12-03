"""The Explorer's Streamlit page (AppTest): it renders every choice, and shows only the model's cited lines."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from explorer.model import ARMS, build, scenarios

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "explorer" / "streamlit_app.py")
STDLIB = set(sys.stdlib_module_names)
LONG = 16  # the app's limit for a metric tile (streamlit_app.LONG); kept here so the test does not import the page
WRAPPED = re.compile(r"(.+)  \n\*\*(.+)\*\*", re.S)


def wrapped_line(body: str) -> tuple[str, str]:
    """(label, text) of a long value the page shows as wrapped text instead of a metric tile."""
    m = WRAPPED.fullmatch(body)
    assert m, body
    unescape = lambda s: re.sub(r"\\(.)", r"\1", s)  # noqa: E731
    return unescape(m.group(1)), unescape(m.group(2))


def run(scenario: str = "all", arm: str = "live") -> AppTest:
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.sidebar.selectbox(key="scenario").set_value(scenario).run()
    at.sidebar.radio(key="arm").set_value(arm).run()
    assert not at.exception, at.exception
    return at


@pytest.mark.parametrize("arm", list(ARMS))
@pytest.mark.parametrize("scenario", ["all", "rules-yes", "rules-no", "S16", "S17", "S18"])
def test_every_arm_renders_the_models_lines(scenario: str, arm: str) -> None:
    at = run(scenario, arm)
    view = build(scenario, arm)
    tiles = [(m.label, m.value) for m in at.metric]
    wrapped = [wrapped_line(m.value) for m in at.markdown if WRAPPED.fullmatch(m.value)]
    expected = [(line.label, line.text) for line in view.lines() if line not in view.verdicts]
    assert sorted(tiles + wrapped) == sorted(expected)
    assert all(len(value) <= LONG for _, value in tiles), "a tile would cut its value off"
    assert all(len(value) > LONG for _, value in wrapped)
    verdicts = [a.value for a in (*at.success, *at.error)]
    for line in view.verdicts:
        assert line.text in verdicts


def test_every_scenario_choice_renders() -> None:
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    for scenario in scenarios():
        at.sidebar.selectbox(key="scenario").set_value(scenario).run()
        assert not at.exception, (scenario, at.exception)


def test_the_live_arm_is_the_default_and_projections_are_labelled() -> None:
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert at.sidebar.radio(key="arm").value == "live"
    assert any("Projections" in m.value for m in at.markdown)
    assert any(c.value.startswith("**Projection**") for c in at.caption)


def test_the_page_says_simulated_and_synthetic() -> None:
    at = run()
    text = " ".join(x.value for x in at.info)
    assert "simulated client engagement" in text and "synthetic" in text and "No model is called" in text


def test_the_page_has_no_number_of_its_own() -> None:
    """Prose written into the page (not from the model) carries no digits, so no number escapes the trace."""
    tree = ast.parse((ROOT / "explorer" / "streamlit_app.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and not node.value.startswith(("http", "/blob/main/"))
        ):
            stripped = re.sub(r"\bH\d\b|Stage \d+|Haiku \d\.\d|`\{fig\.source\}` line \{fig\.line\}|#L", "", node.value)
            assert not re.search(r"\d", stripped), node.value


def test_the_explorer_imports_only_the_standard_library_and_streamlit() -> None:
    for path in (ROOT / "explorer").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                top = name.split(".")[0]
                assert top in STDLIB or top in {"streamlit", "explorer"}, f"{path.name} imports {name}"
