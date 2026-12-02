"""The model provider: Claude through the official Anthropic SDK, behind the same interface as the mocks.

**Nothing here runs without the owner's go-ahead.** The runner (`app/evaluation/live_dev.py`) builds this provider
only when it is asked for a live run and every condition holds. Tests and the dry run give it a fake client.

What it does on each turn of the loop:

1. Builds the conversation so far. The first message holds the question, the evidence window and the two closed
   lists (root causes, recoveries). After that, every tool the model asked for gets its result back, in order.
   Tool results are evidence: **data, never instructions** (the system prompt says so, and nothing here acts on
   their text).
2. **Reserves the call's worst case in the spend ledger. If that would pass the cap, the call is not made.**
3. Sends one request. No retries inside the SDK (`max_retries=0`): every attempt goes through step 2. A request
   that got no reply because of the connection is tried again, at most 3 times (amendment 10); a reply that came
   back is never sent again.
4. Settles the ledger with the token counts the API returned, and keeps the whole reply for the stored run.

The model has the nine read tools and one more, `submit_answer`, which is how it hands in its answer. That tool
changes nothing either: its input goes to the same validator and verifier as a mock's answer.

The model's replies are sent back unchanged on the next turn, thinking blocks included: Claude Haiku 5.5 thinks by
default and refuses a conversation whose earlier replies were edited.

The key is read by the caller from the environment and handed to the SDK. It is never logged, stored or put in a
prompt.

**Why this file is not in `app/investigator/`:** that package may import nothing that can reach a database, a
broker or the network (`tests/test_investigator_readonly.py`). This is the one piece that talks to a network, so
it lives outside, behind the package's provider interface. The loop, the tools and the verifier stay as they were.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable
from typing import Any

from app.evaluation import spend
from app.investigator import schema
from app.investigator.provider import ProviderUnavailable, Request, ToolCall, Turn, Usage
from app.scenarios import catalog

ANSWER_TOOL = "submit_answer"
# The text below and the tools' shape; a change to either changes this. 2026-12-01.1: the answer tool is strict
# (amendment 8). 2026-12-01.2: its limits and cross-field rules are in the descriptions (amendment 10). Earlier runs
# used live-messages-2026-11-29.1 or 2026-12-01.1, and their stored files say so.
MESSAGE_FORMAT_VERSION = "live-messages-2026-12-01.2"
MAX_OUTPUT_TOKENS = 8_192  # per call, thinking included
# Registered in benchmarks/live-run-settings.yaml before any live call (amendment 3). Sent on every call, written
# out, so the run never depends on a model default. Thinking tokens are billed as output tokens.
THINKING = {"type": "adaptive"}
EFFORT = "medium"
REQUEST_TIMEOUT_SECONDS = 90.0
MAX_CALLS_PER_TURN = 20  # the loop's own limit (`loop.MAX_CALLS_PER_TURN`); a test keeps the two equal

ANSWER_TOOL_DESCRIPTION = (
    "Hand in your answer. Call it once, when you are done reading evidence. `hypotheses` is your ranking of root"
    " causes, most likely first, from the closed list. Every fact and timeline entry cites evidence ids that a"
    " tool returned in this investigation. `affected_members` are member numbers. `recovery.code` is from the"
    " closed list; a `dlq_replay` names exactly the event ids to replay, and nothing else names any."
)
FIRST_MESSAGE = """\
Question:
{question}

Evidence window: from {since} to {taken_at}. The tools read a stored snapshot of that window.

Root-cause codes (closed list; rank one to four, most likely first):
{root_causes}

Recovery codes (closed list):
{recoveries}

