import sqlite3
from pathlib import Path

from code_behaved.graph import build
from code_behaved.store import DB_NAME, SCHEMA_VERSION, STATE_DIR, Store

# The former layout, text ids in every row, as indexes made before
# SCHEMA_VERSION 2 hold it.
V1 = """
CREATE TABLE nodes(
    id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,
    module TEXT NOT NULL, qualname TEXT NOT NULL, parent TEXT,
    file TEXT, line_start INTEGER, line_end INTEGER, signature TEXT,
    dynamic_only INTEGER NOT NULL DEFAULT 0);
CREATE TABLE edges(
    source TEXT NOT NULL, target TEXT NOT NULL, type TEXT NOT NULL, static_resolution TEXT,
    dyn_count INTEGER NOT NULL DEFAULT 0, workload_count INTEGER NOT NULL DEFAULT 0,
    p_transition REAL, PRIMARY KEY(source, target, type));
CREATE TABLE dyn_nodes(
    id TEXT PRIMARY KEY, name TEXT, module TEXT, qualname TEXT, file TEXT, line INTEGER);
CREATE TABLE dyn_edges(
    source TEXT NOT NULL, target TEXT NOT NULL, count INTEGER NOT NULL,
    PRIMARY KEY(source, target));
CREATE TABLE traces(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, outcome TEXT);
CREATE TABLE trace_edges(
    trace_id INTEGER NOT NULL, source TEXT NOT NULL, target TEXT NOT NULL,
    count INTEGER NOT NULL, PRIMARY KEY(trace_id, source, target)) WITHOUT ROWID;
CREATE VIEW trace_nodes AS
    SELECT trace_id, source AS node_id FROM trace_edges
    UNION SELECT trace_id, target FROM trace_edges;
CREATE TABLE symbols(id INTEGER PRIMARY KEY, node TEXT UNIQUE NOT NULL);
INSERT INTO symbols(node) VALUES ('pkg.core:total');
INSERT INTO nodes VALUES
    ('pkg.core', 'module', 'core', 'pkg.core', '', NULL, 'pkg/core.py', 1, 9, '', 0),
    ('pkg.core:parse', 'function', 'parse', 'pkg.core', 'parse', 'pkg.core', 'pkg/core.py',
     1, 2, '(text)', 0),
    ('pkg.core:total', 'function', 'total', 'pkg.core', 'total', 'pkg.core', 'pkg/core.py',
     5, 6, '(text)', 0),
    ('pkg.gen:made', 'function', 'made', 'pkg.gen', 'made', NULL, 'pkg/gen.py', 3, 3, '', 1);
INSERT INTO edges VALUES
    ('pkg.core:total', 'pkg.core:parse', 'calls', 'exact', 4, 2, 1.0),
    ('pkg.core:total', 'pkg.gen:made', 'calls', NULL, 1, 1, 1.0);
INSERT INTO dyn_edges VALUES ('pkg.core:total', 'pkg.core:parse', 4);
INSERT INTO traces VALUES (1, 'tests/test_core.py::test_total', 'passed');
INSERT INTO trace_edges VALUES (1, 'pkg.core:total', 'pkg.core:parse', 4);
"""


def dump(conn: sqlite3.Connection, view: str) -> list[tuple]:
    return sorted(tuple(r) for r in conn.execute(f"SELECT * FROM {view}"))


def test_a_v1_index_is_converted_on_opening(tmp_path: Path):
    path = tmp_path / STATE_DIR / DB_NAME
    path.parent.mkdir()
    old = sqlite3.connect(path)
    old.executescript(V1)
    before = {
        v: dump(old, v) for v in ("nodes", "edges", "dyn_edges", "trace_edges", "trace_nodes")
    }
    old.close()
    store = Store.open(tmp_path)
    try:
        conn = store.conn
        assert {v: dump(conn, v) for v in before} == before  # the same rows, by name
        kinds = dict(conn.execute("SELECT name, type FROM sqlite_master"))
        assert kinds["nodes"] == kinds["edges"] == kinds["trace_edges"] == "view"
        assert not any(name.startswith("v1_") for name in kinds)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        # A handle given before the conversion is kept.
        assert store.symbol_ids([])["pkg.core:total"] == 1
        assert store.node("pkg.core:parse")["parent"] == "pkg.core"
    finally:
        store.close()


def test_node_handles_survive_reindexing(toyrepo: Path):
    build.index(toyrepo)
    store = Store.open(toyrepo)
    first = dict(store.symbol_ids([]))
    store.close()
    build.index(toyrepo)
    store = Store.open(toyrepo)
    try:
        assert store.symbol_ids([]) == first
        rows = store.conn.execute("SELECT COUNT(*) FROM node_rows").fetchone()[0]
        assert rows == store.conn.execute("SELECT COUNT(*) FROM nodes").fetchone()[0] > 0
        # The names of modules and files are stored once each.
        modules = store.conn.execute("SELECT COUNT(DISTINCT module) FROM nodes").fetchone()[0]
        assert store.conn.execute("SELECT COUNT(*) FROM strings").fetchone()[0] >= modules
    finally:
        store.close()
