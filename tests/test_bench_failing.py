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


def test_failing_test_regime_with_layers(history: Path, tmp_path: Path):
    """The fix's tests go, with their layers, into a copy of the index; the
    index keeps only the suite, which the text-only regimes see."""
    from code_behaved.store import STATE_DIR, Store

    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    [status] = bench.prepare(tasks, workdir, python=sys.executable, layers=("lines",), echo=quiet)
    assert status["layers"] == ["lines"]
    [result] = bench.reproduce(tasks, workdir, python=sys.executable, layers=("lines",), echo=quiet)
    assert result["layers"] == ["lines"]
    assert bench.reproduce(tasks, workdir, layers=("lines",), echo=quiet) == [result]  # cached
    ws = workspace(workdir, "proj", tasks[0].base_commit)
    fix_test = "tests/test_core.py::TestSpaces::test_total_spaces"
    for db, has_it in ((None, False), (ws / STATE_DIR / failing.REPRO_DB, True)):
        store = Store.open(ws, db=db)
        try:
            names = {r[0] for r in store.conn.execute("SELECT name FROM traces")}
        finally:
            store.close()
        assert "tests/test_core.py::test_total" in names and (fix_test in names) is has_it

    rows = bench.run(tasks, workdir)
    [task] = [r for r in rows if r["kind"] == "task"]
    assert "lines" in task["layers"]
    found = {(r["regime"], r["method"]): r for r in rows if r["kind"] == "result"}
    assert found["masked+test", "sbfl-lines"]["gold_ranks"]["pkg.core:parse"] == 1
    assert "- sbfl-lines: n=1; acc@1" in bench.report(rows)  # paired with the unit spectrum


def test_a_fix_without_tests(history: Path, tmp_path: Path):
    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    tasks[0].fix_tests = []
    bench.prepare(tasks, workdir, python=sys.executable, echo=quiet)
    [result] = bench.reproduce(tasks, workdir, echo=quiet)
    assert result == {"exit": None, "tests": {}, "reason": "the fix adds no test"}
    [task] = [r for r in bench.run(tasks, workdir) if r["kind"] == "task"]
    assert task["reproduced"] is False


def test_stack_scores(traced_repo: Path):
    from code_behaved.bench.corpus import Corpus
    from code_behaved.bench.failing import FailingTests
    from code_behaved.store import Store

    store = Store.open(traced_repo)
    corpus = Corpus(traced_repo, store)
    stack = [
        "test_pipeline:test_run_double",  # tests are not units
        "toypkg.api:run_pipeline",
        "toypkg.registry:dispatch",
        "toypkg.ranking:make_counter.<locals>.increment",  # folds into its function
    ]
    repro = {"tests": {"t::a": {"outcome": "failed", "nodes": stack[1:3], "stack": stack}}}
    spectra = FailingTests(repro, store, corpus)
    store.close()
    assert spectra.crashed()
    assert spectra.stack_scores() == pytest.approx(
        {
            "toypkg.ranking:make_counter": 1.0,  # raised here
            "toypkg.registry:dispatch": 1 / 2,
            "toypkg.api:run_pipeline": 1 / 3,
        }
    )


CALC = """\
def classify(x):
    if x < 0:
        return "neg"
    return "pos"


def describe(x):
    return classify(x).upper()
"""

CALC_TESTS = """\
from pkg.calc import classify, describe


def test_pos():
    assert describe(3) == "POS"


def test_zero():
    assert classify(0) == "pos"


def test_neg():
    assert describe(-1) == "NEGATIVE"
"""


def test_layer_spectra_see_the_branch_only_the_failing_test_takes(tmp_path: Path):
    """Every test runs classify, so its unit spectrum is diluted; only the
    failing test takes its `x < 0` branch, which lines and arcs single out."""
    import sys

    from code_behaved.bench.corpus import Corpus
    from code_behaved.bench.layer_spectra import LAYERS, LayerSpectra, methods
    from code_behaved.graph import build
    from code_behaved.store import Store
    from code_behaved.tracing.runner import run_pytest

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "calc.py").write_text(CALC)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text(CALC_TESTS)
    build.index(tmp_path)
    out = tmp_path / ".code-behaved" / "trace.jsonl"
    quiet = ("-q", "-p", "no:cacheprovider")
    assert run_pytest(tmp_path, out, sys.executable, quiet, layers=("lines", "values")) == 1
    build.ingest(tmp_path, out)
    store = Store.open(tmp_path)
    try:
        corpus = Corpus(tmp_path, store)
        spectra = LayerSpectra(store, corpus, {"tests/test_calc.py::test_neg"})
        assert spectra.available() == ("lines", "arcs", "values")
        units = {"pkg.calc:classify", "pkg.calc:describe"}

        def best(scores: dict[str, float]) -> str:
            return max(units, key=lambda u: scores.get(u, 0.0))

        assert best(spectra.scores("lines")) == "pkg.calc:classify"
        assert spectra.scores("arcs")["pkg.calc:classify"] == 1.0
        assert best(spectra.scores("layers")) == "pkg.calc:classify"
    finally:
        store.close()
    assert set(LAYERS) >= {"lines", "arcs"}
    assert methods(("lines",), dense=True) == (
        "sbfl-lines", "bm25+sbfl-lines", "dense+sbfl-lines",
        "sbfl-layers", "bm25+sbfl-layers", "dense+sbfl-layers",
    )  # fmt: skip
    assert methods(()) == ()
