import json
import os
import sys
import time
from pathlib import Path

from click.testing import CliRunner

from code_behaved.cli import main
from code_behaved.graph import build
from code_behaved.store import Store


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


def test_outline(toyrepo: Path):
    build.index(toyrepo)
    repo = str(toyrepo)

    top = run("outline", "-r", repo).output
    assert "toypkg/  6 files  3 classes" in top
    assert "tests" not in top and "toypkg/shapes.py" not in top

    listing = run("outline", "toypkg", "-r", repo).output
    assert "toypkg/shapes.py  35 lines  3 classes  " in listing
    assert "test_" not in listing

    text = run("outline", "toypkg/shapes.py", "-r", repo).output.splitlines()
    assert text[0] == "toypkg/shapes.py  (35 lines)"
    assert text[1] == "  class Shape  L4-17"
    assert text[2] == "    __init__  L5-7"
    assert "  class Circle  L20-26" in text

    ranking = run("outline", str(toyrepo / "toypkg" / "ranking.py"), "-r", repo).output
    assert "  def make_counter  L10-18" in ranking
    assert "increment" not in ranking  # nested functions are not listed

    sigs = run("outline", "toypkg/helpers.py", "--signatures", "-r", repo).output
    assert "  def scale(x, factor=2)  L10-11" in sigs


def test_outline_docstrings(toyrepo: Path):
    helpers = toyrepo / "toypkg" / "helpers.py"
    helpers.write_text(
        '"""Module."""\n\n\ndef log(msg):\n    """Print a message.\n\n    More.\n    """\n\n\n'
        f'@staticmethod\ndef scale(x):\n    """{"x" * 100}"""\n'
    )
    build.index(toyrepo)
    out = run("outline", "toypkg/helpers.py", "-r", str(toyrepo)).output.splitlines()
    assert out[1] == "  def log  L4-8  — Print a message."
    assert out[2] == f"  def scale  L11-13  — {'x' * 79}…"
    helpers.write_text("def broken(:\n")
    assert "—" not in run("outline", "toypkg/helpers.py", "-r", str(toyrepo)).output


def test_outline_grep_and_tests(toyrepo: Path):
    build.index(toyrepo)
    repo = str(toyrepo)
    out = run("outline", "--grep", "AREA", "-r", repo).output.splitlines()
    assert out[:3] == ["toypkg/shapes.py  (35 lines)", "  class Shape  L4-17", "    area  L9-10"]
    assert "  class Circle  L20-26" in out and "    area  L25-26" in out
    assert "__init__" not in "\n".join(out)
    assert run("outline", "toypkg", "--grep", "nothing", "-r", repo).output.strip() == ""
    assert "tests/test_shapes.py" not in run("outline", "--grep", "circle", "-r", repo).output
    with_tests = run("outline", "--tests", "--grep", "circle", "-r", repo).output
    assert "tests/test_shapes.py" in with_tests and "def test_circle_area" in with_tests
    assert "tests/" in run("outline", "--tests", "-r", repo).output


def test_outline_json_errors_and_staleness(toyrepo: Path):
    build.index(toyrepo)
    repo = str(toyrepo)
    data = json.loads(run("outline", "toypkg/api.py", "--json", "-r", repo).output)
    assert data["stale"] == []
    assert data["sections"][0]["items"][0]["name"] == "build_shapes"
    missing = CliRunner().invoke(main, ["outline", "nope", "-r", repo])
    assert missing.exit_code == 1 and "nope" in missing.output
    outside = CliRunner().invoke(main, ["outline", "/etc", "-r", repo])
    assert outside.exit_code == 1


def test_outline_staleness_after_reads(toyrepo: Path):
    """Reading must not hide a change: index, read, edit, outline, re-index."""
    repo = str(toyrepo)
    run("index", "-r", repo)
    run("callers", "scale", "-r", repo)
    api = toyrepo / "toypkg" / "api.py"
    later = time.time() + 10
    os.utime(api, (later, later))
    run("callers", "scale", "-r", repo)
    out = run("outline", "toypkg/api.py", "-r", repo).output
    assert out.startswith("warning: toypkg/api.py changed after the index was built")
    assert "code-behaved index" in out
    assert "warning" not in run("outline", "toypkg/helpers.py", "-r", repo).output
    # the listing of a directory warns for the files it lists
    assert "toypkg/api.py" in run("outline", "toypkg", "-r", repo).output.splitlines()[0]
    os.utime(api, (later - 100, later - 100))  # older than the next index
    time.sleep(0.01)
    run("index", "-r", repo)
    os.utime(api, (later - 200, later - 200))
    assert "warning" not in run("outline", "toypkg/api.py", "-r", repo).output


def test_outline_index_without_build_time(toyrepo: Path):
    build.index(toyrepo)
    store = Store.open(toyrepo)
    with store.conn:
        store.conn.execute("DELETE FROM meta")
    store.close()
    out = run("outline", "toypkg/api.py", "-r", str(toyrepo)).output.splitlines()
    assert out[0].startswith("warning: the index has no build time")
    assert out.count(out[0]) == 1
