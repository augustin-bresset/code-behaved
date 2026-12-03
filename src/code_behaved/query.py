"""Read-side of the graph: symbol lookup, call trees, paths, tests, stats.

Every function returns plain dicts/lists so the CLI can print them or dump
them as JSON unchanged.
"""

from __future__ import annotations

import ast
import heapq
import os
import sqlite3
from collections import defaultdict
from pathlib import Path

from .graph.layers import read_lines
from .levels import is_test_code
from .schema import Resolution, resolution_of
from .store import Store

# Path cost per edge kind: observed edges are cheapest, name guesses dearest.
_COST = {
    Resolution.TRACE_CONFIRMED: 1.0,
    Resolution.DYNAMIC: 1.0,
    Resolution.EXACT: 2.0,
    Resolution.HEURISTIC: 4.0,
}


class SymbolNotFound(LookupError):
    pass


class AmbiguousSymbol(LookupError):
    def __init__(self, query: str, candidates: list[str]) -> None:
        super().__init__(f"{query!r} matches {len(candidates)} symbols")
        self.candidates = candidates


def resolve_symbol(store: Store, query: str) -> str:
    """Full id, ``module:qualname`` suffix, ``Class.method`` suffix, bare name
    or module name. The first non-empty tier wins; ties raise."""
    c = store.conn
    if c.execute("SELECT 1 FROM nodes WHERE id = ?", (query,)).fetchone():
        return query
    if ":" in query:
        tiers = ["SELECT id FROM nodes WHERE substr(id, -length(:q) - 1) = '.' || :q"]
    else:
        tiers = [
            "SELECT id FROM nodes WHERE qualname = :q",
            "SELECT id FROM nodes WHERE substr(qualname, -length(:q) - 1) = '.' || :q",
            "SELECT id FROM nodes WHERE type = 'module' "
            "AND (module = :q OR substr(module, -length(:q) - 1) = '.' || :q)",
        ]
    for sql in tiers:
        found = sorted(r[0] for r in c.execute(sql, {"q": query}))
        if len(found) == 1:
            return found[0]
        if found:
            raise AmbiguousSymbol(query, found)
    raise SymbolNotFound(f"no symbol matches {query!r}")


def describe_node(store: Store, nid: str) -> dict:
    row = store.node(nid)
    if row is None:
        return {"id": nid}
    return {
        "id": nid,
        "type": row["type"],
        "file": row["file"],
        "line": row["line_start"],
        "signature": row["signature"] or "",
        "dynamic_only": bool(row["dynamic_only"]),
    }


def edge_info(row: sqlite3.Row) -> dict:
    return {
        "resolution": resolution_of(row["static_resolution"], row["dyn_count"]).value,
        "calls": row["dyn_count"],
        "tests": row["workload_count"],
        "p": row["p_transition"],
    }


def _neighbours(store: Store, nid: str, direction: str, only: str | None) -> list[sqlite3.Row]:
    this, other = ("target", "source") if direction == "callers" else ("source", "target")
    where = {
        None: "",
        "static": "AND static_resolution IS NOT NULL",
        "dynamic": "AND dyn_count > 0",
    }[only]
    return store.conn.execute(
        f"""SELECT {other} AS other, static_resolution, dyn_count, workload_count, p_transition
            FROM edges WHERE {this} = ? AND type = 'calls' {where}
            ORDER BY dyn_count DESC, static_resolution IS NULL, static_resolution, {other}""",
        (nid,),
    ).fetchall()


def call_tree(
    store: Store,
    nid: str,
    direction: str = "callers",
    depth: int = 1,
    only: str | None = None,
    limit: int = 25,
) -> dict:
    """Callers or callees of ``nid`` up to ``depth`` levels, as a nested dict.
    A node already expanded elsewhere in the tree is marked ``repeated``."""
    expanded: set[str] = set()

    def expand(current: str, level: int) -> dict:
        node = describe_node(store, current)
        if level >= depth:
            return node
        if current in expanded:
            node["repeated"] = True
            return node
        expanded.add(current)
        rows = _neighbours(store, current, direction, only)
        children = []
        for row in rows[:limit]:
            child = expand(row["other"], level + 1)
            child["edge"] = edge_info(row)
            children.append(child)
        node["children"] = children
        if len(rows) > limit:
            node["truncated"] = len(rows) - limit
        return node

    return expand(nid, 0)


