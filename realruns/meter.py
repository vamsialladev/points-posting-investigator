"""The hard cap of a real model run, enforced under the SDK: every request the program sends passes through here.

Before a request leaves, the most it can cost is reserved in a file. If the cap could be passed, the request is not
sent and the run ends. After the answer, the reserve becomes the real cost, from the token counts in the answer. A
request without a clear answer is charged in full, because it may have been billed. So the cap holds across restarts,
threads and hidden retries, whatever the stage's own code does with its client.

The key is read by the SDK from the environment. This file only asks whether it is set, and never prints or saves it.
The same file is used by the runs of Stages 9, 10, 16 and 18. Money is in millionths of a dollar.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import httpx2  # the SDK's own HTTP library

# https://platform.claude.com/docs/en/about-claude/pricing: dollars per million tokens, which is millionths per token.
# (input, output) up to 100,000 prompt tokens, then (input, output) above it.
PRICES = {
    "claude-haiku-5-5": ((0.10, 0.50), (0.50, 2.50)),
    "claude-sonnet-5-6": ((2.00, 10.00), (2.00, 10.00)),
}
LONG_PROMPT = 100_000
PRICES_READ, PRICES_GOOD_FOR_DAYS = "2026-12-27", 14
CACHE_WRITE = 2.0  # the dearest way to bill an input token, next to the plain price
OVERHEAD = 2_000  # the API's own tool prompt (under 600 tokens) and message framing
HOST, PATH = "api.anthropic.com", "/v1/messages"
BUSY = (429, 529)  # refused at the door: nothing was billed
KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]+")


class Stop(BaseException):
    """The run may not start, or may not go on. Nothing more is sent.

    Not an `Exception`, on purpose: the SDK and the stages catch those and carry on with a fallback answer."""


def dollars(micro: float) -> str:
    return f"${micro / 1e6:.4f}"


def clean(text: str) -> str:
    """Nothing that looks like a key is ever printed or saved."""
    return KEY.sub("[key removed]", text)


def cost(model: str, plain: int, out: int, cache_read: int = 0, cache_write: int = 0) -> int:
    """What a request cost. Cached reads count at the full price and writes at the dearest: never too low."""
    prompt = plain + cache_read + cache_write
    into, per_out = PRICES[model][prompt > LONG_PROMPT]
    return math.ceil(round((plain + cache_read + cache_write * CACHE_WRITE) * into + out * per_out, 6))


def most(body: Mapping[str, Any], size: int) -> int:
    """The most a request can cost. A token is at least one byte, so there are never more tokens than bytes."""
    prompt = size + OVERHEAD
    if '"cache_control"' in json.dumps(body):
        return cost(body["model"], 0, body["max_tokens"], cache_write=prompt)
    return cost(body["model"], prompt, body["max_tokens"])


def refusals(env: Mapping[str, str], today: date) -> list[str]:
    """Why a real run may not start. Names only, never a value."""
    why = []
    if not env.get("ANTHROPIC_API_KEY"):
        why.append("ANTHROPIC_API_KEY is not set in this window")
    for name in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN"):
        if env.get(name):
            why.append(f"{name} is set, and this run uses only the key and the official address")
    if not 0 <= (today - date.fromisoformat(PRICES_READ)).days <= PRICES_GOOD_FOR_DAYS:
        why.append(f"the prices were read on {PRICES_READ}: read them again first")
    return why


class _Closing(sqlite3.Connection):
    def __exit__(self, *a: Any) -> None:
        super().__exit__(*a)
        self.close()


class Ledger:
    """What was reserved and spent, in one file, so a restart or a second window shares the cap."""

    def __init__(self, path: Path, cap: int) -> None:
        self.path, self.cap = path, cap
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, reserved INTEGER NOT NULL, spent INTEGER)"
            )

    def _open(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, isolation_level=None, timeout=60, factory=_Closing)

    @staticmethod
    def _used(db: sqlite3.Connection) -> int:
        return int(db.execute("SELECT COALESCE(SUM(COALESCE(spent, reserved)), 0) FROM calls").fetchone()[0])

    def used(self) -> int:
        with self._open() as db:
            return self._used(db)

    def calls(self) -> int:
        with self._open() as db:
            return int(db.execute("SELECT COUNT(*) FROM calls").fetchone()[0])

    def reserve(self, amount: int) -> str:
        name = uuid.uuid4().hex
        with self._open() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                used = self._used(db)
                if used + amount > self.cap:
                    raise Stop(
                        f"the next call could pass the cap of {dollars(self.cap)} "
                        f"({dollars(used)} used, it could cost {dollars(amount)}). It was not sent"
                    )
                db.execute("INSERT INTO calls (id, reserved) VALUES (?, ?)", (name, amount))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return name

    def settle(self, name: str, spent: int) -> None:
        with self._open() as db:
            db.execute("UPDATE calls SET spent = ? WHERE id = ? AND spent IS NULL", (spent, name))


class Meter(httpx2.BaseTransport):
    """The only way out. `inner` is the real connection, or a stand-in that never opens one."""

    def __init__(
        self, ledger: Ledger, inner: httpx2.BaseTransport, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        self.ledger, self.inner, self.sleep = ledger, inner, sleep
        self.stopped = ""
        self._lock, self._here = threading.Lock(), threading.local()

    @contextmanager
    def case(self) -> Iterator[list[dict[str, Any]]]:
        """Collects this thread's calls while one case is played."""
        self._here.calls = calls = []
        self._here.refused = False
        try:
            yield calls
        finally:
            self._here.calls = None

    def refused_here(self) -> bool:
        """Was a call of this thread's last case refused? Then the case isn't whole, whatever the stage made of it."""
        return bool(getattr(self._here, "refused", False))

    def _halt(self, why: str) -> Stop:
        self._here.refused = True
        with self._lock:
            self.stopped = self.stopped or why
        return Stop(self.stopped)

    def _note(self, model: str, spent: int, start: float, stop: str, tin: int = 0, tout: int = 0) -> None:
        calls = getattr(self._here, "calls", None)
        if calls is not None:
            calls.append(
                {
                    "model": model,
                    "cost_microusd": spent,
                    "latency_ms": round((time.perf_counter() - start) * 1000),
                    "stop": stop,
                    "tokens_in": tin,
                    "tokens_out": tout,
                }
            )

    def _allowed(self, request: httpx2.Request) -> dict[str, Any]:
        url = request.url
        if (request.method, url.scheme, url.host, url.path) != ("POST", "https", HOST, PATH):
            raise self._halt("a request to another address was refused")
        body = json.loads(request.content)
        if body.get("model") not in PRICES:
            raise self._halt("a request to a model without a price was refused")
        if body.get("stream") or body.get("speed") or body.get("inference_geo"):
            raise self._halt("a request with a setting this cap can't price was refused")
        if any(t.get("type", "custom") != "custom" for t in body.get("tools") or ()):
            raise self._halt("a request with a server tool was refused: it is billed apart from tokens")
        return body

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        if self.stopped:
            raise self._halt(self.stopped)
        request.read()
        body = self._allowed(request)
        model, top = body["model"], most(body, len(request.content))
        try:
            name = self.ledger.reserve(top)
        except Stop as e:
            raise self._halt(str(e)) from None
        for attempt in range(6):
            start = time.perf_counter()
            try:
                got = self.inner.handle_request(request)
                raw = got.read()
            except BaseException as e:
                self.ledger.settle(name, top)
                self._note(model, top, start, f"error {type(e).__name__}")
                raise
            code = got.status_code
            if code not in BUSY or attempt == 5:
                break
            self.sleep(_wait(got, attempt))
        if code == 200:
            self._paid(name, model, top, raw, start)
        elif code in BUSY or 400 <= code < 500:
            self.ledger.settle(name, 0)
            raise self._halt(f"the API answered {code}: {_reason(raw)}. Nothing was billed for this call")
        else:
            self.ledger.settle(name, top)
            self._note(model, top, start, f"error {code}")
        return httpx2.Response(
            code,
            headers={"content-type": "application/json", "request-id": got.headers.get("request-id", "none")},
            content=raw,
            request=request,
        )

    def _paid(self, name: str, model: str, top: int, raw: bytes, start: float) -> None:
        try:
            said = json.loads(raw)
            u = said["usage"]
            counts = [int(u["input_tokens"]), int(u["output_tokens"])]
            counts += [int(u.get("cache_read_input_tokens") or 0), int(u.get("cache_creation_input_tokens") or 0)]
            spent = cost(model, *counts)
        except (ValueError, KeyError, TypeError):
            self.ledger.settle(name, top)
            self._note(model, top, start, "error unreadable answer")
            return
        self.ledger.settle(name, spent)
        self._note(model, spent, start, str(said.get("stop_reason")), counts[0] + counts[2] + counts[3], counts[1])
        if spent > top:  # can't happen while a token is at least one byte. If it does, the cap isn't safe
            raise self._halt("a call cost more than was reserved for it")

    def close(self) -> None:
        self.inner.close()


