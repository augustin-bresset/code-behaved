import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from code_behaved import levels
from code_behaved.cli import main
from code_behaved.graph import build
from code_behaved.store import Store

FILES = {
    "pkg/__init__.py": "",
    "pkg/low.py": "def leaf(x):\n    return x\n\n\ndef leaf2(x):\n    return x + 1\n",
    "pkg/mid.py": (
        "from .low import leaf\n\n\n"
        "def m1(x):\n    return leaf(x)\n\n\n"
        "def m2(x):\n    return m1(x) + 1\n\n\n"
        "def m3(x):\n    return m2(x) + 1\n\n\n"
        "def m4(x):\n    return m3(x) + 1\n"
    ),
    "pkg/top.py": (
        "from .low import leaf, leaf2\n"
        "from .mid import m1, m3, m4\n\n\n"
        "def top(x):\n    return m4(x) + m3(x) + leaf(x) + leaf2(x)\n\n\n"
        "def get(x):\n    return m1(x)\n\n\n"
        "class Num:\n"
        "    def __add__(self, other):\n        return self.add(other)\n\n"
        "    def add(self, other):\n        return leaf(other) + 1\n"
    ),
    "pkg/a.py": "from . import b\n\n\ndef ping(n):\n    return b.pong(n - 1) if n else 0\n",
    "pkg/b.py": "from . import a\n\n\ndef pong(n):\n    return a.ping(n - 1) if n else 0\n",
    "pkg/wide.py": "".join(f"def f{i}():\n    return {i}\n\n\n" for i in range(16))
    + "def hub():\n    return ["
    + ", ".join(f"f{i}()" for i in range(16))
    + "]\n",
    "tests/test_all.py": (
        "from pkg.top import top\n\n\ndef helper():\n    return top(1)\n\n\n"
        "def test_top():\n    assert helper()\n"
    ),
}


@pytest.fixture
def layered(tmp_path: Path) -> Path:
    for rel, text in FILES.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    build.index(tmp_path)
    return tmp_path


def test_levelize_folds_cycles():
    succ = {"a": {"b"}, "b": {"c"}, "c": {"b", "d"}, "d": set()}
    level, cycles = levels.levelize(["a", "b", "c", "d"], succ)
    assert level == {"d": 0, "b": 1, "c": 1, "a": 2} and cycles == [["b", "c"]]
    assert levels.band(0) == "leaf" and levels.band(4) == "mid" and levels.band(9) == "high"


def test_levels_and_flags(layered: Path):
    store = Store.open(layered)
    try:
        found = levels.compute(store)
        summary = levels.report(store, found)
    finally:
        store.close()
    level = found.level
    assert level["pkg.low:leaf"] == 0 and level["pkg.mid:m4"] == 4 and level["pkg.top:top"] == 5
    assert not any(n.startswith("test_all") for n in level)  # test code stays out
    flags = {(f.kind, f.node) for f in found.flags}
    assert ("mixed", "pkg.top:top") in flags  # m4 and m3 next to leaf and leaf2
    assert ("pass-through", "pkg.top:get") in flags
    assert ("pass-through", "pkg.top:Num.__add__") not in flags  # the operator idiom
    assert ("hub", "pkg.wide:hub") in flags
    cycles = [f for f in found.flags if f.kind == "cycle"]
    assert {tuple(f.members) for f in cycles} == {
        ("pkg.a:ping", "pkg.b:pong"),  # functions of two modules call each other
        ("pkg.a", "pkg.b"),  # and the modules import each other
    }
    assert summary["functions"] == len(level)
    assert summary["bands"]["leaf"]["functions"] == sum(v == 0 for v in level.values())


def test_levels_command(layered: Path):
    result = CliRunner().invoke(main, ["levels", "-r", str(layered)], catch_exceptions=False)
    assert "function levels" in result.output and "pass-through (2)" in result.output
    data = json.loads(
        CliRunner().invoke(main, ["levels", "-r", str(layered), "--json", "-k", "hub"]).output
    )
    assert [f["node"] for f in data["flags"]] == ["pkg.wide:hub"]
