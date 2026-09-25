from collections import Counter
from pathlib import Path

import pytest

from code_behaved.bench.corpus import Corpus, unit_id
from code_behaved.bench.metrics import bootstrap, evaluate
from code_behaved.bench.retrieval import BM25, Retriever, expand, grep_scores, rank
from code_behaved.bench.text import tokenize
from code_behaved.store import Store


def test_tokenize_splits_code_and_stems_words():
    tokens = tokenize("NPYSLoader.load_frames refuses loading the timestamps")
    assert tokens == [
        "npy",
        "loader",
        "npysloader",
        "load",
        "frame",
        "load_frames",
        "refuse",
        "load",
        "timestamp",
    ]


def test_bm25_prefers_rare_matching_terms():
    docs = {
        "a": Counter(["clock", "frame"]),
        "b": Counter(["frame", "frame", "frame"]),
        "c": Counter(["other"]),
    }
    scores = BM25(docs).scores(["clock", "frame"])
    assert max(scores, key=scores.get) == "a" and "c" not in scores


@pytest.fixture
def corpus(traced_repo: Path):
    store = Store.open(traced_repo)
    yield Corpus(traced_repo, store)
    store.close()


def test_corpus_units(corpus: Corpus):
    assert "toypkg.helpers:normalize" in corpus.units
    assert not any(uid.startswith("test_") for uid in corpus.units)  # tests are not candidates
    assert not any("<locals>" in uid for uid in corpus.units)
    assert corpus.units["toypkg.shapes:Shape"].text == "class Shape:"  # header only
    assert corpus.unit_of("toypkg.ranking:make_counter.<locals>.increment") == (
        "toypkg.ranking:make_counter"
    )
    assert unit_id("m:f.<locals>.g.<locals>.h") == "m:f"
    view = corpus.view()
    unit = view.units["toypkg.helpers:normalize"]
    assert unit.text == "" and unit.cost == corpus.units["toypkg.helpers:normalize"].cost
    assert rank(view, {"toypkg.helpers:scale": 1.0}) == rank(corpus, {"toypkg.helpers:scale": 1.0})


def test_grep_and_rank(corpus: Corpus):
    scores = grep_scores(corpus, tokenize("normalize values scale"))
    ranking = rank(corpus, scores)
    assert ranking[0] == "toypkg.helpers:normalize"  # has all three terms
    assert len(ranking) == len(corpus)


def test_evaluate(corpus: Corpus):
    ranking = rank(corpus, {"toypkg.helpers:scale": 3.0, "toypkg.helpers:normalize": 2.0})
    m = evaluate(ranking, {"toypkg.helpers:normalize"}, corpus)
    assert (m["acc@1"], m["acc@5"], m["mrr"], m["recall@5"]) == (0.0, 1.0, 0.5, 1.0)
    assert m["recall@2ktok"] == 1.0 and m["file_acc@1"] == 1.0
    partial = evaluate(ranking, {"toypkg.helpers:normalize", "gone:unit"}, corpus)
    assert partial["acc@10"] == 0.0 and partial["recall@10"] == 0.5


def test_bootstrap():
    assert bootstrap([0.5] * 10) == (0.5, 0.5, 0.5)
    mean, low, high = bootstrap([0.0, 1.0] * 20)
    assert mean == 0.5 and 0.2 < low < 0.5 < high < 0.8


def test_expand_pulls_neighbours_of_top_hits():
    graph = {"a": {"b": 1.0}, "c": {"d": 1.0}}
    scores = expand({"a": 4.0, "c": 1.0}, lambda u: graph.get(u, {}))
    assert scores == {"a": 1.0, "b": 0.5, "c": 0.25, "d": 0.125}
    assert expand({}, lambda u: {}) == {}


@pytest.fixture
def retriever(traced_repo: Path):
    store = Store.open(traced_repo)
    yield Retriever(traced_repo, store)
    store.close()


def test_unit_graph(retriever: Retriever):
    graph = retriever.graph
    dispatch = "toypkg.registry:dispatch"
    assert {"toypkg.api:run_pipeline", "toypkg.helpers:log"} <= graph.static_of(dispatch).keys()
    assert "toypkg.registry:double" not in graph.static_of(dispatch)  # registry: runtime only
    assert "toypkg.registry:double" in graph.observed_of(dispatch)
    assert graph.cooccurring_of("toypkg.helpers:normalize")["toypkg.helpers:scale"] == 1.0


def test_observed_edges_reach_what_static_misses(retriever: Retriever):
    def position(method: str) -> int:
        return retriever.ranking(method, "dispatch").index("toypkg.registry:double")

    assert position("bm25+observed") < position("bm25+static")
    for method in Retriever.METHODS:
        assert len(retriever.ranking(method, "dispatch")) == len(retriever.corpus)


def test_structural_graphs(retriever: Retriever):
    graph = retriever.graph
    assert graph.class_of("toypkg.shapes:Circle.area") == {
        "toypkg.shapes:Circle": 1.0,
        "toypkg.shapes:Circle.__init__": 1.0,
    }
    assert set(graph.class_of("toypkg.shapes:Circle")) == {
        "toypkg.shapes:Circle.__init__",
        "toypkg.shapes:Circle.area",
    }
    assert graph.class_of("toypkg.helpers:normalize") == {}  # not in a class
    assert set(graph.file_of("toypkg.helpers:normalize")) == {
        "toypkg.helpers:log",
        "toypkg.helpers:scale",
    }
    # a method and its override, a class and its base; siblings are not relatives
    assert graph.inherit_of("toypkg.shapes:Circle.area") == {"toypkg.shapes:Shape.area": 1.0}
    assert {"toypkg.shapes:Circle.area", "toypkg.shapes:Square.area"} <= set(
        graph.inherit_of("toypkg.shapes:Shape.area")
    )
    assert "toypkg.shapes:Shape" in graph.inherit_of("toypkg.shapes:Square")
