"""What the loop reports about itself while it runs: three kinds of operation, each started and ended.

- `invoke_agent`: the whole run.
- `chat`: one provider turn.
- `execute_tool`: one tool request, allowed or denied.

The loop only reports. Turning the reports into OpenTelemetry spans is `app/telemetry/genai.py`, outside this
package, so that the investigator still imports nothing that can reach a network (the exporter can).

Only names, counts and outcomes are reported: never a prompt, an argument value, a tool result or an answer. The
name of a tool that isn't registered is not reported either, because it is whatever a provider chose to send.
An observer that fails is ignored: telemetry never changes or stops a run.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

INVOKE_AGENT = "invoke_agent"
CHAT = "chat"
EXECUTE_TOOL = "execute_tool"
OPERATIONS = (INVOKE_AGENT, CHAT, EXECUTE_TOOL)
AGENT_NAME = "points-posting-investigator"
UNREGISTERED = "(unregistered)"


class Observer(Protocol):
    def start(self, operation: str, attributes: Mapping[str, Any]) -> Any:
        """An operation began. Whatever is returned is handed back to `end`."""

    def end(self, token: Any, attributes: Mapping[str, Any], error: str = "") -> None:
        """It finished. `error` is a short fixed code, or empty."""


class NoObserver:
    """The default: nothing is reported."""

    def start(self, operation: str, attributes: Mapping[str, Any]) -> Any:
        return None

    def end(self, token: Any, attributes: Mapping[str, Any], error: str = "") -> None:
        return None


class Quiet:
    """Wraps an observer so that a fault in it can't reach the loop."""

    def __init__(self, inner: Observer) -> None:
        self.inner = inner
        self.faults = 0

    def start(self, operation: str, attributes: Mapping[str, Any]) -> Any:
        try:
            return self.inner.start(operation, attributes)
        except Exception:
            self.faults += 1
            return None

    def end(self, token: Any, attributes: Mapping[str, Any], error: str = "") -> None:
        try:
            self.inner.end(token, attributes, error)
        except Exception:
            self.faults += 1
