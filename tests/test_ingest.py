import json
from pathlib import Path

from code_behaved.graph import build
from code_behaved.store import Store


def edge(store: Store, source: str, target: str):
    return store.conn.execute(
        "SELECT * FROM edges WHERE source = ? AND target = ? AND type = 'calls'",
        (source, target),
    ).fetchone()


def test_ingest_native_cgr_trace(toyrepo: Path, tmp_path: Path):
    """A `pytest --cgr-trace` file: foreign repo_root, no workload_counts."""
    build.index(toyrepo)

    def frame(rel, qualname, line):
        return {"path": f"/elsewhere/checkout/{rel}", "qualname": qualname, "line": line}

    rows = [
        {
            "kind": "header",
            "version": 1,
            "language": "python",
            "repo_root": "/elsewhere/checkout",
            "tracer": "cgr-trace",
            "sampled": False,
        },
        {
            "kind": "call",
            "caller": frame("toypkg/registry.py", "dispatch", 26),
            "callee": frame("toypkg/registry.py", "double", 16),
            "count": 4,
            "workloads": ["t::a", "t::b"],
            "receiver_types": [],
        },
        {
            "kind": "call",
            "caller": frame("toypkg/api.py", "run_pipeline.<locals>.<lambda>", 12),
            "callee": frame("toypkg/helpers.py", "log", 6),
            "count": 1,
            "workloads": ["t::a"],
            "receiver_types": [],
        },
        {
            "kind": "call",
            "caller": {"path": "/usr/lib/python3.12/heapq.py", "qualname": "x", "line": 1},
            "callee": frame("toypkg/ranking.py", "weight", 6),
            "count": 1,
            "workloads": [],
            "receiver_types": [],
        },
    ]
    trace = tmp_path / "cgr-trace.jsonl"
    trace.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    report = build.ingest(toyrepo, trace)
    assert report.traces == 2 and report.skipped["outside repository"] == 1
    s = Store.open(toyrepo)
    e = edge(s, "toypkg.registry:dispatch", "toypkg.registry:double")
    assert e["dyn_count"] == 4 and e["workload_count"] == 2
    # lambda frames fold onto their enclosing function
    assert edge(s, "toypkg.api:run_pipeline", "toypkg.helpers:log")["dyn_count"] == 1
    s.close()
