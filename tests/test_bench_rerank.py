import json
import sys
from pathlib import Path

import pytest

from code_behaved.bench import run as bench
from code_behaved.bench.mine import mine
from code_behaved.bench.rerank import Stage, reordered, rerank, summary


def quiet(_: str) -> None:
    pass


def test_stages():
    plain = Stage.parse("dense:30")
    assert (plain.test, plain.context, plain.regime) == (False, False, "issue")
    assert plain.name == "dense>llm@30"
    assert Stage.parse("dense:30:test").name == "dense>llm@30+test"
    spectra = Stage.parse("dense+sbfl-lines:10:context")
    assert spectra.test and spectra.context and spectra.regime == "issue+test"
    assert spectra.name == "dense+sbfl-lines>llm@10+context"
    assert Stage.parse("bm25+sbfl:5").test  # the stage uses the failing execution
    with pytest.raises(ValueError):
        Stage.parse("dense:30:graphs")


def test_reordered():
    # Numbers out of range, repeated or not numbers are ignored; the candidates
    # left out follow in their first-stage order, then the rest.
    assert reordered(["a", "b", "c"], [3, 3, 9, "x", 1], ["d"]) == ["c", "a", "b", "d"]
    assert reordered(["a", "b"], [], []) == ["a", "b"]


def test_rerank_asks_each_stage_once(history: Path, tmp_path: Path):
    workdir = tmp_path / "work"
    tasks, _ = mine(history, workdir)
    bench.prepare(tasks, workdir, python=sys.executable, layers=("lines",), echo=quiet)
    bench.reproduce(tasks, workdir, python=sys.executable, layers=("lines",), echo=quiet)
    prompts: list[str] = []

    def ask(text: str) -> dict:
        prompts.append(text)
        return {"ranking": [3, 2, 1], "cost_usd": 0.01, "input_tokens": 10, "output_tokens": 5}

    stages = [Stage.parse("bm25+sbfl-lines:3:context"), Stage.parse("bm25:3")]
    out = tmp_path / "rerank.jsonl"
    rows = rerank(tasks, workdir, stages, out, ask=ask, jobs=1, echo=quiet)
    by = {(r["task"], r["method"]): r for r in rows}
    task = tasks[0].id
    assert {m for t, m in by if t == task} == {
        "bm25+sbfl-lines", "bm25+sbfl-lines>llm@3+context", "bm25", "bm25>llm@3",
    }  # fmt: skip
    llm = by[task, "bm25+sbfl-lines>llm@3+context"]
    assert llm["regime"] == "issue+test" and llm["stage"] == "bm25+sbfl-lines"
    assert llm["cost_usd"] == 0.01 and 0 <= llm["gold_in_candidates"] <= 1
    first = by[task, "bm25+sbfl-lines"]
    moved = {g: r for g, r in llm["gold_ranks"].items() if r is not None and r <= 3}
    assert all(first["gold_ranks"][g] == 4 - r for g, r in moved.items())  # reversed

    with_context, plain = prompts
    assert "<failing_tests>" in with_context and "TestSpaces::test_total_spaces" in with_context
    assert "<test_patch>" in with_context and "+class TestSpaces" in with_context  # the fix's
    assert "note: the failing tests run it" in with_context
    assert any(line[6:7] == "!" for line in with_context.splitlines())  # a marked line
    assert "<failing_tests>" not in plain and "note:" not in plain

    again = rerank(tasks, workdir, stages, out, ask=ask, jobs=1, echo=quiet)
    assert len(prompts) == 2 and len(again) == len(rows)  # resumed: nothing asked
    assert [json.loads(line) for line in out.read_text().splitlines()] == rows

    broke = rerank(tasks, workdir, stages, tmp_path / "b.jsonl", ask=ask, max_cost=0, echo=quiet)
    assert len(prompts) == 2 and not broke  # no budget: nothing asked

    def dear(text: str) -> dict:
        prompts.append(text)
        return {"ranking": [1], "cost_usd": 1.0, "input_tokens": 1, "output_tokens": 1}

    three = [*stages, Stage.parse("bm25+sbfl:3")]
    rerank(tasks, workdir, three, tmp_path / "c.jsonl", ask=dear, jobs=1, max_cost=1.5, echo=quiet)
    assert len(prompts) == 4  # $1, then $2 >= $1.5: the third is not asked
    text = summary(rows)
    assert "bm25+sbfl-lines>llm@3+context" in text and "against its first stage" in text
