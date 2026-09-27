"""The failing-test regime: run the tests a fix added on the code before it.

A fix usually ships the test that exposes its bug. Laid over the base commit
(test files only; the source stays as it was), that test should fail: an
execution of the bug. Its trace says what ran while things went wrong, which
is what spectrum-based fault localization and the behavioral graphs can use.
The workspace's own test files are restored afterwards.

This is the regime of a bug that comes with a way to reproduce it. The test
is written with the fix in mind, as in the fault-localization literature
(Defects4J's "triggering tests"), so it is an optimistic reproduction.
"""

from __future__ import annotations

import json
import math
import sqlite3
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

from ..graph import build
from ..graph.behavioral import TraceIndex
from ..graph.build import FrameMapper
from ..store import _LAYER_TABLES, DB_NAME, STATE_DIR, Store
from ..tracing.layers import LAYERS, layer_path
from ..tracing.records import FramePoint, failures_path, outcomes_path, read_trace
from ..tracing.runner import run_pytest
from .corpus import Corpus
from .fusion import GRAPHS, fuse, normalise, votes
from .mine import changed_files, is_test_path
from .retrieval import Retriever
from .tasks import Task
from .text import tokenize

REPRO = "repro.json"
# The index plus the fix's tests, when they were traced with layers: the layer
# spectra read both sides there, while the index keeps only the suite (the
# text-only regimes must not see the fix's tests).
REPRO_DB = "repro.db"
# With only the traceback of a crash, as a bug report would give it.
STACK_METHODS = (
    "bm25",
    "bm25+fusion-all",
    "stack",
    "bm25+stack",
    "bm25+stack+graphs",
    "sbfl",
    "bm25+sbfl",
)
# The text-signal variants of METHODS when a dense retriever is configured.
DENSE_METHODS = ("dense", "dense+fusion-all", "dense+sbfl", "dense+sbfl+graphs")
METHODS = (
    "bm25",
    "bm25+fusion-all",
    "sbfl",
    "bm25+sbfl",
    "fusion+sbfl",
    "sbfl+graphs",
    "bm25+sbfl+graphs",
)


# ---------------------------------------------------------------- reproduce


def read_repro(ws: Path) -> dict | None:
    path = ws / STATE_DIR / REPRO
    return json.loads(path.read_text()) if path.exists() else None


def reproduce(task: Task, ws: Path, python: str, layers: tuple[str, ...] = ()) -> dict:
    """Run the fix's tests on the base code under the tracer (cached, unless
    the cached run lacks some of the ``layers``)."""
    cached = read_repro(ws)
    if cached is not None and set(layers) <= set(cached.get("layers", ())):
        if not layers or (ws / STATE_DIR / REPRO_DB).exists():
            return cached
    result: dict = {"exit": None, "tests": {}}
    if not task.fix_tests:
        result["reason"] = "the fix adds no test"
    else:
        result.update(_run_fix_tests(task, ws, python, layers))
    (ws / STATE_DIR / REPRO).write_text(json.dumps(result))
    return result


def _run_fix_tests(task: Task, ws: Path, python: str, layers: tuple[str, ...]) -> dict:
    repo = Path(task.repo_path)
    overlay = [
        c.new_path
        for c in changed_files(repo, task.base_commit, task.fix_commit)
        if c.new_path and is_test_path(c.new_path)
    ]
    backups: dict[str, bytes | None] = {}
    out = ws / STATE_DIR / "repro-trace.jsonl"
    try:
        for path in overlay:
            target = ws / path
            backups[path] = target.read_bytes() if target.exists() else None
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(
                subprocess.run(
                    ["git", "-C", str(repo), "show", f"{task.fix_commit}:{path}"],
                    capture_output=True,
                    check=True,
                ).stdout
            )
        args = (*task.fix_tests, "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors")
        (ws / STATE_DIR / REPRO_DB).unlink(missing_ok=True)
        code = run_pytest(ws, out, python, args, log=ws / STATE_DIR / "repro.log", layers=layers)
        result: dict = {"exit": code, "tests": {}}
        if out.exists():
            outcomes = json.loads(outcomes_path(out).read_text())
            nodes, stacks = _nodes_per_test(ws, out)
            for nodeid in outcomes.keys() | nodes.keys():
                result["tests"][nodeid] = {
                    "outcome": outcomes.get(nodeid, "unknown"),
                    "nodes": sorted(nodes.get(nodeid, ())),
                    "stack": stacks.get(nodeid, []),
                }
            if layers:
                result["layers"] = list(_ingest_into_copy(ws, out, set(outcomes)))
        return result
    finally:
        for path, data in backups.items():
            if data is None:
                (ws / path).unlink(missing_ok=True)
            else:
                (ws / path).write_bytes(data)
        for path in (out, outcomes_path(out), failures_path(out)):
            path.unlink(missing_ok=True)
        for layer in LAYERS:
            layer_path(out, layer).unlink(missing_ok=True)


