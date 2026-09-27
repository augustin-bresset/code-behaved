"""Optional trace layers: what a traced test run records beyond the
caller -> callee counts of the cgr trace.

Each layer is independent and off by default. The collector feeds it events,
per test, and it writes its own sidecar file (``<trace>.<layer>.json``), so
the trace itself stays in the cgr format:

lines       the lines and the branch arcs each test executes, per function
exceptions  exceptions raised, handled, or propagated out of each function
values      the shape of what functions return (type, None, sign, emptiness)
context     calling contexts: the last project functions on the call path
order       the order in which a test starts project functions

A sidecar names functions once, in a ``codes`` table of
``[path, qualname, first line]``, and refers to them by index.

STDLIB ONLY: runs inside the traced interpreter (3.12+ for the collector; the
legacy tracer has its own copy of ``summarize``).
"""

from __future__ import annotations

import bisect
import json
from pathlib import Path
from types import CodeType

LAYERS = ("lines", "exceptions", "values", "context", "order")
ROOT = 0  # the empty context: parent of the one-function contexts
CONTEXT_DEPTH = 3  # functions per calling context (the callee and its callers)
ORDER_LIMIT = 10_000  # events kept per test; the total is always counted
RAISED, HANDLED, UNWOUND = 0, 1, 2

_SIZED = (str, bytes, bytearray, list, tuple, dict, set, frozenset)


def summarize(value: object) -> str:
    """What a value looks like, cheaply and without running its code: its type
    and, for builtins, sign or emptiness (``int:neg``, ``list:empty``...)."""
    if value is None:
        return "None"
    kind = type(value)
    if kind is bool:
        return "bool:true" if value else "bool:false"
    if kind is int or kind is float:
        if value != value:
            return "float:nan"
        return kind.__name__ + (":neg" if value < 0 else ":zero" if value == 0 else ":pos")
    if kind in _SIZED:
        n = len(value)  # type: ignore[arg-type]
        size = "empty" if n == 0 else "one" if n == 1 else "few" if n < 10 else "many"
        return f"{kind.__name__}:{size}"
    return "type:" + kind.__qualname__


def layer_path(trace: Path, layer: str) -> Path:
    return trace.with_suffix(f".{layer}.json")


class CodeTable:
    """Code objects numbered in order of first use (and kept alive, so their
    ids stay unique while we hold them)."""

    def __init__(self) -> None:
        self.index: dict[int, int] = {}
        self.codes: list[CodeType] = []

    def __call__(self, code: CodeType) -> int:
        i = self.index.get(id(code))
        if i is None:
            i = self.index[id(code)] = len(self.codes)
            self.codes.append(code)
        return i

    def points(self) -> list[list]:
        return [
            [c.co_filename, getattr(c, "co_qualname", c.co_name), c.co_firstlineno]
            for c in self.codes
        ]


def _named(data: dict[int, dict], workloads: list[str]) -> dict[str, dict]:
    return {workloads[w]: v for w, v in data.items()}


class Lines:
    """Lines per test, and branch arcs as (line, line) pairs."""

    def __init__(self) -> None:
        self.lines: dict[int, dict[int, set[int]]] = {}
        self.branches: dict[int, dict[int, dict[int, set[int]]]] = {}  # w -> code -> src -> dsts

    def line(self, w: int, code: int, line: int) -> None:
        self.lines.setdefault(w, {}).setdefault(code, set()).add(line)

    def branch(self, w: int, code: int, src: int, dst: int) -> int:
        """Record a branch taken; returns how many ways this one went so far."""
        seen = self.branches.setdefault(w, {}).setdefault(code, {}).setdefault(src, set())
        seen.add(dst)
        return len(seen)

    def dump(self, workloads: list[str], table: CodeTable) -> dict:
        arcs: dict[int, dict[int, list[list[int]]]] = {}
        for w, codes in self.branches.items():
            for ci, jumps in codes.items():
                line_at = _line_finder(table.codes[ci])
                pairs = {
                    (line_at(src), line_at(dst)) for src, dsts in jumps.items() for dst in dsts
                }
                arcs.setdefault(w, {})[ci] = sorted([a, b] for a, b in pairs if a and b)
        return {
            "lines": _named(
                {w: {ci: sorted(ls) for ci, ls in c.items()} for w, c in self.lines.items()},
                workloads,
            ),
            "arcs": _named(arcs, workloads),
        }


def _line_finder(code: CodeType):
    spans = sorted((start, end, line) for start, end, line in code.co_lines() if line)
    starts = [s for s, _, _ in spans]

    def line_at(offset: int) -> int | None:
        i = bisect.bisect_right(starts, offset) - 1
        if i >= 0 and spans[i][0] <= offset < spans[i][1]:
            return spans[i][2]
        return None

    return line_at


