"""Trace layers stored against the static graph.

A layer sidecar (``tracing/layers.py``) names functions by frame; here they
become graph nodes, and every table refers to them through ``symbols``, a
stable integer handle per node id (a node name is stored once, and
re-indexing keeps the handles). The static graph also shapes the encoding:

lines       a bitmap over the function's lines, from its static first line
            (13 bytes for a 100-line function, whatever it executed)
arcs        (line, line) pairs as offsets from that same first line, int16
order       [symbol, times in a row] runs as uint32

``read_*`` give them back decoded, for queries and the benchmark.
"""

from __future__ import annotations

from array import array
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from ..store import Store
from ..tracing.layers import DEEP, LAYERS, ROOT, read_layer
from ..tracing.records import FramePoint

if TYPE_CHECKING:
    from .build import FrameMapper

# ---------------------------------------------------------------- encoding


def encode_lines(lines: Iterable[int], base: int) -> bytes:
    bits = bytearray()
    for line in lines:
        offset = line - base
        if offset < 0:
            raise ValueError(f"line {line} before the base line {base}")
        byte = offset >> 3
        if byte >= len(bits):
            bits.extend(b"\0" * (byte + 1 - len(bits)))
        bits[byte] |= 1 << (offset & 7)
    return bytes(bits)


def decode_lines(blob: bytes, base: int) -> list[int]:
    return [base + (i << 3) + b for i, byte in enumerate(blob) for b in range(8) if byte >> b & 1]


def encode_pairs(pairs: Iterable[tuple[int, int]], base: int) -> bytes:
    """Offsets from ``base`` as int16 (typecode ``h``), or int32 when one does
    not fit; the first byte says which."""
    flat = [x - base for pair in pairs for x in pair]
    code = "h" if all(-32768 <= x < 32768 for x in flat) else "i"
    return code.encode() + array(code, flat).tobytes()


def decode_pairs(blob: bytes, base: int) -> list[tuple[int, int]]:
    if not blob:
        return []
    values = array(chr(blob[0]))
    values.frombytes(blob[1:])
    return [(values[i] + base, values[i + 1] + base) for i in range(0, len(values), 2)]


def encode_runs(runs: Iterable[tuple[int, int]]) -> bytes:
    return array("I", [x for run in runs for x in run]).tobytes()


def decode_runs(blob: bytes) -> list[tuple[int, int]]:
    values = array("I")
    values.frombytes(blob)
    return [(values[i], values[i + 1]) for i in range(0, len(values), 2)]


# ------------------------------------------------------------------ ingest


@dataclass
class LayerReport:
    layers: tuple[str, ...] = ()
    rows: int = 0


class _Symbols:
    def __init__(self, store: Store) -> None:
        self.conn = store.conn
        self.ids = {r[1]: r[0] for r in self.conn.execute("SELECT id, node FROM symbols")}

    def __call__(self, node: str) -> int:
        sid = self.ids.get(node)
        if sid is None:
            cur = self.conn.execute("INSERT INTO symbols(node) VALUES (?)", (node,))
            sid = self.ids[node] = cur.lastrowid
        return sid


def ingest_layers(store: Store, trace: Path, resolve: FrameMapper) -> LayerReport:
    """Store every layer sidecar found next to ``trace`` (after its calls were
    ingested, which registered the tests)."""
    report = LayerReport()
    found = {layer: data for layer in LAYERS if (data := read_layer(trace, layer)) is not None}
    if not found:
        return report
    conn = store.conn
    starts = {
        r[0]: r[1]
        for r in conn.execute("SELECT id, line_start FROM nodes WHERE line_start IS NOT NULL")
    }
    with conn:
        symbols = _Symbols(store)
        tests: set[str] = set()
        for data in found.values():
            for key in ("lines", "exceptions", "values", "counts", "sequences"):
                tests.update(data.get(key, {}))
        conn.executemany("INSERT OR IGNORE INTO traces(name) VALUES (?)", [(t,) for t in tests])
        trace_ids = {r[1]: r[0] for r in conn.execute("SELECT id, name FROM traces")}
        for layer, data in found.items():
            nodes = [resolve(FramePoint(str(p), str(q), int(n))) for p, q, n in data["codes"]]
            rows = _ROWS[layer](data, nodes, trace_ids, symbols, starts, conn)
            report.rows += rows
        report.layers = tuple(found)
    return report


def _lines_rows(data, nodes, trace_ids, symbols, starts, conn) -> int:
    rows = []
    for test, per in data["lines"].items():
        arcs = data.get("arcs", {}).get(test, {})
        for code, lines in per.items():
            node = nodes[int(code)]
            if node is None or not lines:
                continue
            base = min(starts.get(node, lines[0]), *lines)
            pairs = [tuple(p) for p in arcs.get(code, [])]
            if pairs:
                base = min(base, *(x for p in pairs for x in p))
            rows.append(
                (
                    trace_ids[test],
                    symbols(node),
                    base,
                    encode_lines(lines, base),
                    encode_pairs(pairs, base) if pairs else None,
                )
            )
    conn.executemany("INSERT OR REPLACE INTO trace_lines VALUES (?,?,?,?,?)", rows)
    return len(rows)


