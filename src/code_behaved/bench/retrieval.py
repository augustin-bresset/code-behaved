"""Rankers: given a query, order every unit of a corpus by relevance."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path

from ..graph.behavioral import TraceIndex
from ..store import Store
from .corpus import Corpus, rank
from .dense import DenseIndex, EmbeddingCache, Encoder
from .fusion import GRAPHS, VARIANTS, Votes, fuse, normalise, votes
from .history import cochange_graph, unit_keys
from .text import tokenize


class BM25:
    def __init__(self, docs: dict[str, Counter[str]], k1: float = 1.2, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.length = {d: sum(tf.values()) for d, tf in docs.items()}
        self.avg = sum(self.length.values()) / max(1, len(docs))
        self.postings: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for d, tf in docs.items():
            for term, n in tf.items():
                self.postings[term].append((d, n))
        total = len(docs)
        self.idf = {
            t: math.log(1 + (total - len(p) + 0.5) / (len(p) + 0.5))
            for t, p in self.postings.items()
        }

    def scores(self, query: list[str]) -> dict[str, float]:
        out: dict[str, float] = defaultdict(float)
        for term in set(query):
            idf = self.idf.get(term)
            if idf is None:
                continue
            for d, n in self.postings[term]:
                norm = self.k1 * (1 - self.b + self.b * self.length[d] / self.avg)
                out[d] += idf * n * (self.k1 + 1) / (n + norm)
        return dict(out)


def grep_scores(corpus: Corpus, query: list[str]) -> dict[str, float]:
    """What searching for each query word finds: units ranked by how many
    distinct query terms they contain, no weighting."""
    terms = set(query)
    return {
        uid: float(hits) for uid, tf in corpus.tokens.items() if (hits := len(terms & tf.keys()))
    }


# ------------------------------------------------------------ graph expansion

SEEDS = 20  # top lexical hits whose neighbours get pulled up
ALPHA = 0.5  # a neighbour of the best hit scores at most half of it
NPMI_K = 50  # co-occurring units considered per seed


def expand(
    scores: dict[str, float],
    neighbours: Callable[[str], dict[str, float]],
    *,
    alpha: float = ALPHA,
    seeds: int = SEEDS,
) -> dict[str, float]:
    """Lexical scores (normalised to the best hit) plus, for each unit, the
    strongest pull from one of the top seeds: ``alpha * weight * seed score``.
    Taking the max rather than the sum keeps hubs (called by everything)
    from floating up just for being connected."""
    top = max(scores.values(), default=0.0)
    if top <= 0:
        return scores
    base = {u: s / top for u, s in scores.items()}
    boost: dict[str, float] = {}
    for seed in sorted(base, key=lambda u: (-base[u], u))[:seeds]:
        for v, weight in neighbours(seed).items():
            pull = alpha * weight * base[seed]
            if pull > boost.get(v, 0.0):
                boost[v] = pull
    return {u: base.get(u, 0.0) + boost.get(u, 0.0) for u in base.keys() | boost.keys()}


class UnitGraph:
    """Neighbourhoods between units, undirected, from one workspace graph.

    Structure: ``static`` calls, ``class`` (members of one class), ``file``
    (units of one file), ``inherit`` (a class and its relatives, a method and
    its overrides). Behavior: ``observed`` calls, ``npmi`` (units running in
    the same tests). History: ``cochange`` (units past commits changed
    together), given by the caller since it comes from git, not the store.
    """

    def __init__(
        self, store: Store, corpus: Corpus, cochange: dict[str, dict[str, float]] | None = None
    ) -> None:
        self.corpus = corpus
        self.store = store
        self.cochange = cochange or {}
        self.owner: dict[str, str] = {}  # method -> its class unit
        self.members: dict[str, list[str]] = defaultdict(list)  # class -> member units
        self.by_file: dict[str, list[str]] = defaultdict(list)
        for uid, unit in corpus.units.items():
            self.by_file[unit.file].append(uid)
            module, _, qualname = uid.partition(":")
            parent = f"{module}:{qualname.rpartition('.')[0]}" if "." in qualname else None
            if parent in corpus.units and corpus.units[parent].type == "class":
                self.owner[uid] = parent
                self.members[parent].append(uid)
        self.inherit = self._inheritance()
        self.static = self._adjacency(
            """SELECT source, target,
                      CASE static_resolution WHEN 'exact' THEN 1.0 ELSE 0.5 END
               FROM edges WHERE type = 'calls' AND static_resolution IS NOT NULL"""
        )
        self.observed = self._adjacency(
            "SELECT source, target, 1.0 FROM edges WHERE type = 'calls' AND dyn_count > 0"
        )
        self._traces: TraceIndex | None = None
        self._cooccurring: dict[str, dict[str, float]] = {}

    def _adjacency(self, sql: str) -> dict[str, dict[str, float]]:
        adjacency: dict[str, dict[str, float]] = defaultdict(dict)
        for source, target, weight in self.store.conn.execute(sql):
            a, b = self.corpus.unit_of(source), self.corpus.unit_of(target)
            if a is None or b is None or a == b:
                continue
            for x, y in ((a, b), (b, a)):
                if weight > adjacency[x].get(y, 0.0):
                    adjacency[x][y] = weight
        return adjacency

    def _inheritance(self) -> dict[str, dict[str, float]]:
        bases: dict[str, set[str]] = defaultdict(set)
        for source, target in self.store.conn.execute(
            "SELECT source, target FROM edges WHERE type = 'inherits'"
        ):
            if source in self.corpus.units and target in self.corpus.units:
                bases[source].add(target)

        def ancestors(cls: str) -> set[str]:
            found, stack = set(), list(bases.get(cls, ()))
            while stack:
                c = stack.pop()
                if c not in found:
                    found.add(c)
                    stack.extend(bases.get(c, ()))
            return found

        def methods(cls: str) -> dict[str, str]:
            return {m.rpartition(".")[2]: m for m in self.members.get(cls, [])}

        adjacency: dict[str, dict[str, float]] = defaultdict(dict)
        for cls in list(bases):
            mine = methods(cls)
            for ancestor in ancestors(cls):
                pairs = [(cls, ancestor)]
                theirs = methods(ancestor)
                pairs += [(m, theirs[name]) for name, m in mine.items() if name in theirs]
                for a, b in pairs:
                    adjacency[a][b] = adjacency[b][a] = 1.0
        return adjacency

    def class_of(self, uid: str) -> dict[str, float]:
        """A class's members; a method's class and sibling methods."""
        cls = uid if uid in self.members else self.owner.get(uid)
        if cls is None:
            return {}
        return {v: 1.0 for v in (cls, *self.members[cls]) if v != uid}

    def file_of(self, uid: str) -> dict[str, float]:
        return {v: 1.0 for v in self.by_file[self.corpus.units[uid].file] if v != uid}

    def inherit_of(self, uid: str) -> dict[str, float]:
        return self.inherit.get(uid, {})

    def cochange_of(self, uid: str) -> dict[str, float]:
        return self.cochange.get(uid, {})

    def static_of(self, uid: str) -> dict[str, float]:
        return self.static.get(uid, {})

    def observed_of(self, uid: str) -> dict[str, float]:
        return self.observed.get(uid, {})

    def cooccurring_of(self, uid: str) -> dict[str, float]:
        """Units running in the same tests, weighted by NPMI (> 0 only)."""
        if uid not in self._cooccurring:
            if self._traces is None:
                self._traces = TraceIndex(self.store)
            found: dict[str, float] = {}
            for r in self._traces.related(uid, NPMI_K):
                v = self.corpus.unit_of(r.id)
                if v is not None and v != uid and r.npmi > found.get(v, 0.0):
                    found[v] = r.npmi
            self._cooccurring[uid] = found
        return self._cooccurring[uid]

    def neighbourhoods(self) -> dict[str, Callable[[str], dict[str, float]]]:
        """Every graph by name, including co-occurrence cut to the 5 best
        partners, whose size is comparable to the call graphs'."""

        def npmi_top5(uid: str) -> dict[str, float]:
            best = sorted(self.cooccurring_of(uid).items(), key=lambda kv: (-kv[1], kv[0]))
            return dict(best[:5])

        return {
            "static": self.static_of,
            "class": self.class_of,
            "file": self.file_of,
            "inherit": self.inherit_of,
            "cochange": self.cochange_of,
            "observed": self.observed_of,
            "npmi": self.cooccurring_of,
            "npmi top5": npmi_top5,
        }


