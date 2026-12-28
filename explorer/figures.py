"""Every number the Explorer shows, read from the published held-out report. Standard library only.

The Explorer reads these public files and nothing else:
- `benchmarks/results/heldout/m9-heldout-report.md`, written by `python -m app.evaluation.heldout --publish`;
- `benchmarks/results/heldout/READ-FIRST.md`, the hand-written reading of that report;
- `realruns/results/report.md` and `realruns/results/afterwards.md`, the later run with a larger model, both generated;
- `docs/failure-catalog.md` (scenario names) and `docs/continuity.md` (the per-1,000 unit).

Each `Figure` keeps the exact text it was read from (`raw`), the file and the 1-based line, so the page can show a
source for every number and `tests/test_explorer_trace.py` can check each one against its line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = "benchmarks/results/heldout/m9-heldout-report.md"
READ_FIRST = "benchmarks/results/heldout/READ-FIRST.md"
CATALOG = "docs/failure-catalog.md"
CONTINUITY = "docs/continuity.md"
LARGER = "realruns/results/report.md"
AFTERWARDS = "realruns/results/afterwards.md"
SOURCES = (REPORT, READ_FIRST, LARGER, AFTERWARDS, CATALOG, CONTINUITY)

NUMBER = re.compile(r"(?<![\w.\-/`])\d[\d,]*(?:\.\d+)?(?![\w\-`])")
RATE = re.compile(r"^\**(\d+)/(\d+)\**(?: \((\d+)%; Wilson (\d+)% (\d+) to (\d+)%\))?")


@dataclass(frozen=True)
class Figure:
    """One number: its value, the text it was read from, and where."""

    value: float
    raw: str
    source: str
    line: int
    where: str
    kind: str = "measured"  # measured | derived | projection | assumption


@dataclass(frozen=True)
class Cell:
    """A table cell or a sentence, quoted as written."""

    text: str
    source: str
    line: int
    where: str


@cache
def lines(rel: str) -> tuple[str, ...]:
    return tuple((ROOT / rel).read_text(encoding="utf-8").splitlines())


def _cells(row: str) -> list[str]:
    return [c.strip() for c in row.strip().strip("|").split("|")]


@cache
def tables(rel: str) -> dict[str, tuple[tuple[int, tuple[tuple[str, str], ...]], ...]]:
    """Each heading's table rows, as (line number, ((column, cell), ...)). Separator rows are skipped."""
    out: dict[str, list[tuple[int, tuple[tuple[str, str], ...]]]] = {}
    heading, header = "", None
    for number, raw in enumerate(lines(rel), start=1):
        if raw.startswith("#"):
            heading, header = raw.lstrip("#").strip(), None
            continue
        if not raw.startswith("|"):
            header = None
            continue
        cells = _cells(raw)
        if header is None:
            header = cells
            out.setdefault(heading, [])
            continue
        if not "".join(cells).strip("-: "):
            continue
        out[heading].append((number, tuple(zip(header, cells, strict=True))))
    return {k: tuple(v) for k, v in out.items()}


def heading(rel: str, prefix: str) -> str:
    found = [h for h in tables(rel) if h.startswith(prefix)]
    if len(found) != 1:
        raise KeyError(f"{rel}: {len(found)} tables under a heading starting {prefix!r}")
    return found[0]


def cell(rel: str, prefix: str, row: str, column: str) -> Cell:
    head = heading(rel, prefix)
    for number, pairs in tables(rel)[head]:
        if pairs[0][1] == row:
            value = dict(pairs)[column]
            return Cell(value, rel, number, f"{head} › {row} › {column}")
    raise KeyError(f"{rel}: no row {row!r} under {head!r}")


def rows(rel: str, prefix: str) -> list[tuple[int, dict[str, str]]]:
    return [(number, dict(pairs)) for number, pairs in tables(rel)[heading(rel, prefix)]]


def sentence(rel: str, section: str, starts: str) -> Cell:
    """The one line under a `#`/`##` heading starting `section` whose text starts with `starts`."""
    current, found = "", []
    for number, raw in enumerate(lines(rel), start=1):
        if raw.startswith("#"):
            current = raw.lstrip("#").strip()
        elif current.startswith(section) and raw.lstrip("- ").startswith(starts):
            found.append(Cell(raw.lstrip("- ").strip(), rel, number, f"{current} › “{starts}…”"))
    if len(found) != 1:
        raise KeyError(f"{rel}: {len(found)} lines under {section!r} starting {starts!r}")
    return found[0]


def figure(c: Cell, raw: str, label: str = "") -> Figure:
    return Figure(float(raw.replace(",", "")), raw, c.source, c.line, f"{c.where}{f' ({label})' if label else ''}")


def numbers(c: Cell) -> tuple[Figure, ...]:
    """Every number in a quoted cell or sentence: the page may show the text as written."""
    return tuple(figure(c, raw) for raw in NUMBER.findall(c.text))


def first(c: Cell, pattern: str) -> Figure:
    """The first group of `pattern` in the cell, as a figure."""
    m = re.search(pattern, c.text)
    if not m:
        raise KeyError(f"{c.where}: no match for {pattern!r} in {c.text!r}")
    return figure(c, m[1])


@dataclass(frozen=True)
class Rate:
    hits: Figure
    total: Figure
    pct: Figure | None
    low: Figure | None
    high: Figure | None
    level: Figure | None


def rate(c: Cell) -> Rate:
    """`46/69 (67%; Wilson 95% 55 to 77%)`, or a bare `0/3`, read into its parts."""
    m = RATE.match(c.text)
    if not m:
        raise KeyError(f"{c.where}: not a rate: {c.text!r}")
    opt = [figure(c, m[i]) if m[i] else None for i in (3, 4, 5, 6)]
    return Rate(figure(c, m[1], "count"), figure(c, m[2], "of"), opt[0], opt[2], opt[3], opt[1])


@cache
def scenario_names() -> dict[str, Cell]:
    """S01 to S18 with the catalog's own titles (`### S01: Invalid event schema`)."""
    out = {}
    for number, raw in enumerate(lines(CATALOG), start=1):
        m = re.match(r"^### (S\d\d): (.+)$", raw)
        if m:
            out[m[1]] = Cell(m[2], CATALOG, number, f"### {m[1]}")
    return out


def per_thousand() -> Figure:
    """The portfolio's cost unit for this stage, stated in the continuity review."""
    c = sentence(CONTINUITY, "5.", "**Cost:**")
    m = re.search(r"\*\*per (1,000) investigated incidents\*\*", c.text)
    if not m:
        raise KeyError("the per-1,000 unit moved")
    return Figure(1000, m[1], c.source, c.line, f"{c.where} (the unit)", "assumption")
