"""SQLite persistence in ``<repo>/.code-behaved/graph.db``.

Static and dynamic facts live side by side: an edge row holds one (source,
target, type) with the static resolution (NULL when only a trace saw it) and
the runtime counts, so re-indexing or re-ingesting replaces one side without
touching the other. Raw trace data is kept in ``dyn_*`` and ``trace_edge_rows``
and re-merged into the edges after either side changes.

Every node id is stored once, in ``symbols``, and module and file names once,
in ``strings``; the tables refer to them by integer. Views give the names back
under the tables' former names (``nodes``, ``edges``, ``dyn_edges``,
``trace_edges``, ``trace_nodes``), so readers query by name as before. An
index in the former layout, text ids in every row, is converted when first
opened (about a second): 51 MB became 19 MB on a sympy instance, 67 MB became
12 MB on a sqlglot one with 1,243 traced tests.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterable
from pathlib import Path

from .schema import Edge, Node

STATE_DIR = ".code-behaved"
DB_NAME = "graph.db"
SCHEMA_VERSION = 2

_TABLES = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS symbols(id INTEGER PRIMARY KEY, node TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS strings(id INTEGER PRIMARY KEY, text TEXT UNIQUE NOT NULL);

CREATE TABLE IF NOT EXISTS node_rows(
    symbol INTEGER PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,
    module INTEGER NOT NULL, qualname TEXT NOT NULL, parent INTEGER,
    file INTEGER, line_start INTEGER, line_end INTEGER, signature TEXT,
    dynamic_only INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS node_rows_name ON node_rows(name);
CREATE INDEX IF NOT EXISTS node_rows_qualname ON node_rows(qualname);

CREATE TABLE IF NOT EXISTS edge_rows(
    source INTEGER NOT NULL, target INTEGER NOT NULL, type TEXT NOT NULL,
    static_resolution TEXT,
    dyn_count INTEGER NOT NULL DEFAULT 0,
    workload_count INTEGER NOT NULL DEFAULT 0,
    p_transition REAL,
    PRIMARY KEY(source, target, type)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS edge_rows_target ON edge_rows(target, type);

CREATE TABLE IF NOT EXISTS dyn_nodes(
    id TEXT PRIMARY KEY, name TEXT, module TEXT, qualname TEXT, file TEXT, line INTEGER);
CREATE TABLE IF NOT EXISTS dyn_edge_rows(
    source INTEGER NOT NULL, target INTEGER NOT NULL, count INTEGER NOT NULL,
    PRIMARY KEY(source, target)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS traces(
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, outcome TEXT);
-- The largest table by far (a test suite of 1,300 tests: ~500k rows); without
-- rowid the primary key is the table, and lookups by node are rare enough
-- (the `tests` query) to scan.
CREATE TABLE IF NOT EXISTS trace_edge_rows(
    trace_id INTEGER NOT NULL, source INTEGER NOT NULL, target INTEGER NOT NULL,
    count INTEGER NOT NULL, PRIMARY KEY(trace_id, source, target)) WITHOUT ROWID;

-- Trace layers (graph/layers.py).
CREATE TABLE IF NOT EXISTS trace_lines(
    trace_id INTEGER NOT NULL, symbol INTEGER NOT NULL, base INTEGER NOT NULL,
    lines BLOB NOT NULL, arcs BLOB, PRIMARY KEY(trace_id, symbol)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS trace_exceptions(
    trace_id INTEGER NOT NULL, symbol INTEGER NOT NULL, exception TEXT NOT NULL,
    raised INTEGER NOT NULL, handled INTEGER NOT NULL, unwound INTEGER NOT NULL,
    PRIMARY KEY(trace_id, symbol, exception)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS trace_values(
    trace_id INTEGER NOT NULL, symbol INTEGER NOT NULL, shape TEXT NOT NULL,
    count INTEGER NOT NULL, PRIMARY KEY(trace_id, symbol, shape)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS contexts(
    id INTEGER PRIMARY KEY, parent INTEGER NOT NULL, symbol INTEGER NOT NULL,
    UNIQUE(parent, symbol));
CREATE TABLE IF NOT EXISTS trace_contexts(
    trace_id INTEGER NOT NULL, context INTEGER NOT NULL, count INTEGER NOT NULL,
    PRIMARY KEY(trace_id, context)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS trace_order(
    trace_id INTEGER PRIMARY KEY, runs BLOB NOT NULL, total INTEGER NOT NULL,
    truncated INTEGER NOT NULL);
"""

