"""`scripts\\env_remove_unused.ps1`: it removes only names the project no longer uses, and prints names only.

The script is run for real, by PowerShell, on a made-up file in a temporary folder. The real `.env` is never read
here. Every value below is fake.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "env_remove_unused.ps1"
SHELL = shutil.which("pwsh") or shutil.which("powershell")
FAKE = [
    "# a comment that mentions DESK_DB_PASSWORD=",
    "POSTGRES_PASSWORD=fake-value-aaaa-1111",
    "DESK_DB_PASSWORD=fake-value-bbbb-2222",
    "",
    "export REPLAYER_DB_PASSWORD=fake-value-cccc-3333",
    "MY_DESK_DB_PASSWORD=fake-value-dddd-4444",
    "DESK_DB_PASSWORD_OLD=fake-value-eeee-5555",
    "LEDGER_API_TOKEN=fake-value-ffff-6666",
]
VALUES = re.findall(r"fake-value-[a-f]{4}-\d{4}", "\n".join(FAKE))


def run(env_file: Path, *names: str) -> subprocess.CompletedProcess[str]:
    if SHELL is None:
        pytest.skip("no PowerShell (pwsh or powershell) on this machine")
    command = [SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT)]
    command += ["-Names", ",".join(names), "-EnvFile", str(env_file)]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False, timeout=120)


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / "made-up.env"
    path.write_text("\n".join(FAKE) + "\n", encoding="utf-8")
    return path


def test_it_removes_exactly_the_named_lines_and_prints_names_and_no_value(env_file):
    done = run(env_file, "DESK_DB_PASSWORD", "REPLAYER_DB_PASSWORD", "NEVER_WAS_THERE")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Removed 2 line(s)" in done.stdout and "DESK_DB_PASSWORD, REPLAYER_DB_PASSWORD" in done.stdout
    assert "Not present: NEVER_WAS_THERE" in done.stdout and "No value was printed" in done.stdout
    assert not any(value in done.stdout + done.stderr for value in VALUES)
    kept = env_file.read_text(encoding="utf-8").splitlines()
    assert kept == [line for n, line in enumerate(FAKE) if n not in (2, 4)], "every other line, in order"
    assert not env_file.read_bytes().startswith(b"\xef\xbb\xbf"), "no byte-order mark"
    again = run(env_file, "DESK_DB_PASSWORD", "REPLAYER_DB_PASSWORD")
    assert again.returncode == 0 and "Nothing to remove" in again.stdout
    assert env_file.read_text(encoding="utf-8").splitlines() == kept


@pytest.mark.parametrize("name", ["POSTGRES_PASSWORD", "LEDGER_API_TOKEN", "ANTHROPIC_API_KEY"])
def test_a_name_the_project_still_uses_is_refused_and_nothing_is_changed(env_file, name):
    before = env_file.read_bytes()
    done = run(env_file, "DESK_DB_PASSWORD", name)
    assert done.returncode == 2 and f"still in use: {name}" in done.stdout
    assert env_file.read_bytes() == before
    assert not any(value in done.stdout + done.stderr for value in VALUES)


@pytest.mark.parametrize("name", ["desk_db_password", "A=B", "X;rm", ".*"])
def test_something_that_is_not_a_setting_name_is_refused(env_file, name):
    before = env_file.read_bytes()
    assert run(env_file, name).returncode == 2
    assert env_file.read_bytes() == before


def test_a_missing_file_is_not_run(tmp_path):
    done = run(tmp_path / "absent.env", "DESK_DB_PASSWORD")
    assert done.returncode == 3 and "NOT RUN" in done.stdout


def test_the_script_never_prints_a_line_of_the_file_and_writes_no_backup():
    text = SCRIPT.read_text(encoding="utf-8")
    printed = re.findall(r"Write-Host[^\n]*", text)
    assert printed and not any("$line" in line or "$existing" in line or "$kept)" in line for line in printed)
    assert "Copy-Item" not in text and ".bak" not in text
    # The two names of ADR-0028 are really gone from the template, so the script will accept them.
    template = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"^#?\s*(DESK_DB_PASSWORD|REPLAYER_DB_PASSWORD)=", template, flags=re.M)