def shortest_path(
    store: Store, start: str, goal: str, *, observed_only: bool = False
) -> list[dict]:
    """Cheapest call chain from ``start`` to ``goal`` (Dijkstra); [] if none."""
    best = {start: 0.0}
    previous: dict[str, tuple[str, dict]] = {}
    queue = [(0.0, start)]
    while queue:
        cost, current = heapq.heappop(queue)
        if current == goal:
            break
        if cost > best.get(current, float("inf")):
            continue
        for row in _neighbours(store, current, "callees", "dynamic" if observed_only else None):
            edge = edge_info(row)
            step = cost + _COST[Resolution(edge["resolution"])]
            if step < best.get(row["other"], float("inf")):
                best[row["other"]] = step
                previous[row["other"]] = (current, edge)
                heapq.heappush(queue, (step, row["other"]))
    if goal not in best:
        return []
    chain = [describe_node(store, goal)]
    node = goal
    while node != start:
        node, edge = previous[node]
        chain[-1]["edge"] = edge
        chain.append(describe_node(store, node))
    chain.reverse()
    return chain


def tests_for(store: Store, nid: str) -> list[dict]:
    """Tests whose trace contains ``nid``, with the calls it received there."""
    symbol = store.conn.execute("SELECT id FROM symbols WHERE node = ?", (nid,)).fetchone()
    if symbol is None:
        return []
    rows = store.conn.execute(
        """SELECT t.name AS test, t.outcome AS outcome,
                  COALESCE(SUM(CASE WHEN te.target = :n THEN te.count END), 0) AS calls
           FROM trace_edge_rows te JOIN traces t ON t.id = te.trace_id
           WHERE te.target = :n OR te.source = :n
           GROUP BY t.id ORDER BY calls DESC, t.name""",
        {"n": symbol[0]},
    )
    return [{"test": r["test"], "calls": r["calls"], "outcome": r["outcome"]} for r in rows]


def stats(store: Store) -> dict:
    c = store.conn

    def scalar(sql: str) -> int:
        return c.execute(sql).fetchone()[0] or 0

    # Counts only: on the integer tables, no names needed.
    by_type = {
        r[0]: r[1]
        for r in c.execute(
            "SELECT type, COUNT(*) FROM node_rows WHERE dynamic_only = 0 GROUP BY type"
        )
    }
    executed = "(SELECT source FROM dyn_edge_rows UNION SELECT target FROM dyn_edge_rows)"
    static_ran = {
        r[0]: {"edges": r[1], "confirmed": r[2]}
        for r in c.execute(
            f"""SELECT static_resolution, COUNT(*), SUM(dyn_count > 0) FROM edge_rows
                WHERE type = 'calls' AND static_resolution IS NOT NULL
                  AND source IN {executed}
                GROUP BY static_resolution"""
        )
    }
    confirmed = scalar(
        "SELECT COUNT(*) FROM edge_rows WHERE type='calls' AND dyn_count > 0 "
        "AND static_resolution IS NOT NULL"
    )
    dynamic = scalar(
        "SELECT COUNT(*) FROM edge_rows WHERE type='calls' AND dyn_count > 0 "
        "AND static_resolution IS NULL"
    )
    callables = scalar(
        "SELECT COUNT(*) FROM node_rows WHERE type IN ('function','method') AND dynamic_only = 0"
    )
    callables_run = scalar(
        f"SELECT COUNT(*) FROM node_rows WHERE type IN ('function','method') AND dynamic_only = 0 "
        f"AND symbol IN {executed}"
    )
    return {
        "nodes": by_type,
        "dynamic_only_nodes": scalar("SELECT COUNT(*) FROM node_rows WHERE dynamic_only = 1"),
        "edges": {
            r[0]: r[1] for r in c.execute("SELECT type, COUNT(*) FROM edge_rows GROUP BY type")
        },
        "calls": {
            "exact": scalar(
                "SELECT COUNT(*) FROM edge_rows WHERE type='calls' AND static_resolution='exact'"
            ),
            "heuristic": scalar(
                "SELECT COUNT(*) FROM edge_rows "
                "WHERE type='calls' AND static_resolution='heuristic'"
            ),
            "trace_confirmed": confirmed,
            "dynamic": dynamic,
        },
        "traces": scalar("SELECT COUNT(*) FROM traces"),
        # Of the static edges whose caller ran, how many were observed.
        "static_precision": {
            res: {**v, "rate": v["confirmed"] / v["edges"] if v["edges"] else None}
            for res, v in static_ran.items()
        },
        # Of the edges observed at runtime, how many static analysis predicted.
        "static_recall": confirmed / (confirmed + dynamic) if confirmed + dynamic else None,
        "coverage": {
            "callables": callables,
            "executed": callables_run,
            "rate": callables_run / callables if callables else None,
        },
    }


