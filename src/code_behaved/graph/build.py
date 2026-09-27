"""Index a repository (static graph) and ingest runtime traces into it."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..parser.calls import build_static_graph
from ..parser.modules import module_name
from ..schema import EdgeType, node_id, normalize_qualname
from ..store import Store
from ..tracing.records import FramePoint, outcomes_path, read_trace


@dataclass
class IndexReport:
    modules: int
    nodes: int
    edges: Counter
    errors: list[str]


@dataclass
class IngestReport:
    records: int = 0
    traces: int = 0
    edges: int = 0
    skipped: Counter = field(default_factory=Counter)  # reason -> frames
    dynamic_only: list[str] = field(default_factory=list)
    layers: tuple[str, ...] = ()  # sidecar layers found and stored


def index(repo: Path) -> IndexReport:
    project, nodes, edges = build_static_graph(repo)
    store = Store.open(repo, create=True)
    try:
        store.replace_static(nodes, edges)
        store.merge_dynamic()
    finally:
        store.close()
    return IndexReport(
        modules=len(project.modules),
        nodes=len(nodes),
        edges=Counter(EdgeType(e.type).value for e in edges),
        errors=project.errors,
    )


class FrameMapper:
    """Maps runtime frames onto graph node ids: (file -> module, normalized
    co_qualname). Paths are re-anchored from the trace header's ``repo_root``,
    so a trace recorded in a container or another checkout still lands on this
    repository's nodes. Frames with no static node are collected in
    ``dyn_nodes``; unmappable ones are counted in ``skipped``."""

    def __init__(self, repo: Path, store: Store, repo_root: str = "") -> None:
        self.repo = repo
        self.anchors = [Path(repo_root)] if repo_root else []
        if repo not in self.anchors:
            self.anchors.append(repo)
        self.files = store.file_modules()
        # Interpreters before 3.11 have no co_qualname (a method is just its
        # name): such frames are matched by file and first line instead.
        self.known: set[str] = set()
        self.at_line: dict[tuple[str, int], str] = {}
        for r in store.conn.execute(
            "SELECT id, file, line_start FROM nodes WHERE type != 'module' AND dynamic_only = 0"
        ):
            self.known.add(r[0])
            self.at_line[r[1], r[2]] = r[0]
        self.dyn_nodes: dict[str, tuple[str, str, str, str, int]] = {}
        self.skipped: Counter = Counter()
        self._cache: dict[FramePoint, str | None] = {}

    def __call__(self, point: FramePoint) -> str | None:
        if point not in self._cache:
            self._cache[point] = self._map(point)
        return self._cache[point]

    def _map(self, point: FramePoint) -> str | None:
        path = Path(point.path)
        rel = None
        for anchor in self.anchors:
            try:
                rel = path.relative_to(anchor).as_posix()
                break
            except ValueError:
                continue
        if rel is None:
            self.skipped["outside repository"] += 1
            return None
        module = self.files.get(rel)
        if module is None:
            local = self.repo / rel
            if local.exists():
                module = module_name(local)
            else:  # e.g. a test file added after indexing: kept, named by its path
                module = rel.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        qualname = normalize_qualname(point.qualname)
        nid = node_id(module, qualname)
        if qualname and nid not in self.known and (rel, point.line) in self.at_line:
            return self.at_line[rel, point.line]
        if nid not in self.dyn_nodes:
            name = qualname.rpartition(".")[2] if qualname else module.rpartition(".")[2]
            self.dyn_nodes[nid] = (name, module, qualname, rel, point.line)
        return nid


def ingest(
    repo: Path, trace_path: Path, *, append: bool = False, db: Path | None = None
) -> IngestReport:
    """Map every traced frame onto a graph node and store the observations,
    with the layer sidecars next to the trace (into the copy ``db`` of the
    index, when given)."""
    from .layers import ingest_layers

    repo = repo.resolve()
    store = Store.open(repo, db=db)
    report = IngestReport()
    try:
        header, records = read_trace(trace_path)
        resolve = FrameMapper(repo, store, header.repo_root)
        known = {r["id"] for r in store.conn.execute("SELECT id FROM nodes")}
        dyn_edges: Counter = Counter()
        trace_edges: Counter = Counter()
        for record in records:
            report.records += 1
            source, target = resolve(record.caller), resolve(record.callee)
            if source is None or target is None:
                continue
            dyn_edges[source, target] += record.count
            for workload, n in record.per_workload().items():
                trace_edges[workload, source, target] += n

        sidecar = outcomes_path(trace_path)
        outcomes = json.loads(sidecar.read_text()) if sidecar.exists() else None
        store.replace_dynamic(
            resolve.dyn_nodes, dict(dyn_edges), dict(trace_edges), outcomes=outcomes, append=append
        )
        store.merge_dynamic()
        report.layers = ingest_layers(store, trace_path, resolve).layers
        report.traces = store.conn.execute("SELECT COUNT(*) FROM traces").fetchone()[0]
        report.edges = len(dyn_edges)
        report.skipped = resolve.skipped
        report.dynamic_only = sorted(n for n in resolve.dyn_nodes if n not in known)
    finally:
        store.close()
    return report
