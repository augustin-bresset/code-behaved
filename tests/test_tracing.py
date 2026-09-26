import importlib
import json
import sys
import textwrap
from pathlib import Path

import pytest

from code_behaved.tracing.monitor import Collector
from code_behaved.tracing.records import (
    CallRecord,
    FramePoint,
    TraceHeader,
    read_trace,
    write_trace,
)

SNIPPET = """
import heapq

def weight(x):
    return abs(x)

def helper(x):
    return x + 1

def ranked(xs):
    return heapq.nsmallest(2, xs, key=weight)

def via_lambda(xs):
    return list(map(lambda x: helper(x), xs))

def gen(xs):
    return sum(helper(x) for x in xs)

class Box:
    def open(self):
        return self._inner()

    def _inner(self):
        return helper(0)
"""


@pytest.fixture
def snippet(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "snippet_mod.py").write_text(textwrap.dedent(SNIPPET))
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module("snippet_mod")
    yield tmp_path, module
    del sys.modules["snippet_mod"]


def pairs(collector: Collector) -> dict[tuple[str, str], CallRecord]:
    return {(r.caller.qualname, r.callee.qualname): r for r in collector.records()}


def run_snippet(module) -> None:
    module.ranked([3, -1, 2])
    module.via_lambda([1, 2])
    module.gen([1, 2, 3])
    module.Box().open()


def test_collector_edges(snippet):
    root, module = snippet
    with Collector(root) as collector:
        collector.set_workload("w1")
        run_snippet(module)
        collector.set_workload(None)
        module.helper(1)
    found = pairs(collector)
    # calls from a stdlib frame are attributed to the project caller
    assert ("ranked", "weight") in found
    # lambda and genexpr frames are skipped, not recorded
    assert found[("via_lambda", "helper")].count == 2
    assert found[("gen", "helper")].count == 3
    assert ("Box.open", "Box._inner") in found
    assert not any("<" in callee for _, callee in found)
    # the test module itself is out of scope, so direct calls have no caller
    assert ("test_collector_edges", "ranked") not in found
    assert found[("gen", "helper")].workload_counts == {"w1": 3}


def test_collector_can_restart(snippet):
    root, module = snippet
    with Collector(root) as first:
        module.gen([1])
    with Collector(root) as second:  # code disabled by `first` must report again
        module.gen([1])
    assert ("gen", "helper") in pairs(first)
    assert ("gen", "helper") in pairs(second)


def test_records_roundtrip(tmp_path: Path):
    a, b = FramePoint("/r/a.py", "f", 1), FramePoint("/r/a.py", "g", 5)
    records = [
        CallRecord(a, b, 3, ("t1", "t2"), workload_counts={"t1": 1, "t2": 2}),
        CallRecord(b, a, 1, ("t1",)),  # cgr-style: no per-workload counts
    ]
    path = tmp_path / "trace.jsonl"
    write_trace(path, TraceHeader(repo_root="/r"), records)
    header, read = read_trace(path)
    read = list(read)
    assert header.repo_root == "/r" and header.tracer == "code-behaved"
    assert read[0].per_workload() == {"t1": 1, "t2": 2}
    assert read[1].per_workload() == {"t1": 1}
    first = json.loads(path.read_text().splitlines()[1])
    assert set(first) >= {"kind", "caller", "callee", "count", "workloads", "receiver_types"}


def test_pytest_plugin_trace(traced_repo: Path):
    header, records = read_trace(traced_repo / ".code-behaved" / "trace.jsonl")
    found = {(r.caller.qualname, r.callee.qualname): r for r in records}
    assert found[("dispatch", "double")].workloads == ("tests/test_pipeline.py::test_run_double",)
    assert ("top_two", "weight") in found
    assert ("test_counter", "make_counter.<locals>.increment") in found