# --------------------------------------------------------------------- methods


class Retriever:
    """Every method, over one indexed (and possibly traced) workspace."""

    METHODS = ("grep", "bm25", "bm25+static", "bm25+observed", "bm25+npmi", *VARIANTS)
    # Opt-in: need the `dense` extra and embed every unit once.
    DENSE_METHODS = (
        "dense",
        "dense+fusion-structure",
        "dense+fusion-history",
        "dense+fusion-all",
    )

    def __init__(
        self,
        root: Path,
        store: Store,
        cochange: dict[str, dict[str, float]] | None = None,
        dense: tuple[Encoder, EmbeddingCache] | None = None,
        dense_power: float = 1.0,
    ) -> None:
        self.corpus = Corpus(root, store)
        self.bm25 = BM25(self.corpus.tokens)
        self.graph = UnitGraph(store, self.corpus, cochange)
        self._dense_setup = dense
        # Normalised cosines decay down a ranking more slowly than BM25's
        # scores, so votes and spectra reorder the top more easily. A power
        # leaves the dense ranking as it is and sharpens that decay.
        self.dense_power = dense_power
        self._dense: DenseIndex | None = None
        self._dense_scores: dict[str, dict[str, float]] = {}

    def text_scores(self, backend: str, query: str) -> dict[str, float]:
        """The text signal: BM25, or a dense code retriever."""
        if backend == "bm25":
            return self.bm25.scores(tokenize(query))
        if backend != "dense" or self._dense_setup is None:
            raise ValueError(f"no {backend!r} text retriever configured")
        if self._dense is None:
            self._dense = DenseIndex(self.corpus, *self._dense_setup)
        if query not in self._dense_scores:
            scores = self._dense.scores(query)
            self._dense_scores[query] = {u: s**self.dense_power for u, s in scores.items()}
        return self._dense_scores[query]

    def use_history(self, history: dict[str, list[str]], past: set[str]) -> None:
        """Enable the co-change graph from the commits in ``past``."""
        keys = unit_keys((uid, u.file) for uid, u in self.corpus.units.items())
        self.graph.cochange = cochange_graph(history, past, keys)

    def scores(self, method: str, query: str) -> dict[str, float]:
        if method == "grep":
            return grep_scores(self.corpus, tokenize(query))
        backend, _, how = method.partition("+")
        if backend not in ("bm25", "dense"):
            raise ValueError(f"unknown method {method!r} (expected one of {self.METHODS})")
        lexical = self.text_scores(backend, query)
        if f"bm25+{how}" in VARIANTS:
            base, received = self.fusion_inputs(query, VARIANTS[f"bm25+{how}"], backend)
            return fuse(base, received, dict.fromkeys(GRAPHS, 1.0))
        neighbours = {
            "": None,
            "static": self.graph.static_of,
            "observed": self.graph.observed_of,
            "npmi": self.graph.cooccurring_of,
        }
        if how not in neighbours:
            raise ValueError(f"unknown method {method!r} (expected one of {self.METHODS})")
        return lexical if neighbours[how] is None else expand(lexical, neighbours[how])

    def fusion_inputs(
        self, query: str, graphs: tuple[str, ...] = GRAPHS, backend: str = "bm25"
    ) -> tuple[dict[str, float], Votes]:
        """Normalised text scores and every graph's votes, for fusing with
        any weights (the cross-validated method learns them)."""
        base = normalise(self.text_scores(backend, query))
        return base, votes(base, self.graph.neighbourhoods(), graphs)

    def ranking(self, method: str, query: str) -> list[str]:
        return rank(self.corpus, self.scores(method, query))
