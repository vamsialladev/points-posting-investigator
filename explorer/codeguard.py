"""Keeps the page and its modules on the same version after an update of the running app.

Streamlit Cloud updates a running app in place: it runs the new page, but it can keep the old modules in memory. On
2026-12-27 the page then asked the old `explorer.model` for a list it didn't have, and stopped there. So before the page
imports anything from this package, it compares the package's files with the ones this process last saw, and drops the
modules if they changed. The same guard as Stage 1's `codeguard.py`.
"""

from __future__ import annotations

import hashlib
import os
import sys
from collections.abc import MutableMapping
from pathlib import Path

PACKAGE = "explorer"
STAMP_KEY = "STAGE_TEN_EXPLORER_STAMP"


def code_stamp(folder: Path) -> str:
    """Changes whenever a .py file in the folder is added, removed or edited."""
    parts = []
    for path in sorted(folder.glob("*.py")):
        stat = path.stat()
        parts.append(f"{path.name}:{stat.st_mtime_ns}:{stat.st_size}")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def refresh(
    folder: Path,
    environ: MutableMapping[str, str] = os.environ,
    modules: MutableMapping[str, object] = sys.modules,  # type: ignore[assignment]
) -> list[str]:
    """Drop this package's modules if its files changed since the last check, or on the first check, when a process may
    have started before this guard existed. Returns the dropped names."""
    stamp = code_stamp(folder)
    if environ.get(STAMP_KEY) == stamp:
        return []
    environ[STAMP_KEY] = stamp
    dropped = [name for name in list(modules) if name == PACKAGE or name.startswith(f"{PACKAGE}.")]
    for name in dropped:
        modules.pop(name, None)
    return dropped
