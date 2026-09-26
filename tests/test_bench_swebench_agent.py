import json
import stat
from pathlib import Path

import pytest

from code_behaved.bench.swebench_agent import Sandbox, native


def test_native_test_names():
    django = "test_ascii_validator (auth_tests.test_validators.UsernameValidatorsTests)"
    assert native(django, "django/django") == (
        "auth_tests.test_validators.UsernameValidatorsTests.test_ascii_validator"
    )
    assert native("tests/test_x.py::test_y[a]", "pytest-dev/pytest") == "tests/test_x.py::test_y[a]"


@pytest.fixture
def fake_docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    log = tmp_path / "docker.log"
    script = tmp_path / "bin" / "docker"
    script.parent.mkdir()
    script.write_text(f'#!/bin/sh\necho "$@" >> {log}\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{script.parent}:{__import__('os').environ['PATH']}")
    return log


def test_sandbox_syncs_only_the_agents_changes(tmp_path: Path, fake_docker: Path):
    pristine, copy = tmp_path / "base", tmp_path / "copy"
    for root in (pristine, copy):
        (root / "pkg").mkdir(parents=True)
        (root / "pkg" / "core.py").write_text("x = 1\n")
        (root / "tests").mkdir()
        (root / "tests" / "test_core.py").write_text("old test\n")
    (copy / "tests" / "test_core.py").write_text("patched test\n")  # from the test patch
    box = Sandbox({"container": "c", "copy": str(copy), "pristine": str(pristine)})
    assert box.sync() == []  # nothing the agent wrote yet
    (copy / "pkg" / "core.py").write_text("x = 2\n")
    (copy / "pkg" / "new.py").write_text("y = 1\n")
    assert sorted(box.sync()) == ["pkg/core.py", "pkg/new.py"]
    assert box.sync() == []  # unchanged since
    assert "cp" in fake_docker.read_text() and "c:/testbed/pkg/core.py" in fake_docker.read_text()
    box.save(tmp_path / "state.json")
    assert (
        Sandbox.load(tmp_path / "state.json").synced
        == json.loads((tmp_path / "state.json").read_text())["synced"]
    )


def test_traced_runs_hand_their_output_to_the_user(tmp_path: Path, fake_docker: Path):
    import os

    state = {"container": "c", "copy": "", "pristine": "", "repo": "r", "directives": ["t.py"]}
    box = Sandbox({**state, "test_cmd": "pytest"})
    box.run([])
    assert "chown" not in fake_docker.read_text()
    box.run([], traced="suspects-1")
    last = fake_docker.read_text().splitlines()[-1]
    assert last == f"exec c chown -R {os.getuid()}:{os.getgid()} /cbout"


def test_patch_sections_rebuild_changed_files(tmp_path: Path):
    import subprocess

    from code_behaved.bench.swebench_agent import _patch_sections

    base, copy = tmp_path / "ws", tmp_path / "run" / "repo"
    for root in (base, copy):
        (root / "pkg").mkdir(parents=True)
    (base / "pkg" / "a.py").write_text("x = 1\ny = 2\n")
    (copy / "pkg" / "a.py").write_text("x = 1\ny = 3\n")
    (copy / "pkg" / "new.py").write_text("z = 0\n")
    patch = "".join(
        subprocess.run(["diff", "-u", str(old), str(new)], capture_output=True, text=True).stdout
        for old, new in (
            (base / "pkg" / "a.py", copy / "pkg" / "a.py"),
            ("/dev/null", copy / "pkg" / "new.py"),
        )
    )
    sections = dict(_patch_sections(patch))
    assert set(sections) == {"pkg/a.py", "pkg/new.py"}
    target = tmp_path / "a.py"
    target.write_text((base / "pkg" / "a.py").read_text())
    subprocess.run(["patch", "-s", str(target)], input=sections["pkg/a.py"].encode(), check=True)
    assert target.read_text() == "x = 1\ny = 3\n"
