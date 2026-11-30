"""`scripts\\env_set_live.ps1`: it switches a `.env` to the live model and back, and prints names only.

The script is run for real, by PowerShell, on a made-up file in a temporary folder. The real `.env` is never read
here. Every value below is fake, and the fake key is put together at run time so that no key-shaped literal is in
the repository.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "env_set_live.ps1"
SHELL = shutil.which("pwsh") or shutil.which("powershell")
FAKE_KEY = "-".join(["sk", "ant", "made", "up", "for", "a", "test", "0000000000"])
BEFORE = [
    "# ---------- AI ----------",
    "POSTGRES_PASSWORD=made-up-value-one",
    "AI_PROVIDER=mock",
    "ANTHROPIC_API_KEY=",
    "ANTHROPIC_MODEL=",
    "LLM_BUDGET_USD_PER_RUN=1.00",
    "FEATURE_LIVE_AI=false",
    "FEATURE_N8N=false",
]


def run(env_file: Path, *flags: str, typed: str | None = None) -> subprocess.CompletedProcess[str]:
    if SHELL is None:
        pytest.skip("no PowerShell (pwsh or powershell) on this machine")
    command = [SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-EnvFile", str(env_file)]
    command += list(flags)
    return subprocess.run(command, cwd=ROOT, input=typed, capture_output=True, text=True, check=False, timeout=120)


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "made-up.env"
    path.write_text("\n".join(BEFORE) + "\n", encoding="utf-8")
    return path


def test_it_sets_the_four_live_settings_keeps_every_other_line_and_prints_no_value(env_file):
    done = run(env_file, "-KeyFromStdin", typed=FAKE_KEY + "\n")
    assert done.returncode == 0, done.stdout + done.stderr
    said = done.stdout + done.stderr
    assert "AI_PROVIDER, ANTHROPIC_API_KEY, ANTHROPIC_MODEL, FEATURE_LIVE_AI" in said
    assert "No value was printed" in said and FAKE_KEY not in said and "sk-ant" not in said
    assert env_file.read_text(encoding="utf-8").splitlines() == [
        "# ---------- AI ----------",
        "POSTGRES_PASSWORD=made-up-value-one",
        "AI_PROVIDER=anthropic",
        "ANTHROPIC_API_KEY=" + FAKE_KEY,
        "ANTHROPIC_MODEL=claude-haiku-5-5",
        "LLM_BUDGET_USD_PER_RUN=1.00",
        "FEATURE_LIVE_AI=true",
        "FEATURE_N8N=false",
    ]
    assert not env_file.read_bytes().startswith(b"\xef\xbb\xbf"), "no byte-order mark"
    assert sorted(p.name for p in env_file.parent.iterdir()) == ["made-up.env"], "no backup copy of the secrets"


def test_what_it_writes_is_what_the_live_runner_accepts(env_file):
    from dotenv import dotenv_values

    from app.evaluation import live_dev

    run(env_file, "-KeyFromStdin", typed=FAKE_KEY + "\n")
    values = {name: value or "" for name, value in dotenv_values(env_file).items()}
    assert live_dev.live_problems(values, live_dev.CONFIRMATION) == []


@pytest.mark.parametrize("typed", ["", "\n", "not-a-key\n", "sk-ant-short\n", "sk-ant-has spaces in it 0000000000\n"])
def test_a_key_with_the_wrong_shape_is_refused_not_echoed_and_nothing_changes(env_file, typed):
    done = run(env_file, "-KeyFromStdin", typed=typed)
    assert done.returncode == 2
    said = done.stdout + done.stderr
    assert "Refused" in said and "Nothing was changed" in said
    assert typed.strip() == "" or typed.strip() not in said
    assert env_file.read_text(encoding="utf-8").splitlines() == BEFORE


def test_off_goes_back_to_mock_and_empties_the_key(env_file):
    run(env_file, "-KeyFromStdin", typed=FAKE_KEY + "\n")
    done = run(env_file, "-Off")
    assert done.returncode == 0 and "Back to mock" in done.stdout and FAKE_KEY not in done.stdout + done.stderr
    lines = env_file.read_text(encoding="utf-8").splitlines()
    assert "AI_PROVIDER=mock" in lines and "FEATURE_LIVE_AI=false" in lines and "ANTHROPIC_API_KEY=" in lines
    assert FAKE_KEY not in env_file.read_text(encoding="utf-8")
    assert "POSTGRES_PASSWORD=made-up-value-one" in lines and len(lines) == len(BEFORE)


def test_a_missing_name_is_added_and_a_repeated_one_is_written_once(tmp_path):
    path = tmp_path / "made-up.env"
    path.write_text("AI_PROVIDER=mock\nexport AI_PROVIDER=mock\nOTHER=kept\n", encoding="utf-8")
    assert run(path, "-KeyFromStdin", typed=FAKE_KEY + "\n").returncode == 0
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines.count("AI_PROVIDER=anthropic") == 1 and not any("mock" in line for line in lines)
    assert lines[1] == "OTHER=kept" and "FEATURE_LIVE_AI=true" in lines and "ANTHROPIC_MODEL=claude-haiku-5-5" in lines


def test_no_env_file_is_not_run_and_the_key_has_no_parameter(tmp_path):
    done = run(tmp_path / "absent.env", "-KeyFromStdin", typed=FAKE_KEY + "\n")
    assert done.returncode == 3 and "NOT RUN" in done.stdout and not (tmp_path / "absent.env").exists()
    script = SCRIPT.read_text(encoding="utf-8")
    declared = script.split("param(", 1)[1].split(")", 1)[0]
    assert "$Key," not in declared and "$Value" not in declared and "[string]$Key" not in declared
    assert "-AsSecureString" in script, "the prompt is hidden"