class Exceptions:
    """Per test, function and exception type: [raised, handled, unwound]."""

    def __init__(self) -> None:
        self.seen: dict[int, dict[int, dict[str, list[int]]]] = {}

    def add(self, w: int, code: int, exc: BaseException, how: int) -> None:
        name = type(exc).__qualname__
        counts = self.seen.setdefault(w, {}).setdefault(code, {}).setdefault(name, [0, 0, 0])
        counts[how] += 1

    def dump(self, workloads: list[str], table: CodeTable) -> dict:
        return {"exceptions": _named(self.seen, workloads)}


class Values:
    """Per test and function: how many returns of each shape (``summarize``)."""

    def __init__(self) -> None:
        self.seen: dict[int, dict[int, dict[str, int]]] = {}

    def add(self, w: int, code: int, value: object) -> None:
        shapes = self.seen.setdefault(w, {}).setdefault(code, {})
        shape = summarize(value)
        shapes[shape] = shapes.get(shape, 0) + 1

    def dump(self, workloads: list[str], table: CodeTable) -> dict:
        return {"values": _named(self.seen, workloads)}


class Context:
    """Calling contexts as call strings of the last ``depth`` project
    functions (k-limited, as in k-CFA): unlike paths from the test, they recur
    across tests, so a failing test's contexts can be set against the passing
    ones', and their number stays bounded (a full path tree of one sympy
    instance had 416k contexts). Direct recursion stays in its context.

    Contexts are interned and dumped as a trie of (parent, function), the
    parent being the context minus its last function. The live frames'
    contexts are kept by frame id (with their code, as ids are reused once a
    frame is gone)."""

    def __init__(self, depth: int = CONTEXT_DEPTH) -> None:
        self.limit = depth
        self.paths: list[tuple[int, ...]] = [()]
        self.contexts: list[tuple[int, int]] = [(ROOT, -1)]  # 0 is the empty context
        self.ids: dict[tuple[int, ...], int] = {(): ROOT}
        self.frames: dict[int, tuple[CodeType, int]] = {}
        self.counts: dict[int, dict[int, int]] = {}

    def intern(self, path: tuple[int, ...]) -> int:
        ctx = self.ids.get(path)
        if ctx is None:
            parent = self.intern(path[:-1])
            ctx = self.ids[path] = len(self.paths)
            self.paths.append(path)
            self.contexts.append((parent, path[-1]))
        return ctx

    def start(self, w: int, frame, code: CodeType, caller, table: CodeTable) -> None:
        ci = table(code)
        parent: tuple[int, ...] = ()
        if caller is not None:
            entry = self.frames.get(id(caller))
            if entry is not None and entry[0] is caller.f_code:
                parent = self.paths[entry[1]]
            else:  # started before tracing, or a module body
                parent = (table(caller.f_code),)
        path = parent if parent and parent[-1] == ci else (*parent, ci)[-self.limit :]
        ctx = self.intern(path)
        self.frames[id(frame)] = (code, ctx)
        if w >= 0:
            counts = self.counts.setdefault(w, {})
            counts[ctx] = counts.get(ctx, 0) + 1

    def end(self, frame) -> None:
        self.frames.pop(id(frame), None)

    def dump(self, workloads: list[str], table: CodeTable) -> dict:
        return {
            "contexts": [list(c) for c in self.contexts],
            "counts": _named(self.counts, workloads),
        }


class Order:
    """Per test, the project functions in the order they start, as
    [function, times in a row] runs, up to ``limit`` runs."""

    def __init__(self, limit: int = ORDER_LIMIT) -> None:
        self.limit = limit
        self.runs: dict[int, list[list[int]]] = {}
        self.total: dict[int, int] = {}

    def start(self, w: int, code: int) -> None:
        self.total[w] = self.total.get(w, 0) + 1
        runs = self.runs.setdefault(w, [])
        if runs and runs[-1][0] == code:
            runs[-1][1] += 1
        elif len(runs) < self.limit:
            runs.append([code, 1])

    def dump(self, workloads: list[str], table: CodeTable) -> dict:
        return {
            "sequences": {
                workloads[w]: {
                    "runs": runs,
                    "total": self.total[w],
                    "truncated": sum(n for _, n in runs) < self.total[w],
                }
                for w, runs in self.runs.items()
            }
        }


def write_layers(trace: Path, layers: dict, workloads: list[str], table: CodeTable) -> None:
    """One sidecar per layer; the code table is dumped after the layers (whose
    dumps may still resolve lines through it)."""
    dumps = {name: layer.dump(workloads, table) for name, layer in layers.items()}
    points = table.points()
    for name, data in dumps.items():
        layer_path(trace, name).write_text(json.dumps({"codes": points, **data}))


def read_layer(trace: Path, layer: str) -> dict | None:
    path = layer_path(trace, layer)
    return json.loads(path.read_text()) if path.exists() else None
