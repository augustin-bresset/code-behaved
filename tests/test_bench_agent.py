import json
import stat
import sys
from pathlib import Path

import pytest

from code_behaved.bench import agent
from code_behaved.bench import run as bench
from code_behaved.bench.mine import mine

FAKE_CLAUDE = """#!/usr/bin/env python3
# Stands in for `claude -p`: fixes pkg/core.py, reports like stream-json does.
import json, os, pathlib, sys
core = pathlib.Path("pkg/core.py")
core.write_text(core.read_text().replace(
    'return text.split(",")', 'return [p.strip() for p in text.split(",")]'))
config = pathlib.Path(sys.argv[sys.argv.index("--mcp-config") + 1]).read_text()
tools = ["Read", "Edit"] + (["mcp__code-behaved__suspects"] if "code-behaved" in config else [])
print(json.dumps({"type": "system", "subtype": "init",
                  "leaked_env": sorted(k for k in os.environ if k.startswith("CLAUDE"))}))
for name in tools:
    print(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": name, "input": {}}]}}))
print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                  "total_cost_usd": 0.42, "num_turns": 5, "duration_ms": 3000,
                  "usage": {"input_tokens": 100, "output_tokens": 50,
                            "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 10}}))
"""


def quiet(_: str) -> None:
    pass


@pytest.fixture
def fake_claude(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "claude"
    script.write_text(FAKE_CLAUDE)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}:{__import__('os').environ['PATH']}")
    monkeypatch.setenv("CLAUDECODE", "1")  # must not reach the agent
    return script


def test_report_text():
    from code_behaved.bench.tasks import Task

    task = Task("r@1", "r", "/r", "f", "b", "fix(mysql)!: keep IF [CLAUDE] (#8409)", "", "", [], [])
    assert agent.report_text(task) == "keep IF (area: mysql)"


def test_agent_runs_end_to_end(history: Path, tmp_path: Path, fake_claude: Path):
    workdir, out = tmp_path / "work", tmp_path / "runs"
    tasks, _ = mine(history, workdir)
    bench.prepare(tasks, workdir, python=sys.executable, echo=quiet)
    bench.reproduce(tasks, workdir, python=sys.executable, echo=quiet)
    assert agent.select(tasks, workdir, n=5) == tasks  # reproduced, small fix
    rows = agent.run_all(tasks, workdir, out, python=sys.executable, jobs=2, echo=quiet)
    by = {r["condition"]: r for r in rows}
    for row in by.values():
        assert row["resolved"] and row["changed"] == ["pkg/core.py"] and row["touched_gold_file"]
        assert row["cost_usd"] == 0.42 and row["turns"] == 5
    assert by["tool"]["mcp_calls"] == 1 and by["baseline"]["mcp_calls"] == 0
    run_dir = out / tasks[0].id.replace("@", "_")
    first_event = json.loads((run_dir / "tool-0" / "transcript.jsonl").read_text().splitlines()[0])
    assert first_event["leaked_env"] == []  # an independent session
    assert "strip" in (run_dir / "baseline-0" / "fix.patch").read_text()
    assert not (run_dir / "baseline-0" / "repo").exists()  # copies are cleaned up
    assert agent.run_all(tasks, workdir, out, python=sys.executable, echo=quiet) == rows  # cached
    text = agent.summary(rows)
    assert "| tool | 1 | 100%" in text and "code-behaved used in 1/1 tool runs" in text


def test_localization(tmp_path: Path):
    repo = tmp_path / "repo"
    events = [
        {
            "type": "assistant",
            "message": {
                "usage": {"input_tokens": 10},
                "content": [
                    {"type": "tool_use", "name": "Read", "input": {"file_path": str(repo / "a.py")}}
                ],
            },
        },
        {
            "type": "assistant",
            "message": {
                "usage": {"input_tokens": 20},
                "content": [
                    {
                        "type": "tool_use",
                        "name": "Read",
                        "input": {"file_path": str(repo / "gold.py")},
                    }
                ],
            },
        },
        {
            "type": "assistant",
            "message": {
                "usage": {"input_tokens": 40},
                "content": [
                    {
                        "type": "tool_use",
                        "name": "Edit",
                        "input": {"file_path": str(repo / "gold.py")},
                    }
                ],
            },
        },
    ]
    transcript = tmp_path / "t.jsonl"
    transcript.write_text("\n".join(json.dumps(e) for e in events))
    assert agent.localization(transcript, repo, ["gold.py"]) == {
        "calls_to_gold_read": 2,
        "tokens_to_gold_read": 30,
        "calls_to_gold_edit": 3,
        "tokens_to_gold_edit": 70,
    }
    assert agent.localization(transcript, repo, ["other.py"])["calls_to_gold_edit"] is None


REFUSING_CLAUDE = """#!/usr/bin/env python3
import json
print(json.dumps({"type": "rate_limit_event", "rate_limit_info": {
    "status": "rejected", "resetsAt": 1790437800}}))
print(json.dumps({"type": "result", "is_error": True, "total_cost_usd": 0, "num_turns": 1,
                  "duration_ms": 10, "usage": {}, "terminal_reason": "api_error"}))
"""


def test_refused_runs_are_not_results(history: Path, tmp_path: Path, fake_claude: Path):
    workdir, out = tmp_path / "work", tmp_path / "runs"
    tasks, _ = mine(history, workdir)
    bench.prepare(tasks, workdir, python=sys.executable, echo=quiet)
    bench.reproduce(tasks, workdir, python=sys.executable, echo=quiet)
    fake_claude.write_text(REFUSING_CLAUDE)
    said: list[str] = []
    rows = agent.run_all(
        tasks, workdir, out, python=sys.executable, reps=2, jobs=1, echo=said.append
    )
    assert rows == []
    assert any("usage limit" in line for line in said)
    assert not list(out.rglob("result.json"))  # nothing cached: a rerun resumes
    fake_claude.write_text(FAKE_CLAUDE)
    rows = agent.run_all(tasks, workdir, out, python=sys.executable, reps=2, jobs=1, echo=quiet)
    assert len(rows) == 4 and all(r["resolved"] for r in rows)
