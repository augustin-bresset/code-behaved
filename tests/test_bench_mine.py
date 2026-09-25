import subprocess
import textwrap
from pathlib import Path

import pytest

from code_behaved.bench.mine import (
    FileChange,
    gold_units,
    mask_identifiers,
    mine,
    parse_diff,
)
from code_behaved.bench.tasks import read_tasks, write_tasks
from code_behaved.parser.symbols import Project

CORE_V1 = """\
def parse(text):
    return text.split(",")


def total(text):
    return sum(int(x) for x in parse(text))


class Store:
    LIMIT = 10

    def add(self, x):
        return x
"""

CORE_V2 = CORE_V1.replace(
    'return text.split(",")', 'return [p.strip() for p in text.split(",")]'
).replace("LIMIT = 10", "LIMIT = 20")

TESTS_V1 = """\
from pkg.core import total


def test_total():
    assert total("1,2") == 3
"""

TESTS_V2 = (
    TESTS_V1
    + """

class TestSpaces:
    def test_total_spaces(self):
        assert total("1, 2") == 3
"""
)


def commit(repo: Path, files: dict[str, str], message: str) -> None:
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    run = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*run, "add", "-A"], check=True, capture_output=True)
    subprocess.run([*run, "commit", "-q", "-m", message], check=True, capture_output=True)


@pytest.fixture
def history(tmp_path: Path) -> Path:
    repo = tmp_path / "proj"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    commit(
        repo,
        {"pkg/__init__.py": "", "pkg/core.py": CORE_V1, "tests/test_core.py": TESTS_V1},
        "feat: parse and total",
    )
    commit(
        repo,
        {"pkg/core.py": CORE_V2, "tests/test_core.py": TESTS_V2},
        "fix(core): parse keeps spaces, so total() fails on '1, 2'\n\n"
        "`parse` now strips each item; Store.LIMIT goes to 20.",
    )
    commit(repo, {"README.md": "hi\n"}, "fix: typo in the readme")
    return repo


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
