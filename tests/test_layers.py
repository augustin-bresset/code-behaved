import importlib
import json
import sys
import textwrap
from pathlib import Path

import pytest

from code_behaved.tracing.layers import LAYERS, layer_path, read_layer, summarize
from code_behaved.tracing.monitor import Collector

SNIPPET = """
def parse(x):
    if x < 0:
        raise ValueError("negative")
    return [x] * x


def safe(x):
    try:
        return parse(x)
    except ValueError:
        return None


def outer(x):
    return safe(x) or parse(abs(x))


def fact(n):
    return 1 if n <= 1 else n * fact(n - 1)
"""


@pytest.fixture
def traced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """The snippet run under every layer: outer(2) and fact(4) in t1, outer(-3) in t2."""
    (tmp_path / "layered_mod.py").write_text(textwrap.dedent(SNIPPET))
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module("layered_mod")
    collector = Collector(tmp_path, LAYERS)
    with collector:
        collector.set_workload("t1")
        module.outer(2)
        module.fact(4)
        collector.set_workload("t2")
        module.outer(-3)
        collector.set_workload(None)
    out = tmp_path / "trace.jsonl"
    collector.write(out)
    del sys.modules["layered_mod"]
    return out


def by_name(data: dict, key: str) -> dict:
    """{test: {qualname: value}} from a sidecar's {test: {code index: value}}."""
    names = [q for _, q, _ in data["codes"]]
    return {t: {names[int(c)]: v for c, v in per.items()} for t, per in data[key].items()}


def test_summarize():
    assert [summarize(v) for v in (None, True, -2, 0.0, float("nan"), "", [1], {1: 2, 3: 4})] == [
        "None", "bool:true", "int:neg", "float:zero", "float:nan",
        "str:empty", "list:one", "dict:few",
    ]  # fmt: skip
    assert summarize(range(20)) == "type:range" and summarize(list(range(20))) == "list:many"


def test_unknown_layer():
    with pytest.raises(ValueError, match="unknown trace layers"):
        Collector(Path("."), ("lines", "colours"))


def test_no_layer_no_sidecar(tmp_path: Path):
    collector = Collector(tmp_path)
    collector.write(tmp_path / "trace.jsonl")
    assert not list(tmp_path.glob("trace.*.json"))


def test_lines_and_branches_per_test(traced: Path):
    data = read_layer(traced, "lines")
    lines = by_name(data, "lines")
    assert lines["t1"]["parse"] == [3, 5]  # the `if` did not raise
    assert lines["t2"]["parse"] == [3, 4, 5]  # raised once, returned once
    assert lines["t2"]["safe"] == [9, 10, 11, 12]
    arcs = by_name(data, "arcs")
    assert [3, 5] in arcs["t1"]["parse"] and [3, 4] not in arcs["t1"]["parse"]
    assert [3, 4] in arcs["t2"]["parse"]


def test_exceptions_raised_handled_unwound(traced: Path):
    seen = by_name(read_layer(traced, "exceptions"), "exceptions")
    assert "t1" not in seen
    assert seen["t2"]["parse"] == {"ValueError": [1, 0, 1]}  # raised, propagated out
    assert seen["t2"]["safe"] == {"ValueError": [1, 1, 0]}  # came in from parse, caught


def test_return_values(traced: Path):
    values = by_name(read_layer(traced, "values"), "values")
    assert values["t1"]["fact"] == {"int:pos": 4}
    assert values["t2"]["safe"] == {"None": 1}  # only the failing path returns None
    assert values["t1"]["safe"] == {"list:few": 1}


def test_calling_contexts(traced: Path):
    data = read_layer(traced, "context")
    names = [q for _, q, _ in data["codes"]]

    def path(ctx: int) -> tuple[str, ...]:
        out = []
        while ctx > 0:
            parent, code = data["contexts"][ctx]
            out.append(names[code])
            ctx = parent
        return tuple(reversed(out))

    counts = {t: {path(int(c)): n for c, n in per.items()} for t, per in data["counts"].items()}
    assert counts["t1"][("outer", "safe", "parse")] == 1
    assert counts["t1"][("fact",)] == 4  # recursion stays in one context
    assert counts["t2"][("outer", "parse")] == 1  # the fallback path, only in t2