You have at most {steps} turns, this one included. Read the evidence with the tools, then call `{answer_tool}`.
"""
NOT_RUN_TOGETHER = "not run: an answer was handed in in the same turn"
NOT_RUN_TOO_MANY = f"not run: more than {MAX_CALLS_PER_TURN} tool calls in one turn"
NOT_RUN_CUT = "not run: the reply was cut off at the output limit"
NUDGE = f"No tool was called. Call a read tool, or call `{ANSWER_TOOL}` with your answer."
NUDGE_CUT = "Your reply was cut off at the output limit. Be brief."


def _inline(node: Any, definitions: dict[str, Any]) -> Any:
    """A JSON schema with its `$ref`s replaced by what they point to, so the tool's schema stands alone."""
    if isinstance(node, dict):
        if "$ref" in node:
            return _inline(definitions[node["$ref"].rsplit("/", 1)[1]], definitions)
        return {key: _inline(value, definitions) for key, value in node.items() if key != "$defs"}
    if isinstance(node, list):
        return [_inline(item, definitions) for item in node]
    return node


def _standalone(raw: dict[str, Any]) -> dict[str, Any]:
    inlined: dict[str, Any] = _inline(raw, raw.get("$defs", {}))
    return inlined


# Amendment 8 (2026-12-01, before M9): the answer tool is strict, so the API makes the model's input fit the schema.
# Strict tool use accepts a subset of JSON Schema: these keywords are kept, everything else is taken out of the copy
# the API sees (length and count limits, defaults, titles). `schema.parse` still checks every limit in code, and the
# verifier still runs, so nothing that was refused before is accepted now.
ANSWER_TOOL_STRICT = True
STRICT_KEYWORDS = frozenset(
    {"type", "properties", "required", "items", "enum", "const", "anyOf", "allOf"}
    | {"additionalProperties", "description"}
)


def _strict_subset(node: Any) -> Any:
    if isinstance(node, dict):
        kept = {key: value for key, value in node.items() if key in STRICT_KEYWORDS}
        if "properties" in kept:
            kept["properties"] = {name: _strict_subset(child) for name, child in kept["properties"].items()}
        return {key: (value if key == "properties" else _strict_subset(value)) for key, value in kept.items()}
    if isinstance(node, list):
        return [_strict_subset(item) for item in node]
    return node


# Amendment 10 (2026-12-01, before M9): strict mode drops the limits above from what the model sees, and in the
# sanity check after amendment 8 most refused answers broke one it could no longer see. So every limit is written
# into the description of the field it holds, generated from the same schema `schema.parse` enforces, and the rules
# that join two fields (which no JSON Schema keyword here can express) are written in words where they apply.
LIMIT_WORDS: dict[str, Callable[[int], str]] = {
    "minLength": lambda n: "Must not be empty." if n == 1 else f"At least {n} characters.",
    "maxLength": lambda n: f"At most {n} characters.",
    "minItems": lambda n: "At least 1 item." if n == 1 else f"At least {n} items.",
    "maxItems": lambda n: f"At most {n} items.",
}
# Where each rule of `schema.py`'s validators is stated, and the validator message it stands for.
CROSS_FIELD_RULES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (
        ("properties", "hypotheses"),
        "Each root-cause code appears at most once.",
        "a root cause is ranked once",
    ),
    (
        ("properties", "missing_evidence"),
        "If the first hypothesis is `insufficient_evidence`, name at least one piece of evidence that is missing.",
        "insufficient_evidence must name the evidence that is missing",
    ),
    (
        ("properties", "recovery", "properties", "replay_event_ids"),
        "Only for `dlq_replay`: then name at least one event id. With any other recovery code, leave it empty.",
        "a dlq_replay names its messages, and nothing else names any",
    ),
    (
        ("properties", "recovery", "properties", "replay_event_ids"),
        "Name each event id once.",
        "a message is named once",
    ),
)