def _wait(got: httpx2.Response, attempt: int) -> float:
    try:
        return min(60.0, max(1.0, float(got.headers.get("retry-after", ""))))
    except ValueError:
        return min(60.0, 2.0**attempt * 2)


def _reason(raw: bytes) -> str:
    try:
        error = json.loads(raw)["error"]
        return clean(f"{error['type']}: {error['message']}")[:300]
    except (ValueError, KeyError, TypeError):
        return "no reason given"


def client(meter: Meter, *, key: str | None = None, timeout: float = 90.0) -> Any:
    """The official SDK on this meter. No key is given for a real run: the SDK reads it from the environment.

    `trust_env=False`: with a proxy in the environment, the HTTP library would send around the meter."""
    import anthropic

    http = httpx2.Client(transport=meter, timeout=timeout, trust_env=False)
    if key is None:
        return anthropic.Anthropic(max_retries=0, http_client=http, timeout=timeout)
    return anthropic.Anthropic(api_key=key, max_retries=0, http_client=http, timeout=timeout)


def real(ledger: Ledger) -> Meter:
    return Meter(ledger, httpx2.HTTPTransport(limits=httpx2.Limits(max_connections=20)))


def pretend(ledger: Ledger, answer: Callable[[dict[str, Any]], tuple[list[dict[str, Any]], str]]) -> Meter:
    """A dry run: `answer` makes up the content and the stop reason. No connection is ever opened."""

    def reply(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        content, stop = answer(body)
        return httpx2.Response(
            200,
            json={
                "id": "msg_dry",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "content": content,
                "stop_reason": stop,
                "stop_sequence": None,
                "usage": {
                    "input_tokens": len(request.content) // 3,
                    "output_tokens": min(body["max_tokens"], 60 + len(json.dumps(content)) // 3),
                },
            },
        )

    return Meter(ledger, httpx2.MockTransport(reply))