def test_contexts_keep_the_last_callers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Call strings are k-limited: a function's context is itself and its
    last k - 1 callers, whatever the test above them, so contexts recur
    across tests."""
    (tmp_path / "chain_mod.py").write_text(
        "def a():\n    return b()\n\n\ndef b():\n    return c()\n\n\n"
        "def c():\n    return d()\n\n\ndef d():\n    return 1\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    module = importlib.import_module("chain_mod")
    collector = Collector(tmp_path, ("context",), context_depth=2)
    with collector:
        collector.set_workload("t")
        module.a()
        collector.set_workload("u")
        module.c()
        collector.set_workload(None)
    out = tmp_path / "trace.jsonl"
    collector.write(out)
    del sys.modules["chain_mod"]
    data = read_layer(out, "context")
    names = [q for _, q, _ in data["codes"]]

    def path(ctx: int) -> tuple[str, ...]:
        parent, code = data["contexts"][ctx]
        return (*path(parent), names[code]) if parent else (names[code],)

    per_test = {t: {path(int(c)) for c in per} for t, per in data["counts"].items()}
    assert per_test["t"] == {("a",), ("a", "b"), ("b", "c"), ("c", "d")}
    assert ("c", "d") in per_test["u"]  # the same context, reached from another test


def test_call_order(traced: Path):
    data = read_layer(traced, "order")
    names = [q for _, q, _ in data["codes"]]
    runs = {t: [(names[c], n) for c, n in s["runs"]] for t, s in data["sequences"].items()}
    assert runs["t1"] == [("outer", 1), ("safe", 1), ("parse", 1), ("fact", 4)]
    assert runs["t2"] == [("outer", 1), ("safe", 1), ("parse", 2)]
    assert data["sequences"]["t1"]["total"] == 7 and not data["sequences"]["t1"]["truncated"]


def test_pytest_run_with_layers(toyrepo: Path):
    from code_behaved.tracing.runner import run_pytest

    out = toyrepo / ".code-behaved" / "trace.jsonl"
    args = ("-q", "-p", "no:cacheprovider", "tests/test_misc.py")
    assert run_pytest(toyrepo, out, sys.executable, args, layers=("lines", "values")) == 0
    assert layer_path(out, "lines").exists() and not layer_path(out, "order").exists()
    values = json.loads(layer_path(out, "values").read_text())
    names = [q for _, q, _ in values["codes"]]
    per_test = {
        names[int(c)]: v for c, v in values["values"]["tests/test_misc.py::test_dispatch"].items()
    }
    assert per_test["negate"] == {"int:neg": 1}


ERRORS_TEST = """\
from toypkg.registry import dispatch


def lookup(name):
    try:
        return dispatch(name, 1)
    except KeyError:
        return None


def test_missing_handler():
    assert lookup("nope") is None


def test_broken():
    assert dispatch("double", 2) == 5
"""


def comparable(trace: Path, layer: str) -> dict:
    """A sidecar keyed by names rather than indexes, for the two tracers."""
    data = read_layer(trace, layer)
    names = [q for _, q, _ in data["codes"]]
    if layer == "context":

        def path(ctx: int) -> tuple[str, ...]:
            out = []
            while ctx > 0:
                parent, code = data["contexts"][ctx]
                out.append(names[code])
                ctx = parent
            return tuple(reversed(out))

        return {(t, path(int(c))): n for t, per in data["counts"].items() for c, n in per.items()}
    if layer == "order":
        return {t: [(names[c], n) for c, n in s["runs"]] for t, s in data["sequences"].items()}
    key = {"lines": "lines", "exceptions": "exceptions", "values": "values"}[layer]
    return {(t, names[int(c)]): v for t, per in data[key].items() for c, v in per.items()}


def test_legacy_tracer_records_the_same_layers(toyrepo: Path, tmp_path: Path):
    """The settrace tracer of old interpreters and the sys.monitoring collector
    agree on every layer but the arcs (branch events there, jumps between
    lines here), and both keep the failing test's traceback."""
    import os
    import subprocess

    from code_behaved.tracing.records import failures_path
    from code_behaved.tracing.runner import run_pytest

    (toyrepo / "tests" / "test_errors.py").write_text(ERRORS_TEST)
    quiet = ("-q", "-p", "no:cacheprovider")
    out = toyrepo / ".code-behaved" / "trace.jsonl"
    assert run_pytest(toyrepo, out, sys.executable, quiet, layers=LAYERS) == 1
    legacy = Path(__file__).parents[1] / "src" / "code_behaved" / "tracing" / "legacy"
    legacy_out = tmp_path / "legacy"
    env = {
        **os.environ,
        "CB_TRACE_ROOT": str(toyrepo),
        "CB_TRACE_OUT": str(legacy_out),
        "CB_TRACE_LAYERS": ",".join(LAYERS),
        "PYTHONPATH": f"{legacy}{os.pathsep}{toyrepo}",
        "PYTHONPYCACHEPREFIX": str(tmp_path / "pycache"),
    }
    subprocess.run([sys.executable, "-m", "pytest", *quiet], cwd=toyrepo, env=env, check=False)
    [trace] = legacy_out.glob("trace-*.jsonl")
    for layer in LAYERS:
        assert comparable(trace, layer) == comparable(out, layer), layer
    errors = comparable(trace, "exceptions")
    assert errors["tests/test_errors.py::test_missing_handler", "lookup"] == {"KeyError": [1, 1, 0]}
    stacks = json.loads(failures_path(trace).read_text())
    assert list(stacks) == ["tests/test_errors.py::test_broken"]
    assert "tests/test_errors.py::test_broken" in json.loads(failures_path(out).read_text())


