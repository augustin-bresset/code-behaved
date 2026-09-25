import importlib
import sys
import textwrap
from pathlib import Path

import pytest

from code_behaved.parser.calls import build_static_graph
from code_behaved.schema import NodeType


def graph(root: Path):
    _, nodes, edges = build_static_graph(root)
    by_id = {n.id: n for n in nodes}
    calls = {(e.source, e.target): e.static_resolution for e in edges if e.type == "calls"}
    others = {(e.type, e.source, e.target) for e in edges if e.type != "calls"}
    return by_id, calls, others


def test_toyrepo_edges(toyrepo: Path):
    _, calls, others = graph(toyrepo)
    expected = {
        # re-export through toypkg/__init__.py with an alias
        ("test_pipeline:test_run_double", "toypkg.api:run_pipeline"): "exact",
        # `from . import helpers as h; h.normalize()`
        ("toypkg.api:run_pipeline", "toypkg.helpers:normalize"): "exact",
        ("toypkg.shapes:Circle.__init__", "toypkg.shapes:Shape.__init__"): "exact",  # super()
        ("toypkg.api:build_shapes", "toypkg.shapes:Circle.__init__"): "exact",  # constructor
        ("test_shapes:test_circle_area", "toypkg.shapes:Circle.area"): "exact",  # Circle(1).area()
        ("toypkg.shapes:Shape.describe", "toypkg.shapes:Shape.area"): "exact",  # self.area()
        ("toypkg.shapes:Shape.describe", "toypkg.shapes:Shape.label"): "exact",  # property read
        ("toypkg.shapes:Shape.describe", "toypkg.shapes:Circle.area"): "heuristic",  # override
        (
            "toypkg.api:describe_all",
            "toypkg.shapes:Shape.describe",
        ): "heuristic",  # unknown receiver
        ("toypkg.registry", "toypkg.registry:register"): "exact",  # decorator at module level
    }
    for edge, resolution in expected.items():
        assert calls.get(edge) == resolution, edge
    # registry dispatch and heapq callbacks are invisible statically
    assert ("toypkg.registry:dispatch", "toypkg.registry:double") not in calls
    assert ("toypkg.ranking:top_two", "toypkg.ranking:weight") not in calls
    assert ("inherits", "toypkg.shapes:Circle", "toypkg.shapes:Shape") in others
    assert ("imports", "toypkg.api", "toypkg.helpers") in others


def test_node_kinds(toyrepo: Path):
    nodes, _, _ = graph(toyrepo)
    assert nodes["test_misc:test_counter"].type is NodeType.TEST
    assert nodes["toypkg.shapes:Shape.describe"].type is NodeType.METHOD
    assert nodes["toypkg.ranking:make_counter.<locals>.increment"].type is NodeType.FUNCTION
    assert nodes["toypkg.api:run_pipeline"].signature == "(values, op='double')"
    assert nodes["toypkg.registry:double"].line_start == 16  # the decorator line


@pytest.fixture
def imported_toypkg(toyrepo: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(toyrepo))
    yield
    for name in [m for m in sys.modules if m == "toypkg" or m.startswith("toypkg.")]:
        del sys.modules[name]


def test_qualnames_match_runtime(toyrepo: Path, imported_toypkg):
    """Static ids must equal module:co_qualname, or traces would not map."""
    nodes, _, _ = graph(toyrepo)
    checked = 0
    for node in nodes.values():
        if not node.module.startswith("toypkg") or node.type is NodeType.MODULE:
            continue
        if "<locals>" in node.qualname:
            continue
        obj = importlib.import_module(node.module)
        for part in node.qualname.split("."):
            obj = getattr(obj, part)
        if isinstance(obj, property):
            obj = obj.fget
        runtime = obj.__qualname__ if isinstance(obj, type) else obj.__code__.co_qualname
        assert runtime == node.qualname
        checked += 1
    assert checked > 15
    ranking = importlib.import_module("toypkg.ranking")
    inner = ranking.make_counter().__code__.co_qualname
    assert f"toypkg.ranking:{inner}" in nodes


