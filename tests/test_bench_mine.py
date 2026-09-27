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


def test_swebench_patch_lines():
    from code_behaved.bench.swebench import parse_patch

    patch = textwrap.dedent(
        """\
        diff --git a/pkg/core.py b/pkg/core.py
        --- a/pkg/core.py
        +++ b/pkg/core.py
        @@ -1,5 +1,6 @@
         def parse(text):
        -    return text.split(",")
        +    parts = text.split(",")
        +    return [p.strip() for p in parts]
         
         
         def total(text):
        @@ -9,3 +10,4 @@ class Store:
             LIMIT = 10
         
        +    EXTRA = 1
             def add(self, x):
        """
    )
    [change] = parse_patch(patch)
    assert change.old_path == change.new_path == "pkg/core.py"
    # line 2 replaced; a line inserted after old line 10; context never counts
    assert change.old_ranges == [(2, 1), (10, 0)]
    assert change.new_ranges == [(2, 2), (12, 1)]


def test_swebench_instance_to_task(history: Path, tmp_path: Path):
    import json
    import subprocess

    from code_behaved.bench.swebench import image, repo_name, to_task

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(history), *args], capture_output=True, text=True, check=True
        ).stdout

    fix = git("log", "--format=%H", "--grep", "^fix(core)").split()[0]
    base = git("rev-parse", f"{fix}^").strip()
    instance = {
        "repo": "acme/proj",
        "instance_id": "acme__proj-1",
        "base_commit": base,
        "patch": git("diff", base, fix, "--", "pkg"),
        "test_patch": git("diff", base, fix, "--", "tests"),
        "problem_statement": "total() fails on '1, 2'\n\nSpaces after commas break parse.",
        "FAIL_TO_PASS": json.dumps(["tests/test_core.py::TestSpaces::test_total_spaces"]),
        "PASS_TO_PASS": json.dumps(["tests/test_core.py::test_total"]),
        "version": "1.0",
    }
    task = to_task(instance, history, tmp_path / "work")
    assert task.id == "acme__proj-1" and task.repo == repo_name("acme/proj") == "acme__proj"
    assert task.gold == ["pkg.core:Store", "pkg.core:parse"]  # as mining finds from the commits
    assert task.subject == "total() fails on '1, 2'" and task.query("issue").startswith("total()")
    assert task.leaky  # the issue names parse
    assert task.pass_to_pass == ["tests/test_core.py::test_total"] and task.version == "1.0"
    assert "TestSpaces" in task.test_patch
    assert image("django__django-11099") == (
        "swebench/sweb.eval.x86_64.django_1776_django-11099:latest"
    )


def test_swebench_traced_script_and_test_names():
    from code_behaved.bench.swebench import match_tests, traced_script

    script = (
        "pip install -e .\n: '>>>>> Start Test Output'\npytest -rA tests/test_x.py\n: '>>>>> End'\n"
    )
    lines = traced_script(script).splitlines()
    assert lines[0] == "pip install -e ."  # not traced
    assert lines[2].startswith("CB_TRACE_ROOT=/testbed CB_TRACE_OUT=/cbout PYTHONPATH=/cb")
    assert lines[2].endswith("pytest -rA tests/test_x.py")
    layered = traced_script(script, ("lines", "values")).splitlines()[2]
    assert "CB_TRACE_LAYERS=lines,values " in layered and layered.endswith(lines[2][-26:])

    workloads = {
        "tests/test_x.py::test_sep",
        "tests/test_x.py::TestK::test_m",
        "tests/auth_tests/test_validators.py::UsernameValidatorsTests::test_ascii_validator",
        "sympy/core/tests/test_basic.py::test_immutable",
    }
    assert match_tests("tests/test_x.py::test_sep[model6-result6]", workloads) == {
        "tests/test_x.py::test_sep"
    }
    assert match_tests("tests/test_x.py::TestK::test_m", workloads) == {
        "tests/test_x.py::TestK::test_m"
    }
    django = "test_ascii_validator (auth_tests.test_validators.UsernameValidatorsTests)"
    assert match_tests(django, workloads) == {
        "tests/auth_tests/test_validators.py::UsernameValidatorsTests::test_ascii_validator"
    }
    assert match_tests("test_immutable", workloads) == {
        "sympy/core/tests/test_basic.py::test_immutable"
    }
    assert match_tests("A docstring, not a name.", workloads) == set()


def test_swebench_trace_cached_per_layers():
    from code_behaved.bench.swebench import traced_with

    assert not traced_with({}, ())
    assert not traced_with({"traced": False, "layers": ["lines"]}, ())
    assert traced_with({"traced": True}, ())
    assert not traced_with({"traced": True}, ("lines",))  # traced before the layers
    layered = {"traced": True, "layers": ["lines", "exceptions"]}
    assert traced_with(layered, ("lines",)) and traced_with(layered, ())
    assert not traced_with(layered, ("lines", "values"))