def layer_stats(store: Store) -> dict:
    """What each trace layer holds and weighs, set against the static graph:
    lines run within the functions' static spans, contexts per function,
    exceptions caught, functions returning several shapes."""
    c = store.conn

    def one(sql: str) -> tuple:
        return tuple(c.execute(sql).fetchone())

    out: dict = {}
    rows, size = one(
        "SELECT COUNT(*), SUM(LENGTH(lines) + COALESCE(LENGTH(arcs), 0)) FROM trace_lines"
    )
    if rows:
        executed: dict[str, set[int]] = {}
        for _, node, lines, _ in read_lines(store):
            executed.setdefault(node, set()).update(lines)
        spans = {
            r[0]: r[2] - r[1] + 1
            for r in c.execute(
                "SELECT id, line_start, line_end FROM nodes WHERE line_end IS NOT NULL"
            )
        }
        within = [n for n in executed if n in spans]
        out["lines"] = {
            "rows": rows,
            "bytes": size,
            "functions": len(executed),
            "lines_run": sum(len(executed[n]) for n in within),
            "static_span": sum(spans[n] for n in within),
        }
    rows, raised, handled = one(
        "SELECT COUNT(*), COALESCE(SUM(raised), 0), COALESCE(SUM(handled), 0) FROM trace_exceptions"
    )
    if rows:
        out["exceptions"] = {"rows": rows, "raised": raised, "handled": handled}
    rows, shapes = one("SELECT COUNT(*), COUNT(DISTINCT shape) FROM trace_values")
    if rows:
        mixed = one(
            "SELECT COUNT(*) FROM (SELECT symbol FROM trace_values GROUP BY symbol "
            "HAVING COUNT(DISTINCT shape) > 1)"
        )[0]
        functions = one("SELECT COUNT(DISTINCT symbol) FROM trace_values")[0]
        out["values"] = {"rows": rows, "shapes": shapes, "functions": functions, "mixed": mixed}
    rows = one("SELECT COUNT(*) FROM trace_contexts")[0]
    if rows:
        contexts, functions, most = one(
            "SELECT COUNT(*), COUNT(DISTINCT symbol), (SELECT MAX(n) FROM "
            "(SELECT COUNT(*) AS n FROM contexts GROUP BY symbol)) FROM contexts"
        )
        out["context"] = {"rows": rows, "contexts": contexts, "functions": functions, "most": most}
    rows, size, total, truncated = one(
        "SELECT COUNT(*), SUM(LENGTH(runs)), SUM(total), SUM(truncated) FROM trace_order"
    )
    if rows:
        out["order"] = {"rows": rows, "bytes": size, "calls": total, "truncated": truncated}
    return out


# -------------------------------------------------------------------- outline

DOC_WIDTH = 80


def _first_doc_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node)  # type: ignore[arg-type]
    if not doc:
        return ""
    line = doc.strip().splitlines()[0].strip()
    return line if len(line) <= DOC_WIDTH else line[: DOC_WIDTH - 1] + "…"