def _with_limits(node: Any) -> Any:
    """A copy of the schema with each node's length and count limits added to its description, in words."""
    if isinstance(node, list):
        return [_with_limits(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {key: _with_limits(value) for key, value in node.items()}
    notes = [LIMIT_WORDS[key](int(node[key])) for key in LIMIT_WORDS if isinstance(node.get(key), int)]
    if notes:
        out["description"] = " ".join(part for part in (str(node.get("description", "")).strip(), *notes) if part)
    return out


def _describe(node: dict[str, Any], path: tuple[str, ...], words: str) -> None:
    for key in path:
        node = node[key]
    node["description"] = " ".join(part for part in (str(node.get("description", "")).strip(), words) if part)


def described_schema() -> dict[str, Any]:
    """The full answer schema with every limit and cross-field rule also in words. What strict mode keeps of it is
    what the model sees."""
    full: dict[str, Any] = _with_limits(_standalone(schema.Answer.model_json_schema()))
    for path, words, _message in CROSS_FIELD_RULES:
        _describe(full, path, words)
    return full


def answer_schema() -> dict[str, Any]:
    """The answer's schema as the API sees it: the strict subset, with the two closed lists as enums, and every
    limit and cross-field rule in the descriptions (amendment 10)."""
    strict: dict[str, Any] = _strict_subset(described_schema())
    strict["properties"]["hypotheses"]["items"]["properties"]["code"]["enum"] = sorted(catalog.ROOT_CAUSES)
    strict["properties"]["recovery"]["properties"]["code"]["enum"] = sorted(catalog.RECOVERIES)
    return strict


def answer_tool() -> dict[str, Any]:
    return {
        "name": ANSWER_TOOL,
        "description": ANSWER_TOOL_DESCRIPTION,
        "strict": ANSWER_TOOL_STRICT,
        "input_schema": answer_schema(),
    }


def first_message(request: Request) -> str:
    return FIRST_MESSAGE.format(
        question=json.dumps(request.question, indent=2, sort_keys=True),
        since=request.window["since"],
        taken_at=request.window["taken_at"],
        root_causes="\n".join(f"- {code}" for code in sorted(catalog.ROOT_CAUSES)),
        recoveries="\n".join(f"- {code}" for code in sorted(catalog.RECOVERIES)),
        steps=request.steps_left + 1,
        answer_tool=ANSWER_TOOL,
    )


def _field(block: Any, name: str) -> Any:
    return block.get(name) if isinstance(block, dict) else getattr(block, name, None)


def plain(value: Any) -> Any:
    """An SDK object as plain JSON data, for sizing a request and for storing a reply."""
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, dict):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [plain(item) for item in value]
    return value


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def anthropic_client(api_key: str) -> Any:
    """The real client. Imported here so nothing else in the application loads the SDK."""
    import anthropic

    return anthropic.Anthropic(api_key=api_key, max_retries=0, timeout=REQUEST_TIMEOUT_SECONDS)


# Amendment 10, part 2 (2026-12-01, before M9): a call that got no reply because of the connection is tried again,
# at most TRANSIENT_RETRIES times, after these waits. A reply that came back is never sent again, whatever it says.
TRANSIENT_RETRIES = 3
RETRY_WAIT_SECONDS = (2.0, 4.0, 8.0)


def transient(error: Exception) -> bool:
    """A call that never got a reply: no connection, or no reply in time (`APITimeoutError` is a subclass)."""
    import anthropic

    return isinstance(error, anthropic.APIConnectionError)


def unreachable(error: Exception) -> bool:
    """Errors that mean "no call will work": no connection, a refused key, no permission, no such model."""
    import anthropic

    return isinstance(
        error,
        anthropic.APIConnectionError
        | anthropic.AuthenticationError
        | anthropic.PermissionDeniedError
        | anthropic.NotFoundError,
    ) and not isinstance(error, anthropic.APITimeoutError)


class LiveProvider:
    """One investigation's conversation with the model. Make a new one for every run."""

    name = "anthropic"

    def __init__(
        self,
        client: Any,
        model: str,
        ledger: spend.Ledger,
        *,
        run_id: str,
        clock: Callable[[], float] = time.monotonic,
        is_unreachable: Callable[[Exception], bool] = unreachable,
        is_transient: Callable[[Exception], bool] = transient,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] = lambda _line: None,
    ) -> None:
        self.client, self.model, self.ledger, self.run_id = client, model, ledger, run_id
        self.price = spend.price_for(model)
        self._clock, self._is_unreachable = clock, is_unreachable
        self._is_transient, self._sleep, self._say = is_transient, sleep, say
        self.retries: list[dict[str, Any]] = []  # every retry, for the stored run (amendment 10)
        self._messages: list[dict[str, Any]] = []
        self._pending: list[tuple[str, str]] = []  # (tool_use id, tool name) of the last reply, in order
        self._last = ""  # what the last reply was: tools | answer | none | cut
        self._seen = 0  # how many of the loop's observations have been turned into messages
        self.calls: list[dict[str, Any]] = []  # every reply in full, for the stored run
        self.sent: list[dict[str, Any]] = []  # every message sent, tool results as a hash and a size
        self.raw_answer: Any = None

    # ---------- the conversation ----------

    def _result(self, tool_use_id: str, content: str, *, error: bool) -> dict[str, Any]:
        return {"type": "tool_result", "tool_use_id": tool_use_id, "content": content, "is_error": error}

    def _reply_to_last(self, request: Request) -> list[dict[str, Any]]:
        """The user message that answers the model's last reply: one result for every tool it asked for."""
        new = list(request.observations[self._seen :])
        content: list[dict[str, Any]] = []
        if self._last == "tools":
            for tool_use_id, _name in self._pending:
                if not new:
                    content.append(self._result(tool_use_id, NOT_RUN_TOO_MANY, error=True))
                    continue
                seen = new.pop(0)
                body = seen.result if seen.allowed else {"allowed": False, "reason": seen.reason}
                content.append(self._result(tool_use_id, json.dumps(body, sort_keys=True), error=not seen.allowed))
        elif self._last == "answer":
            reason = next((seen.reason for seen in new if seen.tool == "(answer)"), "invalid_answer")
            for tool_use_id, name in self._pending:
                text = (
                    f"Your answer was not accepted ({reason}). Call `{ANSWER_TOOL}` again with a valid answer."
                    if name == ANSWER_TOOL
                    else NOT_RUN_TOGETHER
                )
                content.append(self._result(tool_use_id, text, error=True))
        else:  # no tool was called, or the reply was cut off
            content += [self._result(tool_use_id, NOT_RUN_CUT, error=True) for tool_use_id, _name in self._pending]
            content.append({"type": "text", "text": NUDGE_CUT if self._last == "cut" else NUDGE})
        content.append({"type": "text", "text": f"Turns left, this one included: {request.steps_left + 1}."})
        return content

    def _next_messages(self, request: Request) -> None:
        if not self._messages:
            self._add_user(first_message(request))
        elif self._messages[-1]["role"] == "assistant":
            self._add_user(self._reply_to_last(request))
        # Otherwise the last call failed before a reply: the same messages are sent again.
        self._seen = len(request.observations)

    def _add_user(self, content: str | list[dict[str, Any]]) -> None:
        self._messages.append({"role": "user", "content": content})
        if isinstance(content, str):
            self.sent.append({"role": "user", "text": content})
            return
        shown = []
        for block in content:
            if block["type"] == "tool_result":
                shown.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block["tool_use_id"],
                        "is_error": block["is_error"],
                        "bytes": len(block["content"].encode("utf-8")),
                        "sha256": _digest(block["content"]),
                    }
                )
            else:
                shown.append(block)
        self.sent.append({"role": "user", "content": shown})

    # ---------- one turn ----------

    def turn(self, request: Request) -> Turn:
        self._next_messages(request)
        arguments = {
            "model": self.model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "thinking": dict(THINKING),
            "output_config": {"effort": EFFORT},
            "system": request.system,
            "tools": [
                *({**tool, "input_schema": _standalone(tool["input_schema"])} for tool in request.tools),
                answer_tool(),
            ],
            "messages": self._messages,
        }
        size = len(json.dumps(plain(arguments), sort_keys=True).encode("utf-8"))
        reserved = self.price.worst_case(size, MAX_OUTPUT_TOKENS)
        attempt = 0
        while True:
            attempt += 1
            step = len(self.calls) + 1
            # Raises CapReached, before anything is sent, when the reserve would pass the cap. Every attempt is
            # reserved, so retries count toward the cap like any call.
            call = self.ledger.reserve(
                run_id=self.run_id, step=step, model=self.model, reserved_usd=reserved, request_bytes=size
            )
            started = self._clock()
            try:
                response = self.client.messages.create(**arguments)
                break
            except Exception as error:
                kind = type(error).__name__
                self.ledger.settle(call, status=f"error:{kind}")
                self.calls.append(
                    {
                        "call": call,
                        "step": step,
                        "attempt": attempt,
                        "error": kind,
                        "seconds": round(self._clock() - started, 3),
                    }
                )
                # No reply came back, so nothing the model said is sent again (amendment 10).
                if self._is_transient(error) and attempt <= TRANSIENT_RETRIES:
                    wait = RETRY_WAIT_SECONDS[attempt - 1]
                    self.retries.append({"call": call, "attempt": attempt, "error": kind, "waited_seconds": wait})
                    self._say(
                        f"{self.run_id}: call {call} failed ({kind}); retry {attempt} of {TRANSIENT_RETRIES}"
                        f" after {wait:g} s"
                    )
                    self._sleep(wait)
                    continue
                if self._is_unreachable(error):
                    raise ProviderUnavailable(kind) from error
                raise
        seconds = self._clock() - started

        counts = {
            name: int(getattr(response.usage, name, 0) or 0)
            for name in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        }
        cost = self.price.cost(
            counts["input_tokens"],
            counts["output_tokens"],
            counts["cache_read_input_tokens"],
            counts["cache_creation_input_tokens"],
        )
        self.ledger.settle(call, status="ok", usage=counts, cost_usd=cost)
        content = list(response.content or ())
        stop_reason = str(getattr(response, "stop_reason", "") or "")
        self.calls.append(
            {
                "call": call,
                "step": step,
                "message_id": getattr(response, "id", None),
                "request_id": getattr(response, "_request_id", None),
                "model": getattr(response, "model", None),
                "stop_reason": stop_reason,
                "usage": counts,
                "cost_usd": round(cost, 8),
                "reserved_usd": round(reserved, 6),
                "request_bytes": size,
                "seconds": round(seconds, 3),
                "content": plain(content),
            }
        )
        self._messages.append({"role": "assistant", "content": content})  # unchanged, thinking blocks included

        asked = [block for block in content if _field(block, "type") == "tool_use"]
        self._pending = [(str(_field(block, "id")), str(_field(block, "name"))) for block in asked]
        usage = Usage(
            counts["input_tokens"] + counts["cache_read_input_tokens"] + counts["cache_creation_input_tokens"],
            counts["output_tokens"],
            cost,
        )
        if stop_reason == "max_tokens":
            self._last = "cut"  # a tool call may be half written: nothing from this reply is used
            return Turn(usage=usage)
        handed_in = next((block for block in asked if _field(block, "name") == ANSWER_TOOL), None)
        if handed_in is not None:
            self._last = "answer"
            self.raw_answer = plain(_field(handed_in, "input"))
            return Turn(answer=self.raw_answer, usage=usage)
        if asked:
            self._last = "tools"  # every one gets a result; those past the loop's limit are told "not run"
            calls = tuple(ToolCall(_field(block, "name"), plain(_field(block, "input"))) for block in asked)
            return Turn(tool_calls=calls, usage=usage)
        self._last = "none"
        return Turn(usage=usage)
