import json
import sys
from pathlib import Path

from click.testing import CliRunner

from code_behaved.bench.cli import main
from code_behaved.bench.mine import mine
from code_behaved.bench.run import METHODS, prepare, report, run
from code_behaved.bench.tasks import REGIMES


def quiet(_: str) -> None:
    pass


def test_prepare_run_report(history: Path, tmp_path: Path):
    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    statuses = prepare(tasks, workdir, python=sys.executable, echo=quiet)
    assert statuses[0]["traced"] and statuses[0]["traces"] == 1
    assert prepare(tasks, workdir, python=sys.executable, echo=quiet) == statuses  # cached
    ws = workdir / "proj" / tasks[0].base_commit[:12]
    assert not (ws / ".code-behaved" / "trace.jsonl").exists()  # ingested, then dropped

    rows = run(tasks, workdir)
    [task] = [r for r in rows if r["kind"] == "task"]
    # gold is parse (run by test_total) and Store (never run)
    assert task["gold"] == 2 and task["gold_executed"] == 0.5 and task["unreachable"] == 0
    results = [r for r in rows if r["kind"] == "result"]
    assert len(results) == len(REGIMES) * len(METHODS)
    weights = [r for r in rows if r["kind"] == "weights"]
    assert {w["regime"] for w in weights} == set(REGIMES)  # one task: a single fold
    reach = [r for r in rows if r["kind"] == "reach"]
    assert len(reach) == len(REGIMES)
    assert set(reach[0]["graphs"]) == {
        "static",
        "class",
        "file",
        "inherit",
        "cochange",
        "observed",
        "npmi",
        "npmi top5",
    }
    assert all(set(r["gold_ranks"]) == {"pkg.core:Store", "pkg.core:parse"} for r in results)

    text = report(rows)
    assert "**1 tasks**" in text and "### Query: masked" in text
    assert "- bm25+npmi:" in text  # paired against bm25
    assert "| npmi top5 |" in text  # reach diagnostic
    assert "Fusion weights learned by bm25+fusion-cv" in text


def test_untraced_workspaces_skip_dynamic_methods(history: Path, tmp_path: Path):
    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    prepare(tasks, workdir, trace=False, echo=quiet)
    rows = run(tasks, workdir)
    assert {r["method"] for r in rows if r["kind"] == "result"} == {
        "grep",
        "bm25",
        "bm25+static",
        "bm25+fusion-structure",  # structure needs no traces
        "bm25+fusion-history",  # nor does git history
    }
    assert not [r for r in rows if r["kind"] == "reach"]


def test_cli(history: Path, tmp_path: Path):
    workdir, tasks, results = str(tmp_path / "work"), tmp_path / "t.jsonl", tmp_path / "r.jsonl"
    runner = CliRunner()

    def invoke(*args: str) -> str:
        result = runner.invoke(main, [*args, "--workdir", workdir], catch_exceptions=False)
        assert result.exit_code == 0, result.output
        return result.output

    assert "2 matching commits -> 1 tasks" in invoke("mine", str(history), "-o", str(tasks))
    assert "1 workspaces ready, 1 traced" in invoke(
        "prepare", str(tasks), "--python", sys.executable
    )
    invoke("run", str(tasks), "-o", str(results), "-m", "bm25", "-r", "title")
    rows = [json.loads(line) for line in results.read_text().splitlines()]
    assert {r.get("method") for r in rows if r["kind"] == "result"} == {"bm25"}
    out = runner.invoke(main, ["report", str(results)]).output
    assert "### Query: title" in out


def test_prepare_in_parallel(history: Path, tmp_path: Path):
    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    statuses = prepare(tasks, workdir, python=sys.executable, jobs=2, keep_traces=True, echo=quiet)
    assert statuses[0]["traced"]
    ws = workdir / "proj" / tasks[0].base_commit[:12]
    assert (ws / ".code-behaved" / "trace.jsonl").exists()


def test_a_retrace_that_dies_keeps_the_traces(history: Path, tmp_path: Path, monkeypatch):
    """A killed run (out of memory) writes no trace: the workspace stays traced
    as it was, and is traced again with its layers next time."""
    from code_behaved.bench import run as bench

    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    [before] = prepare(tasks, workdir, python=sys.executable, echo=quiet)
    monkeypatch.setattr(bench, "run_pytest", lambda *args, **kwargs: -9)
    [after] = prepare(tasks, workdir, python=sys.executable, layers=("lines",), echo=quiet)
    assert after["traced"] and after["traces"] == before["traces"]
    assert after["retrace_exit"] == -9 and not after.get("layers")
    monkeypatch.undo()
    [again] = prepare(tasks, workdir, python=sys.executable, layers=("lines",), echo=quiet)
    assert again["layers"] == ["lines"] and "retrace_exit" not in again