_VIEWS = """
CREATE VIEW IF NOT EXISTS nodes AS
    SELECT s.node AS id, n.type, n.name, m.text AS module, n.qualname, p.node AS parent,
           f.text AS file, n.line_start, n.line_end, n.signature, n.dynamic_only
    FROM node_rows n JOIN symbols s ON s.id = n.symbol JOIN strings m ON m.id = n.module
    LEFT JOIN symbols p ON p.id = n.parent LEFT JOIN strings f ON f.id = n.file;
CREATE VIEW IF NOT EXISTS edges AS
    SELECT s.node AS source, t.node AS target, e.type, e.static_resolution, e.dyn_count,
           e.workload_count, e.p_transition
    FROM edge_rows e JOIN symbols s ON s.id = e.source JOIN symbols t ON t.id = e.target;
CREATE VIEW IF NOT EXISTS dyn_edges AS
    SELECT s.node AS source, t.node AS target, d.count
    FROM dyn_edge_rows d JOIN symbols s ON s.id = d.source JOIN symbols t ON t.id = d.target;
CREATE VIEW IF NOT EXISTS trace_edges AS
    SELECT e.trace_id, s.node AS source, t.node AS target, e.count
    FROM trace_edge_rows e JOIN symbols s ON s.id = e.source JOIN symbols t ON t.id = e.target;
CREATE VIEW IF NOT EXISTS trace_nodes AS
    SELECT u.trace_id, s.node AS node_id
    FROM (SELECT trace_id, source AS symbol FROM trace_edge_rows
          UNION SELECT trace_id, target FROM trace_edge_rows) u
    JOIN symbols s ON s.id = u.symbol;
"""

# The former layout: text ids in every row of these tables.
_V1_TABLES = ("nodes", "edges", "dyn_edges", "trace_edges")
_V1_COPY = """
INSERT OR IGNORE INTO symbols(node)
    SELECT id FROM v1_nodes UNION SELECT parent FROM v1_nodes WHERE parent IS NOT NULL
    UNION SELECT source FROM v1_edges UNION SELECT target FROM v1_edges
    UNION SELECT source FROM v1_dyn_edges UNION SELECT target FROM v1_dyn_edges
    UNION SELECT source FROM v1_trace_edges UNION SELECT target FROM v1_trace_edges;
INSERT OR IGNORE INTO strings(text)
    SELECT module FROM v1_nodes UNION SELECT file FROM v1_nodes WHERE file IS NOT NULL;
INSERT INTO node_rows
    SELECT s.id, n.type, n.name, m.id, n.qualname, p.id, f.id, n.line_start, n.line_end,
           n.signature, n.dynamic_only
    FROM v1_nodes n JOIN symbols s ON s.node = n.id JOIN strings m ON m.text = n.module
    LEFT JOIN symbols p ON p.node = n.parent LEFT JOIN strings f ON f.text = n.file;
INSERT INTO edge_rows
    SELECT s.id, t.id, e.type, e.static_resolution, e.dyn_count, e.workload_count, e.p_transition
    FROM v1_edges e JOIN symbols s ON s.node = e.source JOIN symbols t ON t.node = e.target;
INSERT INTO dyn_edge_rows
    SELECT s.id, t.id, e.count
    FROM v1_dyn_edges e JOIN symbols s ON s.node = e.source JOIN symbols t ON t.node = e.target;
INSERT INTO trace_edge_rows
    SELECT e.trace_id, s.id, t.id, e.count
    FROM v1_trace_edges e JOIN symbols s ON s.node = e.source JOIN symbols t ON t.node = e.target;
"""

_LAYER_TABLES = (
    "trace_lines",
    "trace_exceptions",
    "trace_values",
    "trace_contexts",
    "trace_order",
    "contexts",
)


def _convert_v1(conn: sqlite3.Connection) -> bool:
    """Move an index in the former layout to the integer tables (in one
    transaction), then compact the file. Returns whether it had to."""
    row = conn.execute("SELECT type FROM sqlite_master WHERE name = 'nodes'").fetchone()
    if row is None or row[0] != "table":
        return False
    renames = "".join(f"ALTER TABLE {t} RENAME TO v1_{t};\n" for t in _V1_TABLES)
    drops = "".join(f"DROP TABLE v1_{t};\n" for t in _V1_TABLES)
    try:
        conn.executescript(
            "BEGIN;\nDROP VIEW IF EXISTS trace_nodes;\n"
            + renames
            + _TABLES
            + _VIEWS
            + _V1_COPY
            + drops
            + f"PRAGMA user_version = {SCHEMA_VERSION};\nCOMMIT;"
        )
    except sqlite3.Error:
        conn.rollback()
        raise
    conn.execute("VACUUM")
    return True


