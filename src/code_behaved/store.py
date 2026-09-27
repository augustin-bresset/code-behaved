"""SQLite persistence in ``<repo>/.code-behaved/graph.db``.

Static and dynamic facts live side by side: ``edges`` holds one row per
(source, target, type) with the static resolution (NULL when only a trace saw
it) and the runtime counts, so re-indexing or re-ingesting replaces one side
without touching the other. Raw trace data is kept in ``dyn_*`` and
``trace_edges`` and re-merged into ``edges`` after either side changes.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from pathlib import Path

from .schema import Edge, Node

STATE_DIR = ".code-behaved"
DB_NAME = "graph.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes(
    id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,
    module TEXT NOT NULL, qualname TEXT NOT NULL, parent TEXT,
    file TEXT, line_start INTEGER, line_end INTEGER, signature TEXT,
    dynamic_only INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS nodes_name ON nodes(name);
CREATE INDEX IF NOT EXISTS nodes_qualname ON nodes(qualname);

CREATE TABLE IF NOT EXISTS edges(
    source TEXT NOT NULL, target TEXT NOT NULL, type TEXT NOT NULL,
    static_resolution TEXT,
    dyn_count INTEGER NOT NULL DEFAULT 0,
    workload_count INTEGER NOT NULL DEFAULT 0,
    p_transition REAL,
    PRIMARY KEY(source, target, type));
CREATE INDEX IF NOT EXISTS edges_target ON edges(target, type);

CREATE TABLE IF NOT EXISTS dyn_nodes(
    id TEXT PRIMARY KEY, name TEXT, module TEXT, qualname TEXT, file TEXT, line INTEGER);
CREATE TABLE IF NOT EXISTS dyn_edges(
    source TEXT NOT NULL, target TEXT NOT NULL, count INTEGER NOT NULL,
    PRIMARY KEY(source, target));
CREATE TABLE IF NOT EXISTS traces(
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, outcome TEXT);
-- The largest table by far (a test suite of 1,300 tests: ~500k rows); without
-- rowid the primary key is the table, and lookups by node are rare enough
-- (the `tests` query) to scan.
CREATE TABLE IF NOT EXISTS trace_edges(
    trace_id INTEGER NOT NULL, source TEXT NOT NULL, target TEXT NOT NULL,
    count INTEGER NOT NULL, PRIMARY KEY(trace_id, source, target)) WITHOUT ROWID;
CREATE VIEW IF NOT EXISTS trace_nodes AS
    SELECT trace_id, source AS node_id FROM trace_edges
    UNION SELECT trace_id, target FROM trace_edges;

-- Trace layers (graph/layers.py). Nodes are referred to by a stable integer
-- handle, kept across re-indexing and re-ingesting.
CREATE TABLE IF NOT EXISTS symbols(id INTEGER PRIMARY KEY, node TEXT UNIQUE NOT NULL);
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

_LAYER_TABLES = (
    "trace_lines",
    "trace_exceptions",
    "trace_values",
    "trace_contexts",
    "trace_order",
    "contexts",
)


class StoreNotFound(FileNotFoundError):
    pass


class Store:
    def __init__(self, repo: Path, conn: sqlite3.Connection) -> None:
        self.repo = repo
        self.conn = conn

    @classmethod
    def open(cls, repo: Path, *, create: bool = False) -> Store:
        repo = repo.resolve()
        path = repo / STATE_DIR / DB_NAME
        if not path.exists():
            if not create:
                raise StoreNotFound(f"no index at {path} (run `code-behaved index` first)")
            path.parent.mkdir(parents=True, exist_ok=True)
            (path.parent / ".gitignore").write_text("*\n")
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        conn.executescript(_SCHEMA)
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

    # ---------------------------------------------------------------- writes

    def replace_static(self, nodes: Iterable[Node], edges: Iterable[Edge]) -> None:
        with self.conn:
            self.conn.execute("DELETE FROM nodes")
            self.conn.execute("DELETE FROM edges")
            self.conn.executemany(
                "INSERT OR REPLACE INTO nodes VALUES (?,?,?,?,?,?,?,?,?,?,0)",
                [
                    (
                        n.id,
                        n.type,
                        n.name,
                        n.module,
                        n.qualname,
                        n.parent,
                        n.file,
                        n.line_start,
                        n.line_end,
                        n.signature,
                    )
                    for n in nodes
                ],
            )
            self.conn.executemany(
                "INSERT INTO edges(source, target, type, static_resolution) VALUES (?,?,?,?)",
                [(e.source, e.target, e.type, e.static_resolution) for e in edges],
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
                for table in ("dyn_nodes", "dyn_edges", "traces", "trace_edges", *_LAYER_TABLES):
                    self.conn.execute(f"DELETE FROM {table}")
            self.conn.executemany(
                "INSERT OR IGNORE INTO dyn_nodes VALUES (?,?,?,?,?,?)",
                [(k, *v) for k, v in dyn_nodes.items()],
            )
            self.conn.executemany(
                "INSERT INTO dyn_edges VALUES (?,?,?) ON CONFLICT(source, target) "
                "DO UPDATE SET count = count + excluded.count",
                [(s, t, c) for (s, t), c in dyn_edges.items()],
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
                "INSERT INTO trace_edges VALUES (?,?,?,?) ON CONFLICT(trace_id, source, target) "
                "DO UPDATE SET count = count + excluded.count",
                [(ids[w], s, t, c) for (w, s, t), c in trace_edges.items()],
            )

    def merge_dynamic(self) -> None:
        """Rebuild the dynamic side of ``nodes``/``edges`` from the raw tables."""
        with self.conn:
            c = self.conn
            c.execute("DELETE FROM edges WHERE static_resolution IS NULL AND type = 'calls'")
            c.execute("UPDATE edges SET dyn_count = 0, workload_count = 0, p_transition = NULL")
            c.execute("DELETE FROM nodes WHERE dynamic_only = 1")
            c.execute(
                """INSERT INTO nodes
                   SELECT d.id, CASE WHEN d.qualname = '' THEN 'module' ELSE 'function' END,
                          d.name, d.module, d.qualname, NULL, d.file, d.line, d.line, '', 1
                   FROM dyn_nodes d WHERE d.id NOT IN (SELECT id FROM nodes)"""
            )
            c.execute(
                """INSERT INTO edges(source, target, type, static_resolution, dyn_count,
                                     workload_count)
                   SELECT e.source, e.target, 'calls', NULL, e.count, COALESCE(w.n, 0)
                   FROM dyn_edges e LEFT JOIN
                        (SELECT source, target, COUNT(*) AS n FROM trace_edges
                         GROUP BY source, target) w USING (source, target)
                   WHERE true
                   ON CONFLICT(source, target, type) DO UPDATE
                   SET dyn_count = excluded.dyn_count, workload_count = excluded.workload_count"""
            )
            c.execute(
                """UPDATE edges SET p_transition = CAST(dyn_count AS REAL) /
                       (SELECT SUM(o.dyn_count) FROM edges o
                        WHERE o.source = edges.source AND o.type = 'calls')
                   WHERE type = 'calls' AND dyn_count > 0"""
            )

    # ----------------------------------------------------------------- reads

    def file_modules(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT file, module FROM nodes WHERE type = 'module'")
        return {r["file"]: r["module"] for r in rows}

    def node(self, node_id: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()

    def has_traces(self) -> bool:
        return self.conn.execute("SELECT 1 FROM traces LIMIT 1").fetchone() is not None
