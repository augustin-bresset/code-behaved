"""Rankers: given a query, order every unit of a corpus by relevance."""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from .corpus import Corpus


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


def rank(corpus: Corpus, scores: dict[str, float]) -> list[str]:
    """Every unit, best first; unscored units keep corpus order at the end."""
    order = {uid: i for i, uid in enumerate(corpus.units)}
    return sorted(corpus.units, key=lambda uid: (-scores.get(uid, 0.0), order[uid]))