class StoreNotFound(FileNotFoundError):
    pass


class Store:
    def __init__(self, repo: Path, conn: sqlite3.Connection) -> None:
        self.repo = repo
        self.conn = conn
        self._symbols: dict[str, int] | None = None
        self._strings: dict[str, int] | None = None

    @classmethod
    def open(cls, repo: Path, *, create: bool = False, db: Path | None = None) -> Store:
        """The index of ``repo``, or the copy of it at ``db``."""
        repo = repo.resolve()
        path = db or repo / STATE_DIR / DB_NAME
        if not path.exists():
            if not create:
                raise StoreNotFound(f"no index at {path} (run `code-behaved index` first)")
            path.parent.mkdir(parents=True, exist_ok=True)
            (path.parent / ".gitignore").write_text("*\n")
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        _convert_v1(conn)
        conn.executescript(_TABLES + _VIEWS + f"PRAGMA user_version = {SCHEMA_VERSION};")
        columns = {r["name"] for r in conn.execute("PRAGMA table_info(traces)")}
        if "outcome" not in columns:  # indexes made before outcomes were recorded
            conn.execute("ALTER TABLE traces ADD COLUMN outcome TEXT")
        return cls(repo, conn)

    @classmethod
    def find(cls, start: Path) -> Store:
        """Open the index of the repository containing ``start``."""
        start = start.resolve()
        for directory in (start, *start.parents):
            if (directory / STATE_DIR / DB_NAME).exists():
                return cls.open(directory)
        raise StoreNotFound(f"no {STATE_DIR}/{DB_NAME} in {start} or its parents")

    def close(self) -> None:
        self.conn.close()

    # --------------------------------------------------------------- handles

    def symbol_ids(self, nodes: Iterable[str]) -> dict[str, int]:
        """Integer handles of node ids, created as needed; a handle never
        changes (re-indexing and re-ingesting keep it)."""
        if self._symbols is None:
            self._symbols = {r[1]: r[0] for r in self.conn.execute("SELECT id, node FROM symbols")}
        known = self._symbols
        for node in nodes:
            if node not in known:
                known[node] = self.conn.execute(
                    "INSERT INTO symbols(node) VALUES (?)", (node,)
                ).lastrowid
        return known

    def string_ids(self, texts: Iterable[str]) -> dict[str, int]:
        """Integer handles of module and file names, created as needed."""
        if self._strings is None:
            self._strings = {r[1]: r[0] for r in self.conn.execute("SELECT id, text FROM strings")}
        known = self._strings
        for text in texts:
            if text not in known:
                known[text] = self.conn.execute(
                    "INSERT INTO strings(text) VALUES (?)", (text,)
                ).lastrowid
        return known

    # ---------------------------------------------------------------- writes

    def replace_static(self, nodes: Iterable[Node], edges: Iterable[Edge]) -> None:
        nodes, edges = list(nodes), list(edges)
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO meta VALUES ('indexed_at', ?)", (str(time.time()),)
            )
            self.conn.execute("DELETE FROM node_rows")
            self.conn.execute("DELETE FROM edge_rows")
            sym = self.symbol_ids(
                [
                    *(n.id for n in nodes),
                    *(n.parent for n in nodes if n.parent),
                    *(x for e in edges for x in (e.source, e.target)),
                ]
            )
            txt = self.string_ids([*(n.module for n in nodes), *(n.file for n in nodes if n.file)])
            self.conn.executemany(
                "INSERT OR REPLACE INTO node_rows VALUES (?,?,?,?,?,?,?,?,?,?,0)",
                [
                    (
                        sym[n.id],
                        n.type,
                        n.name,
                        txt[n.module],
                        n.qualname,
                        sym[n.parent] if n.parent else None,
                        txt[n.file] if n.file else None,
                        n.line_start,
                        n.line_end,
                        n.signature,
                    )
                    for n in nodes
                ],
            )
            self.conn.executemany(
                "INSERT INTO edge_rows(source, target, type, static_resolution) VALUES (?,?,?,?)",
                [(sym[e.source], sym[e.target], e.type, e.static_resolution) for e in edges],
            )

    def replace_dynamic(
        self,
        dyn_nodes: dict[str, tuple[str, str, str, str, int]],
        dyn_edges: dict[tuple[str, str], int],
        trace_edges: dict[tuple[str, str, str], int],
        *,
        outcomes: dict[str, str] | None = None,
        append: bool = False,
    ) -> None:
        """``dyn_nodes``: id -> (name, module, qualname, file, line);
        ``trace_edges``: (trace name, source, target) -> count."""
        with self.conn:
            if not append:
                for table in (
                    "dyn_nodes",
                    "dyn_edge_rows",
                    "traces",
                    "trace_edge_rows",
                    *_LAYER_TABLES,
                ):
                    self.conn.execute(f"DELETE FROM {table}")
            self.conn.executemany(
                "INSERT OR IGNORE INTO dyn_nodes VALUES (?,?,?,?,?,?)",
                [(k, *v) for k, v in dyn_nodes.items()],
            )
            sym = self.symbol_ids(
                [
                    *(x for pair in dyn_edges for x in pair),
                    *(x for _, s, t in trace_edges for x in (s, t)),
                ]
            )
            self.conn.executemany(
                "INSERT INTO dyn_edge_rows VALUES (?,?,?) ON CONFLICT(source, target) "
                "DO UPDATE SET count = count + excluded.count",
                [(sym[s], sym[t], c) for (s, t), c in dyn_edges.items()],
            )
            self.conn.executemany(
                "INSERT OR IGNORE INTO traces(name) VALUES (?)",
                [(name,) for name in {k[0] for k in trace_edges}],
            )
            self.conn.executemany(
                "UPDATE traces SET outcome = ? WHERE name = ?",
                [(outcome, name) for name, outcome in (outcomes or {}).items()],
            )
            ids = {r["name"]: r["id"] for r in self.conn.execute("SELECT id, name FROM traces")}
            self.conn.executemany(
                "INSERT INTO trace_edge_rows VALUES (?,?,?,?) "
                "ON CONFLICT(trace_id, source, target) "
                "DO UPDATE SET count = count + excluded.count",
                [(ids[w], sym[s], sym[t], c) for (w, s, t), c in trace_edges.items()],
            )

    def merge_dynamic(self) -> None:
        """Rebuild the dynamic side of the nodes and edges from the raw tables."""
        with self.conn:
            c = self.conn
            c.execute("DELETE FROM edge_rows WHERE static_resolution IS NULL AND type = 'calls'")
            c.execute("UPDATE edge_rows SET dyn_count = 0, workload_count = 0, p_transition = NULL")
            c.execute("DELETE FROM node_rows WHERE dynamic_only = 1")
            present = {r[0] for r in c.execute("SELECT symbol FROM node_rows")}
            frames = c.execute("SELECT id, name, module, qualname, file, line FROM dyn_nodes")
            sym = self.symbol_ids([])
            missing = [r for r in frames if sym.get(r[0]) not in present]
            sym = self.symbol_ids(r[0] for r in missing)
            txt = self.string_ids(x for r in missing for x in (r[2], r[4]) if x)
            c.executemany(
                "INSERT INTO node_rows VALUES (?,?,?,?,?,NULL,?,?,?,'',1)",
                [
                    (
                        sym[nid],
                        "module" if qualname == "" else "function",
                        name,
                        txt[module],
                        qualname,
                        txt[file] if file else None,
                        line,
                        line,
                    )
                    for nid, name, module, qualname, file, line in missing
                ],
            )
            c.execute(
                """INSERT INTO edge_rows(source, target, type, static_resolution, dyn_count,
                                         workload_count)
                   SELECT e.source, e.target, 'calls', NULL, e.count, COALESCE(w.n, 0)
                   FROM dyn_edge_rows e LEFT JOIN
                        (SELECT source, target, COUNT(*) AS n FROM trace_edge_rows
                         GROUP BY source, target) w USING (source, target)
                   WHERE true
                   ON CONFLICT(source, target, type) DO UPDATE
                   SET dyn_count = excluded.dyn_count, workload_count = excluded.workload_count"""
            )
            c.execute(
                """UPDATE edge_rows SET p_transition = CAST(dyn_count AS REAL) /
                       (SELECT SUM(o.dyn_count) FROM edge_rows o
                        WHERE o.source = edge_rows.source AND o.type = 'calls')
                   WHERE type = 'calls' AND dyn_count > 0"""
            )

    # ----------------------------------------------------------------- reads

    def file_modules(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT file, module FROM nodes WHERE type = 'module'")
        return {r["file"]: r["module"] for r in rows}

    def node(self, node_id: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()

    def indexed_at(self) -> float | None:
        """When the static index was last built; None for an index made before
        the time was recorded."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'indexed_at'").fetchone()
        return float(row["value"]) if row else None

    def has_traces(self) -> bool:
        return self.conn.execute("SELECT 1 FROM traces LIMIT 1").fetchone() is not None