def _exception_rows(data, nodes, trace_ids, symbols, starts, conn) -> int:
    rows = [
        (trace_ids[test], symbols(nodes[int(code)]), name, *counts)
        for test, per in data["exceptions"].items()
        for code, by_type in per.items()
        if nodes[int(code)] is not None
        for name, counts in by_type.items()
    ]
    conn.executemany(
        "INSERT INTO trace_exceptions VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(trace_id, symbol, exception) DO UPDATE SET "
        "raised = raised + excluded.raised, handled = handled + excluded.handled, "
        "unwound = unwound + excluded.unwound",
        rows,
    )
    return len(rows)


def _value_rows(data, nodes, trace_ids, symbols, starts, conn) -> int:
    rows = [
        (trace_ids[test], symbols(nodes[int(code)]), shape, n)
        for test, per in data["values"].items()
        for code, shapes in per.items()
        if nodes[int(code)] is not None
        for shape, n in shapes.items()
    ]
    conn.executemany(
        "INSERT INTO trace_values VALUES (?,?,?,?) ON CONFLICT(trace_id, symbol, shape) "
        "DO UPDATE SET count = count + excluded.count",
        rows,
    )
    return len(rows)


def _context_rows(data, nodes, trace_ids, symbols, starts, conn) -> int:
    """The sidecar's tree, re-interned in the store's: a context's parent is
    always interned before it. Contexts through unmapped frames are dropped."""
    known = {(r[1], r[2]): r[0] for r in conn.execute("SELECT id, parent, symbol FROM contexts")}
    local: dict[int, int | None] = {ROOT: ROOT, DEEP: DEEP}
    for i, (parent, code) in enumerate(data["contexts"]):
        if i == ROOT:
            continue
        up = local.get(parent)
        node = nodes[code]
        if up is None or node is None:
            local[i] = None
            continue
        key = (up, symbols(node))
        ctx = known.get(key)
        if ctx is None:
            ctx = known[key] = conn.execute(
                "INSERT INTO contexts(parent, symbol) VALUES (?, ?)", key
            ).lastrowid
        local[i] = ctx
    rows = [
        (trace_ids[test], local[int(ctx)], n)
        for test, per in data["counts"].items()
        for ctx, n in per.items()
        if local.get(int(ctx)) is not None
    ]
    conn.executemany(
        "INSERT INTO trace_contexts VALUES (?,?,?) ON CONFLICT(trace_id, context) "
        "DO UPDATE SET count = count + excluded.count",
        rows,
    )
    return len(rows)


def _order_rows(data, nodes, trace_ids, symbols, starts, conn) -> int:
    rows = []
    for test, seq in data["sequences"].items():
        runs = [(symbols(nodes[c]), n) for c, n in seq["runs"] if nodes[c] is not None]
        rows.append((trace_ids[test], encode_runs(runs), seq["total"], int(seq["truncated"])))
    conn.executemany("INSERT OR REPLACE INTO trace_order VALUES (?,?,?,?)", rows)
    return len(rows)


_ROWS = {
    "lines": _lines_rows,
    "exceptions": _exception_rows,
    "values": _value_rows,
    "context": _context_rows,
    "order": _order_rows,
}

# ------------------------------------------------------------------- reads


def read_lines(store: Store) -> Iterator[tuple[str, str, list[int], list[tuple[int, int]]]]:
    """(test, node, lines, arcs) for every function a test ran."""
    for test, node, base, lines, arcs in store.conn.execute(
        """SELECT t.name, s.node, l.base, l.lines, l.arcs FROM trace_lines l
           JOIN traces t ON t.id = l.trace_id JOIN symbols s ON s.id = l.symbol"""
    ):
        yield test, node, decode_lines(lines, base), decode_pairs(arcs, base) if arcs else []


def read_contexts(store: Store) -> dict[int, tuple[str, ...]]:
    """Context id -> the path of nodes from its root (DEEP paths start with '...')."""
    rows = {
        r[0]: (r[1], r[2])
        for r in store.conn.execute(
            "SELECT c.id, c.parent, s.node FROM contexts c JOIN symbols s ON s.id = c.symbol"
        )
    }
    paths: dict[int, tuple[str, ...]] = {}

    def path(ctx: int) -> tuple[str, ...]:
        if ctx not in paths:
            parent, node = rows[ctx]
            head = () if parent == ROOT else ("...",) if parent == DEEP else path(parent)
            paths[ctx] = (*head, node)
        return paths[ctx]

    for ctx in sorted(rows):
        path(ctx)
    return paths


def read_order(store: Store) -> dict[str, list[tuple[str, int]]]:
    nodes = dict(store.conn.execute("SELECT id, node FROM symbols"))
    return {
        test: [(nodes[s], n) for s, n in decode_runs(runs)]
        for test, runs in store.conn.execute(
            "SELECT t.name, o.runs FROM trace_order o JOIN traces t ON t.id = o.trace_id"
        )
    }


LAYER_TABLES = {
    "lines": "trace_lines",
    "exceptions": "trace_exceptions",
    "values": "trace_values",
    "context": "trace_contexts",
    "order": "trace_order",
}