def test_outcomes_are_recorded_and_stored(toyrepo: Path):
    import sys

    from code_behaved.graph import build
    from code_behaved.store import Store
    from code_behaved.tracing.records import failures_path, outcomes_path
    from code_behaved.tracing.runner import run_pytest

    (toyrepo / "tests" / "test_broken.py").write_text(
        "from toypkg.helpers import scale\n\n"
        "def test_broken():\n    assert scale(1) == 3\n\n"
        "def test_crash():\n    from toypkg.registry import dispatch\n    dispatch('nope', 1)\n\n"
        "import pytest\n\n@pytest.mark.skip\ndef test_skipped():\n    pass\n"
    )
    build.index(toyrepo)
    out = toyrepo / ".code-behaved" / "trace.jsonl"
    assert run_pytest(toyrepo, out, sys.executable, ("-q", "-p", "no:cacheprovider")) == 1
    outcomes = json.loads(outcomes_path(out).read_text())
    assert outcomes["tests/test_broken.py::test_broken"] == "failed"
    assert outcomes["tests/test_broken.py::test_skipped"] == "skipped"
    assert outcomes["tests/test_misc.py::test_dispatch"] == "passed"
    stacks = json.loads(failures_path(out).read_text())
    crash = [qualname for _, qualname, _ in stacks["tests/test_broken.py::test_crash"]]
    assert crash[-2:] == ["test_crash", "dispatch"]  # outermost first, raised in dispatch
    assert [q for _, q, _ in stacks["tests/test_broken.py::test_broken"]][-1] == "test_broken"
    build.ingest(toyrepo, out)
    store = Store.open(toyrepo)
    stored = dict(store.conn.execute("SELECT name, outcome FROM traces"))
    store.close()
    assert stored["tests/test_broken.py::test_broken"] == "failed"


def test_a_copied_repository_traces_its_own_tests(toyrepo: Path, tmp_path: Path):
    """Stale bytecode from the original location must not hide the copy's tests."""
    import shutil
    import subprocess
    import sys

    from code_behaved.graph import build
    from code_behaved.tracing.records import read_trace
    from code_behaved.tracing.runner import run_pytest

    # A plain pytest run leaves assertion-rewritten bytecode next to the tests.
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=toyrepo,
        check=True,
        capture_output=True,
    )
    assert list((toyrepo / "tests" / "__pycache__").glob("*.pyc"))
    copy = tmp_path / "copy"
    shutil.copytree(toyrepo, copy)
    build.index(copy)
    out = copy / ".code-behaved" / "trace.jsonl"
    assert run_pytest(copy, out, sys.executable, ("-q", "-p", "no:cacheprovider")) == 0
    _, records = read_trace(out)
    assert "tests/test_misc.py::test_counter" in {w for r in records for w in r.workloads}


def test_legacy_tracer_matches_by_line_without_qualnames(toyrepo: Path, tmp_path: Path):
    """The setprofile tracer (old interpreters) and frames with only co_name."""
    import os
    import subprocess
    import sys

    from code_behaved.graph import build
    from code_behaved.store import Store

    legacy = Path(__file__).parents[1] / "src" / "code_behaved" / "tracing" / "legacy"
    out = tmp_path / "out"
    env = {**os.environ, "CB_TRACE_ROOT": str(toyrepo), "CB_TRACE_OUT": str(out)}
    env["PYTHONPATH"] = f"{legacy}{os.pathsep}{toyrepo}"
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=toyrepo, env=env, check=True, capture_output=True,
    )  # fmt: skip
    [trace] = list(out.glob("trace-*.jsonl"))
    rows = [json.loads(line) for line in trace.read_text().splitlines()]
    workloads = {w for r in rows[1:] for w in r["workloads"]}
    assert "tests/test_shapes.py::test_describe_all" in workloads and len(workloads) == 9
    for row in rows[1:]:  # what Python < 3.11 reports: no class in the name
        for end in ("caller", "callee"):
            row[end]["qualname"] = row[end]["qualname"].rpartition(".")[2]
    trace.write_text("".join(json.dumps(r) + "\n" for r in rows))
    build.index(toyrepo)
    report = build.ingest(toyrepo, trace)
    assert report.dynamic_only == [] and not report.skipped
    store = Store.open(toyrepo)
    observed = {(r[0], r[1]) for r in store.conn.execute("SELECT source, target FROM dyn_edges")}
    store.close()
    assert ("toypkg.registry:dispatch", "toypkg.registry:double") in observed
    assert ("toypkg.shapes:Shape.describe", "toypkg.shapes:Circle.area") in observed
    assert ("toypkg.ranking:top_two", "toypkg.ranking:weight") in observed
