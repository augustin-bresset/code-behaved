import textwrap
from pathlib import Path

from code_behaved.bench.mine import (
    FileChange,
    gold_units,
    mask_identifiers,
    mine,
    parse_diff,
)
from code_behaved.bench.tasks import read_tasks, write_tasks
from code_behaved.parser.symbols import Project


def test_mine_history(history: Path, tmp_path: Path):
    tasks, report = mine(history, tmp_path / "work")
    assert report.matched == 2 and report.skipped == {"no python source changed": 1}
    [task] = tasks
    assert task.id.startswith("proj@") and task.repo == "proj"
    # the class body changed outside its methods: the class itself is gold
    assert task.gold == ["pkg.core:Store", "pkg.core:parse"]
    assert task.gold_files == ["pkg/core.py"]
    assert task.fix_tests == ["tests/test_core.py::TestSpaces::test_total_spaces"]
    assert task.leaky
    assert "fix(core)" not in task.masked
    assert "`parse`" not in task.masked and "Store.LIMIT" not in task.masked
    assert "total() fails" in task.masked  # plain words stay
    base = tmp_path / "work" / "proj" / task.base_commit[:12]
    assert "text.split" in (base / "pkg" / "core.py").read_text()
    assert "strip" not in (base / "pkg" / "core.py").read_text()


def test_tasks_roundtrip(history: Path, tmp_path: Path):
    tasks, _ = mine(history, tmp_path / "work")
    write_tasks(tmp_path / "tasks.jsonl", tasks)
    assert read_tasks(tmp_path / "tasks.jsonl") == tasks
    assert tasks[0].query("title").startswith("fix(core)")
    assert "Store.LIMIT" in tasks[0].query("message")


def test_parse_diff():
    diff = textwrap.dedent(
        """\
        diff --git a/pkg/a.py b/pkg/b.py
        similarity index 90%
        rename from pkg/a.py
        rename to pkg/b.py
        --- a/pkg/a.py
        +++ b/pkg/b.py
        @@ -3 +3 @@ def f():
        -    return 1
        +    return 2
        @@ -10,0 +11,2 @@ def g():
        +    x = 1
        +    y = 2
        diff --git a/pkg/new.py b/pkg/new.py
        new file mode 100644
        --- /dev/null
        +++ b/pkg/new.py
        @@ -0,0 +1,3 @@
        +def h():
        """
    )
    renamed, created = parse_diff(diff)
    assert (renamed.old_path, renamed.new_path) == ("pkg/a.py", "pkg/b.py")
    assert renamed.old_ranges == [(3, 1), (10, 0)]
    assert renamed.new_ranges == [(3, 1), (11, 2)]
    assert created.old_path is None and created.new_path == "pkg/new.py"


def test_insertions_map_to_the_enclosing_unit(tmp_path: Path):
    (tmp_path / "m.py").write_text(
        "def f():\n    a = 1\n    return a\n\n\ndef g():\n    return 2\n"
    )
    project = Project.parse(tmp_path)

    def gold(start: int, count: int) -> tuple[list[str], int]:
        units, _, module_level = gold_units(project, [FileChange("m.py", "m.py", [(start, count)])])
        return units, module_level

    assert gold(2, 0) == (["m:f"], 0)  # a line added inside f
    assert gold(3, 0) == ([], 1)  # after f's last line: new code, not f
    assert gold(7, 1) == (["m:g"], 0)
    assert gold(4, 1) == ([], 1)  # a blank line between functions


def test_mask_identifiers():
    symbols = {"load_frames", "Loader", "cli", "timestamps"}
    text = "fix(cli): Loader.load_frames drops `the last frame`; see loadFrames and timestamps"
    masked = mask_identifiers(text, symbols)
    assert masked == "… drops …; see loadFrames and timestamps"
