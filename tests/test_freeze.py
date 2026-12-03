"""The freeze before M9: what the model is sent and how it is scored, fixed before any held-out run (2026-12-01).

- `benchmarks/freeze.lock.json` matches every frozen file and every definition built from them and sent to the API.
- The lock names exactly the frozen files and definitions, so nothing can be dropped from it quietly.
- Once a held-out result exists, the lock and every frozen file were last committed before the first one.
- A shallow clone can't answer the order question, so it fails (rule 7: a check that tests nothing must fail).

The order logic runs against throwaway repositories too, so it is known to fail when it should.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("freeze_lock", ROOT / "scripts" / "freeze_lock.py")
assert _SPEC and _SPEC.loader
freeze_lock = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(freeze_lock)

LOCK = freeze_lock.LOCK
SENT = ("system_prompt", "answer_tool", "read_tools", "request_settings")
# Any result file or folder under benchmarks/results/ whose name says held-out.
HELDOUT = (":(glob)benchmarks/results/**/*heldout*", ":(glob)benchmarks/results/**/*heldout*/**")


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=False)
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr.strip()}"
    return done.stdout.strip()


def order_problems(repo: Path, frozen: tuple[str, ...] = freeze_lock.FROZEN) -> list[str]:
    """Why the history does not show the freeze before every held-out result. Empty means it does."""
    if git(repo, "rev-parse", "--is-shallow-repository") == "true":
        return ["shallow clone: the history needed to check the order is missing (fetch-depth: 0)"]
    if not git(repo, "log", "-1", "--format=%H", "--", LOCK):
        return [f"{LOCK} is not committed"]
    heldout = git(repo, "log", "--reverse", "--format=%H", "--", *HELDOUT).splitlines()
    if not heldout:
        return []
    first = heldout[0]
    problems = []
    for name in (LOCK, *frozen):
        last = git(repo, "log", "-1", "--format=%H", "--", name)
        before = subprocess.run(
            ["git", "-C", str(repo), "merge-base", "--is-ancestor", last, first], capture_output=True, check=False
        )
        if not last or last == first or before.returncode != 0:
            problems.append(
                f"{name} was last committed in {last[:7]}, not before the first held-out result {first[:7]}"
            )
    return problems


# --- this repository ---------------------------------------------------------------------------------------------


def test_the_freeze_matches_every_frozen_file_and_every_sent_definition():
    locked = json.loads((ROOT / LOCK).read_text(encoding="utf-8"))
    assert freeze_lock.differences(locked, freeze_lock.current()) == []


def test_the_lock_names_exactly_the_frozen_files_and_definitions():
    locked = json.loads((ROOT / LOCK).read_text(encoding="utf-8"))
    assert sorted(locked["files"]) == sorted(freeze_lock.FROZEN)
    assert sorted(locked["sent"]) == sorted(SENT)
    assert all((ROOT / name).is_file() for name in freeze_lock.FROZEN)


def test_the_freeze_covers_the_prompt_the_answer_schema_the_scorers_and_the_amendments():
    for name in (
        "app/investigator/prompt.py",
        "app/evaluation/live_provider.py",
        "app/evaluation/claims.py",
        "app/evaluation/injection.py",
        "app/scenarios/composition.py",
        "app/evaluation/heldout.py",
        "app/arms/rules.py",
        "benchmarks/thresholds.yaml",
        "docs/preregistration-amendments.md",
    ):
        assert name in freeze_lock.FROZEN


def test_the_freeze_is_committed_before_any_held_out_result():
    assert order_problems(ROOT) == []


def test_the_check_exits_1_on_a_difference(monkeypatch):
    real = freeze_lock.sent

    def changed() -> dict[str, str]:
        return {**real(), "answer_tool": "0" * 64}

    monkeypatch.setattr(freeze_lock, "sent", changed)
    assert freeze_lock.main([]) == 1


def test_a_changed_generated_schema_is_a_difference_even_with_no_file_changed():
    now = freeze_lock.current()
    later = {"files": now["files"], "sent": {**now["sent"], "read_tools": "f" * 64}}
    assert freeze_lock.differences(now, later) == ["sent: read_tools"]


# --- the order check can fail (throwaway repositories) ------------------------------------------------------------

FROZEN = ("app/investigator/prompt.py", "benchmarks/thresholds.yaml")


def commit(repo: Path, message: str, **files: str) -> None:
    for name, content in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", message)


def frozen(note: str = "") -> dict[str, str]:
    return {**{name: f"{name} {note}\n" for name in FROZEN}, LOCK: f"lock {note}\n"}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "start", **{"README.md": "x\n"})
    return tmp_path


def test_order_passes_when_the_freeze_precedes_the_held_out_results(repo):
    commit(repo, "freeze", **frozen())
    assert order_problems(repo, FROZEN) == []
    commit(repo, "held-out", **{"benchmarks/results/live-heldout/run.json": "{}\n"})
    commit(repo, "more", **{"benchmarks/results/investigator-heldout.json": "{}\n"})
    assert order_problems(repo, FROZEN) == []


def test_order_fails_when_there_is_no_freeze(repo):
    assert order_problems(repo, FROZEN) == [f"{LOCK} is not committed"]


def test_order_fails_when_a_held_out_result_came_first(repo):
    commit(repo, "held-out first", **{"benchmarks/results/live-heldout/run.json": "{}\n"})
    commit(repo, "freeze afterwards", **frozen())
    assert len(order_problems(repo, FROZEN)) == 3


def test_order_fails_when_the_freeze_and_a_held_out_result_share_a_commit(repo):
    commit(repo, "both", **frozen(), **{"benchmarks/results/investigator-heldout.md": "x\n"})
    assert len(order_problems(repo, FROZEN)) == 3


def test_order_fails_when_a_frozen_file_changes_after_a_held_out_result(repo):
    commit(repo, "freeze", **frozen())
    commit(repo, "held-out", **{"benchmarks/results/live-heldout/run.json": "{}\n"})
    commit(repo, "tune after seeing it", **{"app/investigator/prompt.py": "better\n"})
    problems = order_problems(repo, FROZEN)
    assert len(problems) == 1 and problems[0].startswith("app/investigator/prompt.py was last committed")


def test_a_shallow_clone_fails_instead_of_passing(repo, tmp_path_factory):
    commit(repo, "freeze", **frozen())
    commit(repo, "more", **{"README.md": "y\n"})
    shallow = tmp_path_factory.mktemp("shallow")
    git(shallow, "clone", "-q", "--depth", "1", repo.as_uri(), "clone")
    assert order_problems(shallow / "clone", FROZEN) == [
        "shallow clone: the history needed to check the order is missing (fetch-depth: 0)"
    ]