def write(root: Path, files: dict[str, str]) -> None:
    for rel, source in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(source))


def test_resolution_corner_cases(tmp_path: Path):
    write(
        tmp_path,
        {
            "app/__init__.py": "",
            "app/core/__init__.py": "from .base import *\n",
            "app/core/base.py": """
                def helper():
                    pass

                class Outer:
                    class Inner:
                        def run(self):
                            helper()
            """,
            "app/cli.py": """
                import app.core.base as b
                from .. import app as _unused  # beyond top-level: ignored
                from .core import helper

                def main(helper_arg):
                    helper()
                    b.Outer.Inner().run()
                    b.helper()

                def shadowed(helper):
                    helper()
            """,
            "tests/test_cli.py": """
                from app.cli import main

                class TestMain:
                    def test_main(self):
                        main(None)

                    def not_a_test(self):
                        pass
            """,
        },
    )
    nodes, calls, _ = graph(tmp_path)
    assert calls[("app.cli:main", "app.core.base:helper")] == "exact"  # star re-export
    assert calls[("app.cli:main", "app.core.base:Outer.Inner.run")] == "exact"
    assert ("app.cli:shadowed", "app.core.base:helper") not in calls  # parameter shadows
    assert calls[("app.core.base:Outer.Inner.run", "app.core.base:helper")] == "exact"
    assert nodes["test_cli:TestMain.test_main"].type is NodeType.TEST
    assert nodes["test_cli:TestMain.not_a_test"].type is NodeType.METHOD


def test_property_setter_keeps_getter_calls(tmp_path: Path):
    write(
        tmp_path,
        {
            "geo.py": """
                def compute():
                    return 1

                def log():
                    pass

                class Base:
                    @property
                    def size(self):
                        return compute()

                    @size.setter
                    def size(self, value):
                        log()
            """,
        },
    )
    nodes, calls, _ = graph(tmp_path)
    # getter and setter share the id `Base.size`, as their co_qualname does
    assert calls[("geo:Base.size", "geo:compute")] == "exact"
    assert calls[("geo:Base.size", "geo:log")] == "exact"
    assert (nodes["geo:Base.size"].line_start, nodes["geo:Base.size"].line_end) == (9, 11)


def test_property_reads(tmp_path: Path):
    write(
        tmp_path,
        {
            "geo.py": """
                import functools

                class Base:
                    def __init__(self):
                        self.plain = 0

                    @property
                    def size(self):
                        return 1

                    @functools.cached_property
                    def area(self):
                        return 2

                    def report(self):
                        return self.size, self.plain, self.area, self.missing

                class Child(Base):
                    @property
                    def area(self):
                        return 3

                def use(shape):
                    return Base().size, shape.area, shape.plain, Base.size
            """,
        },
    )
    _, calls, _ = graph(tmp_path)
    assert calls[("geo:Base.report", "geo:Base.size")] == "exact"
    assert calls[("geo:Base.report", "geo:Base.area")] == "exact"  # cached_property
    assert calls[("geo:Base.report", "geo:Child.area")] == "heuristic"  # override
    assert calls[("geo:use", "geo:Base.size")] == "exact"  # Base().size
    assert ("geo:use", "geo:Base.area") not in calls  # unknown receiver: not guessed
    assert not any(t.endswith(("plain", "missing")) for _, t in calls)


def test_syntax_errors_are_reported(tmp_path: Path):
    write(tmp_path, {"ok.py": "def f():\n    pass\n", "broken.py": "def (:\n"})
    project, nodes, _ = build_static_graph(tmp_path)
    assert "ok:f" in {n.id for n in nodes}
    assert len(project.errors) == 1 and "broken.py" in project.errors[0]