def _ingest_into_copy(ws: Path, trace: Path, tests: set[str]) -> tuple[str, ...]:
    """Ingest the fix's tests, layers included, into a copy of the index
    (``REPRO_DB``). Returns the layers stored."""
    db = ws / STATE_DIR / REPRO_DB
    src, conn = sqlite3.connect(ws / STATE_DIR / DB_NAME), sqlite3.connect(db)
    # A test the fix changed ran in the suite already: its two runs must not add up.
    per_test = ("trace_edge_rows", *(t for t in _LAYER_TABLES if t.startswith("trace_")))
    try:
        src.backup(conn)
        with conn:
            marks = ",".join("?" * len(tests))
            ids = f"SELECT id FROM traces WHERE name IN ({marks})"
            for table in per_test:
                conn.execute(f"DELETE FROM {table} WHERE trace_id IN ({ids})", sorted(tests))
            conn.execute(f"DELETE FROM traces WHERE id IN ({ids})", sorted(tests))
    finally:
        src.close()
        conn.close()
    return build.ingest(ws, trace, append=True, db=db).layers


def _nodes_per_test(ws: Path, trace: Path) -> tuple[dict[str, set[str]], dict[str, list[str]]]:
    """Nodes each test ran, and each failing test's stack as node ids
    (outermost first; frames outside the project dropped)."""
    store = Store.open(ws)
    try:
        header, records = read_trace(trace)
        resolve = FrameMapper(ws.resolve(), store, header.repo_root)
        nodes: dict[str, set[str]] = defaultdict(set)
        for record in records:
            ends = {resolve(record.caller), resolve(record.callee)} - {None}
            for workload in record.per_workload():
                nodes[workload] |= ends
        stacks: dict[str, list[str]] = {}
        sidecar = failures_path(trace)
        for nodeid, frames in (json.loads(sidecar.read_text()) if sidecar.exists() else {}).items():
            points = (FramePoint(str(p), str(q), int(n)) for p, q, n in frames)
            stacks[nodeid] = [nid for nid in map(resolve, points) if nid is not None]
        return nodes, stacks
    finally:
        store.close()


# --------------------------------------------------------------------- sbfl


def ochiai(failing: list[set[str]], passing: Counter[str]) -> dict[str, float]:
    """Spectrum-based fault localization: a unit run by every failing test and
    by few passing ones is suspect.
    ``ef / sqrt(failing tests * (ef + ep))`` for units some failing test ran."""
    ef: Counter[str] = Counter(u for units in failing for u in units)
    return {u: n / math.sqrt(len(failing) * (n + passing[u])) for u, n in ef.items()}


def failing_names(repro: dict) -> set[str]:
    """The fix's tests that fail on the base code."""
    return {name for name, t in repro.get("tests", {}).items() if t["outcome"] == "failed"}


