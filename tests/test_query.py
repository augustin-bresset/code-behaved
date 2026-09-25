import pytest

from code_behaved import query
from code_behaved.store import Store


def test_resolve_symbol(store: Store):
    assert query.resolve_symbol(store, "normalize") == "toypkg.helpers:normalize"
    assert query.resolve_symbol(store, "Circle.area") == "toypkg.shapes:Circle.area"
    assert query.resolve_symbol(store, "helpers:scale") == "toypkg.helpers:scale"
    assert query.resolve_symbol(store, "toypkg.helpers") == "toypkg.helpers"
    with pytest.raises(query.AmbiguousSymbol) as e:
        query.resolve_symbol(store, "area")
    assert len(e.value.candidates) == 3
    with pytest.raises(query.SymbolNotFound):
        query.resolve_symbol(store, "nope")


def ids(tree: dict) -> list[str]:
    return [c["id"] for c in tree.get("children", [])]


def test_call_tree(store: Store):
    tree = query.call_tree(store, "toypkg.helpers:scale", "callers", depth=2)
    assert ids(tree) == ["toypkg.helpers:normalize"]
    assert set(ids(tree["children"][0])) == {
        "toypkg.api:run_pipeline",
        "test_pipeline:test_normalize",
    }
    dispatch = "toypkg.registry:dispatch"
    static = ids(query.call_tree(store, dispatch, "callees", only="static"))
    dynamic = ids(query.call_tree(store, dispatch, "callees", only="dynamic"))
    assert "toypkg.registry:double" not in static and "toypkg.registry:double" in dynamic


def test_call_tree_limit(store: Store):
    tree = query.call_tree(store, "toypkg.api:run_pipeline", "callees", limit=2)
    assert len(tree["children"]) == 2 and tree["truncated"] == 3


def test_shortest_path(store: Store):
    chain = query.shortest_path(store, "test_pipeline:test_run_double", "toypkg.registry:double")
    assert [c["id"] for c in chain] == [
        "test_pipeline:test_run_double",
        "toypkg.api:run_pipeline",
        "toypkg.registry:dispatch",
        "toypkg.registry:double",
    ]
    assert chain[-1]["edge"]["resolution"] == "dynamic"
    assert query.shortest_path(store, "toypkg.helpers:scale", "toypkg.helpers:normalize") == []


def test_tests_for(store: Store):
    assert query.tests_for(store, "toypkg.registry:double") == [
        {"test": "tests/test_pipeline.py::test_run_double", "calls": 3, "outcome": "passed"}
    ]


def test_stats(store: Store):
    s = query.stats(store)
    assert s["calls"]["dynamic"] == 5
    assert s["traces"] == 9
    assert s["dynamic_only_nodes"] == 0
    assert s["coverage"]["executed"] == s["coverage"]["callables"] - 1  # Shape.area never runs