def _docstrings(path: Path) -> dict[int, str]:
    """First docstring line of every class and function in a file, keyed by
    the line the index records for it (the first decorator, if any)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return {}
    docs: dict[int, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            doc = _first_doc_line(node)
            if doc:
                first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
                docs[first] = doc
    return docs


def _outline_files(store: Store, include_tests: bool) -> dict[str, dict]:
    """file -> {"lines", "nodes"} for every indexed module, nested functions
    and runtime-only nodes left out, test code only on request."""
    files: dict[str, dict] = {}
    rows = store.conn.execute(
        """SELECT id, type, name, qualname, file, parent, line_start, line_end, signature
           FROM nodes WHERE file IS NOT NULL AND NOT dynamic_only ORDER BY file, line_start"""
    ).fetchall()
    for r in rows:
        if not include_tests and (r["type"] == "test" or is_test_code(r["file"])):
            continue
        entry = files.setdefault(r["file"], {"lines": 0, "nodes": []})
        if r["type"] == "module":
            entry["lines"] = r["line_end"]
        elif "<locals>" not in r["qualname"]:
            entry["nodes"].append(r)
    return files


def _relative(store: Store, given: str) -> str:
    path = Path(given)
    if path.is_absolute():
        try:
            path = path.resolve().relative_to(store.repo)
        except ValueError:
            raise SymbolNotFound(f"{given!r} is outside the repository {store.repo}") from None
    rel = os.path.normpath(path).replace(os.sep, "/")
    return "" if rel == "." else rel


def _counts(entry: dict) -> tuple[int, int]:
    classes = sum(1 for n in entry["nodes"] if n["type"] == "class")
    functions = sum(1 for n in entry["nodes"] if n["type"] != "class")
    return classes, functions


def _file_row(file: str, entry: dict) -> dict:
    classes, functions = _counts(entry)
    return {"path": file, "lines": entry["lines"], "classes": classes, "functions": functions}


def _file_detail(
    store: Store, file: str, entry: dict, greps: list[str], signatures: bool
) -> dict | None:
    nodes = entry["nodes"]
    if greps:
        nodes = [n for n in nodes if any(g in n["qualname"].lower() for g in greps)]
        if not nodes:
            return None
    docs = _docstrings(store.repo / file)
    keep = {n["id"] for n in nodes}
    by_id = {n["id"]: n for n in entry["nodes"]}
    if greps:  # keep the classes holding a match as headers
        for n in nodes:
            parent = n["parent"]
            while parent in by_id and parent not in keep:
                keep.add(parent)
                parent = by_id[parent]["parent"]
    children: dict[str, list[dict]] = defaultdict(list)
    for n in entry["nodes"]:
        if n["id"] in keep:
            item = {
                "name": n["name"],
                "kind": "class" if n["type"] == "class" else "def",
                "type": n["type"],
                "line_start": n["line_start"],
                "line_end": n["line_end"],
                "doc": docs.get(n["line_start"], ""),
            }
            if signatures and n["signature"]:
                item["signature"] = n["signature"]
            if n["type"] == "class":
                item["children"] = children[n["id"]]
            children[n["parent"]].append(item)
    module = next((n["parent"] for n in entry["nodes"]), None)
    return {"file": file, "lines": entry["lines"], "items": children.get(module, [])}


def _stale(store: Store, files: list[str]) -> list[str]:
    """Files modified after the static index was built (their line numbers
    may be wrong). Empty when the index has no recorded build time; the
    caller reports that separately."""
    built = store.indexed_at()
    if built is None:
        return []
    stale = []
    for file in files:
        try:
            if (store.repo / file).stat().st_mtime > built:
                stale.append(file)
        except OSError:
            stale.append(file)
    return stale


def outline(
    store: Store,
    paths: tuple[str, ...] = (),
    greps: tuple[str, ...] = (),
    include_tests: bool = False,
    signatures: bool = False,
) -> dict:
    """A map of the code: directories, files of a directory, or the classes
    and functions of a file, with line ranges and first docstring lines."""
    files = _outline_files(store, include_tests)
    words = [g.lower() for g in greps]
    sections: list[dict] = []
    listed: list[str] = []
    seen: set[str] = set()

    def detail(chosen: list[str]) -> None:
        for file in chosen:
            if file in seen:
                continue
            seen.add(file)
            item = _file_detail(store, file, files[file], words, signatures)
            if item:
                sections.append({"kind": "file", **item})
                listed.append(file)

    if not paths:
        if words:
            detail(sorted(files))
        else:
            dirs: dict[str, dict] = {}
            for file, entry in files.items():
                d = dirs.setdefault(
                    os.path.dirname(file) or ".",
                    {
                        "path": os.path.dirname(file) or ".",
                        "files": 0,
                        "classes": 0,
                        "functions": 0,
                        "lines": 0,
                    },
                )
                classes, functions = _counts(entry)
                d["files"] += 1
                d["classes"] += classes
                d["functions"] += functions
                d["lines"] += entry["lines"]
            sections.append({"kind": "directories", "directories": [dirs[k] for k in sorted(dirs)]})
            listed = list(files)
    for given in paths:
        rel = _relative(store, given)
        if rel in files:
            under = [rel]
        else:
            under = sorted(f for f in files if not rel or f.startswith(rel + "/"))
            if not under:
                raise SymbolNotFound(f"no indexed file or directory matches {given!r}")
        if rel in files or words:
            detail(under)
        else:
            rows = [_file_row(f, files[f]) for f in under]
            sections.append({"kind": "files", "path": rel or ".", "files": rows})
            listed += under
    return {
        "sections": sections,
        "stale": _stale(store, sorted(set(listed))),
        "indexed_at": store.indexed_at(),
    }