def test_encodings_roundtrip():
    from code_behaved.graph.layers import (
        decode_lines,
        decode_pairs,
        decode_runs,
        encode_lines,
        encode_pairs,
        encode_runs,
    )

    lines = [10, 11, 17, 109]
    blob = encode_lines(lines, 10)
    assert len(blob) == 13 and decode_lines(blob, 10) == lines
    pairs = [(12, 10), (11, 40000)]
    assert decode_pairs(encode_pairs(pairs[:1], 10), 10) == pairs[:1]
    assert encode_pairs(pairs[:1], 10)[:1] == b"h"
    assert decode_pairs(encode_pairs(pairs, 10), 10) == pairs  # widened to int32
    assert decode_runs(encode_runs([(3, 1), (7, 250)])) == [(3, 1), (7, 250)]
    with pytest.raises(ValueError):
        encode_lines([9], 10)


def test_layers_are_stored_against_the_graph(toyrepo: Path):
    from code_behaved.graph import build
    from code_behaved.graph.layers import LAYER_TABLES, read_contexts, read_lines, read_order
    from code_behaved.store import Store
    from code_behaved.tracing.runner import run_pytest

    (toyrepo / "tests" / "test_errors.py").write_text(ERRORS_TEST)
    build.index(toyrepo)
    out = toyrepo / ".code-behaved" / "trace.jsonl"
    run_pytest(toyrepo, out, sys.executable, ("-q", "-p", "no:cacheprovider"), layers=LAYERS)
    report = build.ingest(toyrepo, out)
    assert report.layers == LAYERS
    store = Store.open(toyrepo)
    try:
        test = "tests/test_misc.py::test_dispatch"
        stored = {(t, n): ls for t, n, ls, _ in read_lines(store)}
        sidecar = comparable(out, "lines")
        assert stored[test, "toypkg.registry:dispatch"] == sidecar[test, "dispatch"]
        paths = set(read_contexts(store).values())
        assert (
            "test_misc:test_dispatch",
            "toypkg.registry:dispatch",
            "toypkg.registry:negate",
        ) in paths
        assert [n for n, _ in read_order(store)[test]] == [
            "test_misc:test_dispatch",
            "toypkg.registry:dispatch",
            "toypkg.helpers:log",
            "toypkg.registry:negate",
        ]
        errors = store.conn.execute(
            """SELECT s.node, e.raised, e.handled, e.unwound FROM trace_exceptions e
               JOIN symbols s ON s.id = e.symbol WHERE e.exception = 'KeyError'"""
        ).fetchall()
        assert {tuple(r) for r in errors} == {
            ("toypkg.registry:dispatch", 1, 0, 1),
            ("test_errors:lookup", 1, 1, 0),
        }
        symbols = dict(store.conn.execute("SELECT node, id FROM symbols"))
        rows = {t: store.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in LAYER_TABLES.values()}  # fmt: skip
    finally:
        store.close()
    build.index(toyrepo)  # re-indexing and re-ingesting keep the handles
    build.ingest(toyrepo, out)
    store = Store.open(toyrepo)
    try:
        assert dict(store.conn.execute("SELECT node, id FROM symbols")) == symbols
        again = {t: store.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                 for t in LAYER_TABLES.values()}  # fmt: skip
        assert again == rows and all(rows.values())
    finally:
        store.close()


def test_sidecars_of_several_processes_merge(toyrepo: Path, tmp_path: Path):
    """A test runner that forks writes one trace per process; merged, their
    layers equal those of a single process running every test."""
    import os
    import subprocess

    from code_behaved.tracing.layers import merge_layers

    legacy = Path(__file__).parents[1] / "src" / "code_behaved" / "tracing" / "legacy"

    def legacy_run(out: Path, *tests: str) -> None:
        env = {
            **os.environ,
            "CB_TRACE_ROOT": str(toyrepo),
            "CB_TRACE_OUT": str(out),
            "CB_TRACE_LAYERS": ",".join(LAYERS),
            "PYTHONPATH": f"{legacy}{os.pathsep}{toyrepo}",
            "PYTHONPYCACHEPREFIX": str(tmp_path / "pycache"),
        }
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests]
        subprocess.run(cmd, cwd=toyrepo, env=env, check=True, capture_output=True)

    legacy_run(tmp_path / "one", "tests/test_misc.py", "tests/test_shapes.py")
    legacy_run(tmp_path / "parts", "tests/test_misc.py")
    legacy_run(tmp_path / "parts", "tests/test_shapes.py")
    [single] = (tmp_path / "one").glob("trace-*.jsonl")
    parts = sorted((tmp_path / "parts").glob("trace-*.jsonl"))
    assert len(parts) == 2
    merged = tmp_path / "merged.jsonl"
    assert merge_layers(parts, merged) == list(LAYERS)
    for layer in LAYERS:
        assert comparable(merged, layer) == comparable(single, layer), layer