class FailingTests:
    """The spectra of one task: units run by each failing test of the fix,
    and how many passing tests (the base suite, plus the fix's tests that
    already pass) run each unit."""

    def __init__(self, repro: dict, store: Store, corpus: Corpus) -> None:
        self.layers = None  # a LayerSpectra, when the traces have layers
        self._layer_scores: dict[str, dict[str, float]] = {}

        def units(nodes) -> set[str]:
            return {u for n in nodes if (u := corpus.unit_of(n))}

        tests = repro.get("tests", {})
        self.failing = [units(t["nodes"]) for t in tests.values() if t["outcome"] == "failed"]
        self.passing: Counter[str] = Counter()
        failed = {
            r[0] for r in store.conn.execute("SELECT id FROM traces WHERE outcome = 'failed'")
        }
        index = TraceIndex(store)
        runs: dict[str, set[int]] = defaultdict(set)
        for node, traces in index.traces_of.items():
            if unit := corpus.unit_of(node):
                runs[unit] |= traces - failed
        self.passing.update({u: len(t) for u, t in runs.items()})
        for t in tests.values():
            if t["outcome"] == "passed":
                self.passing.update(units(t["nodes"]))
        # Project units on each failing test's stack, innermost first; empty
        # when the test fails on its own assert (a wrong result, no crash).
        self.stacks = []
        for t in tests.values():
            if t["outcome"] == "failed":
                frames = [u for n in reversed(t.get("stack", [])) if (u := corpus.unit_of(n))]
                if frames:
                    self.stacks.append(list(dict.fromkeys(frames)))

    def __bool__(self) -> bool:
        return bool(self.failing) and any(self.failing)

    def executed(self) -> set[str]:
        return set().union(*self.failing) if self.failing else set()

    def scores(self) -> dict[str, float]:
        return ochiai(self.failing, self.passing)

    def layer_scores(self, layer: str) -> dict[str, float]:
        if layer not in self._layer_scores:
            self._layer_scores[layer] = self.layers.scores(layer) if self.layers else {}
        return self._layer_scores[layer]

    def crashed(self) -> bool:
        """A failing test raised inside project code: there is a traceback to read."""
        return bool(self.stacks)

    def stack_scores(self) -> dict[str, float]:
        """1 for the frame that raised, 1/2 for its caller, and so on."""
        scores: dict[str, float] = {}
        for frames in self.stacks:
            for depth, unit in enumerate(frames):
                scores[unit] = max(scores.get(unit, 0.0), 1 / (depth + 1))
        return scores


def rank_scores(retriever: Retriever, spectra: FailingTests, method: str, query: str) -> dict:
    """Scores of a failing-test method: text, spectra, and graphs seeded by either."""
    if method in ("bm25", "bm25+fusion-all", "dense", "dense+fusion-all"):
        return retriever.scores(method, query)
    if "stack" in method:
        return _stack_scores(retriever, spectra, method, query)
    if "sbfl-" in method:  # a trace layer's spectrum (layer_spectra.py)
        text, _, layer = method.partition("sbfl-")
        suspect = normalise(spectra.layer_scores(layer))
        if not text:
            return suspect
        backend = "dense" if text.startswith("dense") else "bm25"
        return _add(normalise(retriever.text_scores(backend, query)), suspect)
    suspect = normalise(spectra.scores())
    if method == "sbfl":
        return suspect
    backend = "dense" if method.startswith("dense") else "bm25"
    lexical = normalise(retriever.text_scores(backend, query))
    both = _add(lexical, suspect)
    if method in ("bm25+sbfl", "dense+sbfl"):
        return both
    if method == "fusion+sbfl":
        return _add(normalise(retriever.scores("bm25+fusion-all", query)), suspect)
    base = suspect if method == "sbfl+graphs" else normalise(both)
    if method not in ("sbfl+graphs", "bm25+sbfl+graphs", "dense+sbfl+graphs"):
        raise ValueError(f"unknown method {method!r} (expected one of {METHODS})")
    received = votes(base, retriever.graph.neighbourhoods(), GRAPHS)
    return fuse(base, received, dict.fromkeys(GRAPHS, 1.0))


def _stack_scores(retriever: Retriever, spectra: FailingTests, method: str, query: str) -> dict:
    stack = spectra.stack_scores()
    if method == "stack":
        return stack
    both = _add(normalise(retriever.bm25.scores(tokenize(query))), stack)
    if method == "bm25+stack":
        return both
    if method != "bm25+stack+graphs":
        raise ValueError(f"unknown method {method!r} (expected one of {STACK_METHODS})")
    base = normalise(both)
    return fuse(
        base, votes(base, retriever.graph.neighbourhoods(), GRAPHS), dict.fromkeys(GRAPHS, 1)
    )


def _add(a: dict[str, float], b: dict[str, float]) -> dict[str, float]:
    return {u: a.get(u, 0.0) + b.get(u, 0.0) for u in a.keys() | b.keys()}
