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


def ingest(repo: Path, trace_path: Path, *, append: bool = False) -> IngestReport:
    """Map every traced frame onto a graph node and store the observations.

    Frames are matched by (file -> module, normalized co_qualname). Paths are
    re-anchored from the trace header's ``repo_root``, so a trace recorded in a
    container or another checkout still lands on this repository's nodes.
    """
    repo = repo.resolve()
    store = Store.open(repo)
    report = IngestReport()
    try:
        header, records = read_trace(trace_path)
        anchors = [Path(header.repo_root)] if header.repo_root else []
        if repo not in anchors:
            anchors.append(repo)
        files = store.file_modules()
        known = {r["id"] for r in store.conn.execute("SELECT id FROM nodes")}

        dyn_nodes: dict[str, tuple[str, str, str, str, int]] = {}
        dyn_edges: Counter = Counter()
        trace_edges: Counter = Counter()
        cache: dict[FramePoint, str | None] = {}

        def resolve(point: FramePoint) -> str | None:
            if point not in cache:
                cache[point] = _frame_node(point, repo, anchors, files, dyn_nodes, report)
            return cache[point]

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
            dyn_nodes, dict(dyn_edges), dict(trace_edges), outcomes=outcomes, append=append
        )
        store.merge_dynamic()
        report.traces = store.conn.execute("SELECT COUNT(*) FROM traces").fetchone()[0]
        report.edges = len(dyn_edges)
        report.dynamic_only = sorted(n for n in dyn_nodes if n not in known)
    finally:
        store.close()
    return report


def _frame_node(
    point: FramePoint,
    repo: Path,
    anchors: list[Path],
    files: dict[str, str],
    dyn_nodes: dict[str, tuple[str, str, str, str, int]],
    report: IngestReport,
) -> str | None:
    path = Path(point.path)
    rel = None
    for anchor in anchors:
        try:
            rel = path.relative_to(anchor).as_posix()
            break
        except ValueError:
            continue
    if rel is None:
        report.skipped["outside repository"] += 1
        return None
    module = files.get(rel)
    if module is None:
        local = repo / rel
        if not local.exists():
            report.skipped["file not in repository"] += 1
            return None
        module = module_name(local)
    qualname = normalize_qualname(point.qualname)
    nid = node_id(module, qualname)
    if nid not in dyn_nodes:
        name = qualname.rpartition(".")[2] if qualname else module.rpartition(".")[2]
        dyn_nodes[nid] = (name, module, qualname, rel, point.line)
    return nid
