from pathlib import Path

import pytest

from code_behaved.bench.fusion import GRAPHS, fuse, normalise, votes
from code_behaved.bench.retrieval import Retriever
from code_behaved.store import Store


def test_votes_add_up_across_seeds_and_spread_thin_over_hubs():
    graph = {"a": {"c": 1.0, "d": 1.0}, "b": {"c": 1.0}}
    received = votes({"a": 1.0, "b": 0.5}, {"g": lambda u: graph.get(u, {})}, ("g",))
    assert received["g"]["c"] == pytest.approx(1 / 2**0.5 + 0.5)  # two seeds agree
    assert received["g"]["d"] == pytest.approx(1 / 2**0.5)


def test_agreement_between_graphs_wins():
    base = {"seed": 1.0}
    both = {"x": {"one": 1.0}, "y": {"one": 1.0, "two": 1.0}}
    neighbourhoods = {g: (lambda u, g=g: both[g] if u == "seed" else {}) for g in both}
    fused = fuse(base, votes(base, neighbourhoods, ("x", "y")), {"x": 1.0, "y": 1.0})
    assert fused["one"] > fused["two"] > 0
    assert fused["one"] == pytest.approx(0.5)  # the best-voted unit gets alpha
    only_y = fuse(base, votes(base, neighbourhoods, ("x", "y")), {"x": 0.0, "y": 1.0})
    assert only_y["one"] == only_y["two"]  # a zero weight silences a graph


def test_normalise():
    assert normalise({"a": 4.0, "b": 1.0}) == {"a": 1.0, "b": 0.25}
    assert normalise({}) == {}


def test_fusion_methods(traced_repo: Path):
    store = Store.open(traced_repo)
    retriever = Retriever(traced_repo, store)
    base, received = retriever.fusion_inputs("dispatch")
    assert set(received) == set(GRAPHS) and base
    ranking = {m: retriever.ranking(m, "dispatch") for m in Retriever.METHODS}
    assert all(len(r) == len(retriever.corpus) for r in ranking.values())
    # the registry handler: no static call reaches it, the observed calls do
    double = "toypkg.registry:double"
    assert double not in received["static"] and received["observed"][double] > 0
    store.close()
