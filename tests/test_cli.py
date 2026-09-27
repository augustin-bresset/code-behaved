import json
import sys
from pathlib import Path

from click.testing import CliRunner

from code_behaved.cli import main


def run(*args: str):
    return CliRunner().invoke(main, list(args), catch_exceptions=False)


def test_query_commands(traced_repo: Path):
    repo = str(traced_repo)
    tree = json.loads(run("callers", "scale", "-r", repo, "--json").output)
    assert tree["children"][0]["id"] == "toypkg.helpers:normalize"
    out = run("callees", "dispatch", "-r", repo).output
    assert "→ toypkg.registry:double  [dynamic ×3 in 1 test" in out
    assert "toypkg.helpers:scale" in run("related", "normalize", "-r", repo).output
    assert "test_run_double" in run("tests", "double", "-r", repo).output
    assert "trace_confirmed" in run("path", "test_run_double", "double", "-r", repo).output
    assert "coverage" in run("stats", "-r", repo).output


def test_ambiguous_symbol_lists_candidates(traced_repo: Path):
    result = CliRunner().invoke(main, ["callers", "area", "-r", str(traced_repo)])
    assert result.exit_code == 1
    assert "toypkg.shapes:Circle.area" in result.output


def test_missing_index(tmp_path: Path):
    result = CliRunner().invoke(main, ["stats", "-r", str(tmp_path)])
    assert result.exit_code == 1 and "code-behaved index" in result.output


def test_trace_command(toyrepo: Path):
    args = [
        "trace",
        "-r",
        str(toyrepo),
        "--python",
        sys.executable,
        "--",
        "-q",
        "-p",
        "no:cacheprovider",
    ]
    result = run(*args)
    assert "ingested" in result.output and "over 9 tests" in result.output
    assert (toyrepo / ".code-behaved" / ".gitignore").read_text() == "*\n"


def test_trace_with_layers_and_their_stats(toyrepo: Path):
    args = ["trace", "-r", str(toyrepo), "--python", sys.executable, "-l", "lines,context"]
    result = run(*args, "--", "-q", "-p", "no:cacheprovider")
    assert "with layers: lines, context" in result.output
    stats = run("stats", "-r", str(toyrepo)).output
    assert "of the static line spans" in stats and "calling contexts" in stats
    assert "return shapes" not in stats  # the values layer was not asked for
    data = json.loads(run("stats", "-r", str(toyrepo), "--json").output)
    assert set(data["layers"]) == {"lines", "context"}
    bad = CliRunner().invoke(main, ["trace", "-r", str(toyrepo), "-l", "colours"])
    assert bad.exit_code != 0 and "unknown layers" in bad.output
