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
