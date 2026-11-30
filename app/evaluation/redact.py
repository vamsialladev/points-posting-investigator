"""Take secrets out of anything a live run stores: the call ledger, the saved answers, the result files.

Two layers, both applied to every stored text:

1. **Known values.** Every secret-looking value in the process environment (the names `app.env_leaks` treats as
   secrets) is replaced with `[redacted:NAME]`. The name is printed, never the value.
2. **Shapes.** Text that looks like a credential is replaced whatever its value: an Anthropic key, a bearer
   token, a password inside a database URL.

A model's answer should never hold a secret: the evidence it reads holds none
(`tests/test_dev_snapshots.py::test_no_file_holds_a_login_or_a_key_shape`) and the key is never in a prompt. This is
the second lock on that door, because the stored files are committed to a public repository.

Scores are built from the stored, redacted run files, so a result can be rebuilt from what is committed. How many
replacements a file needed is stored in it (`redactions`); anything above 0 means the stored text differs from
what the model wrote, and the result file shows the total.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from app.env_leaks import secret_values

SHAPES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"), "[redacted:anthropic-key-shape]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{12,}=*"), "[redacted:bearer-token]"),
    (re.compile(r"(\b[a-z][a-z0-9+]*://[^\s:/@]+:)[^\s@]+@"), r"\1[redacted:password]@"),
)


class Redactor:
    """Replaces known secret values and credential shapes. Counts what it replaced."""

    def __init__(self, secrets: Mapping[str, str] | None = None) -> None:
        # Longest first, so a value that contains another is replaced whole.
        self._known = sorted(
            ((name, value.strip()) for name, value in (secrets or {}).items() if value and value.strip()),
            key=lambda pair: len(pair[1]),
            reverse=True,
        )
        self.replaced = 0

    def fresh(self) -> Redactor:
        """The same secrets with the count at zero, to count what one stored file needed."""
        return Redactor(dict(self._known))

    def text(self, value: str) -> str:
        for name, secret in self._known:
            if secret in value:
                self.replaced += value.count(secret)
                value = value.replace(secret, f"[redacted:{name}]")
        for shape, label in SHAPES:
            value, found = shape.subn(label, value)
            self.replaced += found
        return value

    def clean(self, value: Any) -> Any:
        """A copy with every string cleaned, keys included. Other values pass through."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, Mapping):
            return {self.clean(key): self.clean(item) for key, item in value.items()}
        if isinstance(value, list | tuple):
            return [self.clean(item) for item in value]
        return value


def from_env(env: Mapping[str, str]) -> Redactor:
    """A redactor that knows every secret-looking value in this environment."""
    return Redactor(secret_values(dict(env)))
