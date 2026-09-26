import asyncio
import shutil
import sys
from pathlib import Path

import pytest

from code_behaved.graph import build
from code_behaved.render import suspects as render_suspects
from code_behaved.suspects import find_suspects
from code_behaved.tracing.runner import run_pytest

BUG = """\
from toypkg.helpers import normalize
from toypkg.registry import dispatch


def test_normalize_scales_to_one():
    assert normalize([1, 2]) == [0.5, 1.0]  # a wrong result: no crash


def test_unknown_handler():
    dispatch("nope", 1)  # crashes inside dispatch
"""


@pytest.fixture
def buggy(traced_repo: Path, tmp_path: Path) -> Path:
    """The traced toyrepo plus a failing test file (not part of the traced suite)."""
    repo = tmp_path / "repo"
    shutil.copytree(traced_repo, repo, symlinks=True)
    build.index(repo)  # re-anchor the copy's index on its own path
    out = repo / ".code-behaved" / "trace.jsonl"
    assert run_pytest(repo, out, sys.executable, ("-q", "-p", "no:cacheprovider")) == 0
    build.ingest(repo, out)
    (repo / "tests" / "test_bug.py").write_text(BUG)
    return repo


def test_suspects_of_a_wrong_result(buggy: Path):
    test = "tests/test_bug.py::test_normalize_scales_to_one"
    result = find_suspects(buggy, [test], "normalize divides by the max", python=sys.executable)
    assert result["failing"] == [test] and result["suite_traced"] == 9
    ranked = [s["id"] for s in result["suspects"]]
    assert ranked[0] == "toypkg.helpers:normalize"
    # log runs in almost every passing test: least suspect of what the test ran
    assert ranked.index("toypkg.helpers:log") > ranked.index("toypkg.helpers:scale")
    assert "ran in 1/1 failing" in render_suspects(result)


def test_suspects_of_a_crash(buggy: Path):
    test = "tests/test_bug.py::test_unknown_handler"
    result = find_suspects(buggy, [test], python=sys.executable)
    top = result["suspects"][0]
    assert top["id"] == "toypkg.registry:dispatch" and top["traceback"] == 0
    assert "raised the exception" in render_suspects(result)


def test_no_failing_test(buggy: Path):
    result = find_suspects(buggy, ["tests/test_misc.py::test_dispatch"], python=sys.executable)
    assert result["failing"] == [] and "nothing to localize" in render_suspects(result)


def test_mcp_server_tools(buggy: Path):
    from code_behaved.mcp_server import create_server

    server = create_server(buggy, python=sys.executable)
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert names == {"suspects", "callers", "callees", "tests_for"}

    def call(name: str, **arguments) -> str:
        result = asyncio.run(server.call_tool(name, arguments))
        return "\n".join(c.text for c in result.content)

    assert "test_run_double" in call("tests_for", symbol="double")
    assert "toypkg.registry:dispatch" in call("callers", symbol="double")
    assert "be more specific" in call("callers", symbol="area")
    crash = call("suspects", tests=["tests/test_bug.py::test_unknown_handler"])
    assert "toypkg.registry:dispatch" in crash.splitlines()[2]
