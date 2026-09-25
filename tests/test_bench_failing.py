import sys
from collections import Counter
from pathlib import Path

import pytest

from code_behaved.bench import failing
from code_behaved.bench import run as bench
from code_behaved.bench.failing import ochiai
from code_behaved.bench.mine import mine, workspace


def quiet(_: str) -> None:
    pass


def test_ochiai():
    scores = ochiai([{"a", "b"}, {"a"}], Counter({"b": 3}))
    assert scores["a"] == pytest.approx(1.0)  # every failing test, no passing one
    assert scores["b"] == pytest.approx(1 / (2 * (1 + 3)) ** 0.5)


def test_failing_test_regime(history: Path, tmp_path: Path):
    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    bench.prepare(tasks, workdir, python=sys.executable, echo=quiet)
    [result] = bench.reproduce(tasks, workdir, python=sys.executable, echo=quiet)
    test = result["tests"]["tests/test_core.py::TestSpaces::test_total_spaces"]
    assert test["outcome"] == "failed" and "pkg.core:parse" in test["nodes"]
    ws = workspace(workdir, "proj", tasks[0].base_commit)
    assert "TestSpaces" not in (ws / "tests" / "test_core.py").read_text()  # restored
    assert bench.reproduce(tasks, workdir, python=sys.executable, echo=quiet) == [result]

    rows = bench.run(tasks, workdir)
    [task] = [r for r in rows if r["kind"] == "task"]
    assert task["reproduced"] and task["gold_in_failing"] == 0.5  # parse runs, Store does not
    found = {(r["regime"], r["method"]): r for r in rows if r["kind"] == "result"}
    assert {m for g, m in found if g == "masked+test"} == set(failing.METHODS)
    assert ("message+test", "sbfl") not in found  # the leaky message is left out
    assert found["masked+test", "sbfl"]["gold_ranks"]["pkg.core:parse"] == 1
    text = bench.report(rows)
    assert "Failing-test regime" in text and "### Query: masked+test" in text
    assert "Paired against sbfl" in text


def test_a_fix_without_tests(history: Path, tmp_path: Path):
    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    tasks[0].fix_tests = []
    bench.prepare(tasks, workdir, python=sys.executable, echo=quiet)
    [result] = bench.reproduce(tasks, workdir, echo=quiet)
    assert result == {"exit": None, "tests": {}, "reason": "the fix adds no test"}
    [task] = [r for r in bench.run(tasks, workdir) if r["kind"] == "task"]
    assert task["reproduced"] is False
