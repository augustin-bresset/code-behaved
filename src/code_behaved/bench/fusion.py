"""Fusion: every graph votes, agreement wins.

From the top lexical hits (seeds), each graph votes for the neighbours of
each seed: ``seed score x edge weight / degree(seed) ** GAMMA`` -- a seed
linked to everything says little about any one unit. Votes add up across
seeds and across graphs (each graph with a weight), so a unit that several
seeds and several graphs point to rises: on apairo, candidates reached by the
three first graphs were 2.4x likelier gold than those one graph reached, and
candidates pulled by 4+ seeds 5x likelier than those pulled by one.

The fused score is the normalised lexical score plus ``alpha`` times the
votes, normalised to the best-voted unit.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .corpus import CorpusView, rank
from .metrics import evaluate

STRUCTURE = ("static", "class", "file", "inherit")
BEHAVIOR = ("observed", "npmi")
HISTORY = ("cochange",)
GRAPHS = STRUCTURE + BEHAVIOR + HISTORY
VARIANTS = {
    "bm25+fusion-structure": STRUCTURE,
    "bm25+fusion-history": STRUCTURE + HISTORY,  # every graph that needs no trace
    "bm25+fusion-behavior": STRUCTURE + BEHAVIOR,
    "bm25+fusion-all": GRAPHS,
}
SEEDS = 20
GAMMA = 0.5
ALPHA = 0.5

Votes = dict[str, dict[str, float]]  # graph -> unit -> vote


def normalise(scores: Mapping[str, float]) -> dict[str, float]:
    top = max(scores.values(), default=0.0)
    return {u: s / top for u, s in scores.items()} if top > 0 else dict(scores)


def votes(
    base: Mapping[str, float],
    neighbourhoods: Mapping[str, Callable[[str], dict[str, float]]],
    graphs: tuple[str, ...] = GRAPHS,
    *,
    seeds: int = SEEDS,
    gamma: float = GAMMA,
) -> Votes:
    """Per graph, the votes every unit receives from the top ``seeds`` of the
    (normalised) lexical scores ``base``."""
    top = sorted((u for u in base if base[u] > 0), key=lambda u: (-base[u], u))[:seeds]
    out: Votes = {}
    for graph in graphs:
        received: dict[str, float] = defaultdict(float)
        for seed in top:
            neighbours = neighbourhoods[graph](seed)
            if not neighbours:
                continue
            spread = len(neighbours) ** gamma
            for unit, weight in neighbours.items():
                received[unit] += base[seed] * weight / spread
        out[graph] = dict(received)
    return out


def fuse(
    base: Mapping[str, float],
    votes: Votes,
    weights: Mapping[str, float],
    alpha: float = ALPHA,
) -> dict[str, float]:
    total: dict[str, float] = defaultdict(float)
    for graph, received in votes.items():
        w = weights.get(graph, 0.0)
        if w:
            for unit, v in received.items():
                total[unit] += w * v
    top = max(total.values(), default=0.0)
    if top <= 0:
        return dict(base)
    return {u: base.get(u, 0.0) + alpha * total.get(u, 0.0) / top for u in base.keys() | total}


# ---------------------------------------------------------- learned weights

WEIGHT_GRID = (0.0, 0.25, 0.5, 1.0, 2.0)
ALPHA_GRID = (0.25, 0.5, 1.0)
FOLDS = 5


@dataclass
class Sample:
    """One task under one query: what fusing needs, whatever the weights."""

    task: str
    base: dict[str, float]
    votes: Votes
    gold: set[str]
    corpus: CorpusView


def objective(samples: list[Sample], weights: Mapping[str, float], alpha: float) -> float:
    """Mean of MRR and recall within 8k tokens: the report's two key metrics."""
    total = 0.0
    for s in samples:
        m = evaluate(rank(s.corpus, fuse(s.base, s.votes, weights, alpha)), s.gold, s.corpus)
        total += (m["mrr"] + m["recall@8ktok"]) / 2
    return total / max(1, len(samples))


def learn(
    samples: list[Sample], graphs: tuple[str, ...] = GRAPHS, passes: int = 2
) -> tuple[dict[str, float], float]:
    """Coordinate ascent from equal weights; ties keep the current value, so a
    graph only moves away from 1 when the training tasks say so."""
    weights, alpha = dict.fromkeys(graphs, 1.0), ALPHA
    best = objective(samples, weights, alpha)
    for _ in range(passes):
        improved = False
        for graph in graphs:
            for w in WEIGHT_GRID:
                trial = {**weights, graph: w}
                score = objective(samples, trial, alpha)
                if score > best + 1e-9:
                    best, weights, improved = score, trial, True
        for a in ALPHA_GRID:
            score = objective(samples, weights, a)
            if score > best + 1e-9:
                best, alpha, improved = score, a, True
        if not improved:
            break
    return weights, alpha


def cross_validate(
    samples: list[Sample], folds: int = FOLDS
) -> tuple[dict[str, list[str]], list[dict]]:
    """Rank each task with weights learned on the other folds only.
    Returns rankings by task, and the weights each fold learned."""
    ordered = sorted(samples, key=lambda s: s.task)
    graphs = tuple(ordered[0].votes) if ordered else GRAPHS
    rankings: dict[str, list[str]] = {}
    learned = []
    for k in range(min(folds, len(ordered))):
        train = [s for i, s in enumerate(ordered) if i % folds != k]
        weights, alpha = learn(train, graphs) if train else (dict.fromkeys(graphs, 1.0), ALPHA)
        for s in ordered[k::folds]:
            rankings[s.task] = rank(s.corpus, fuse(s.base, s.votes, weights, alpha))
        learned.append({"fold": k, "weights": weights, "alpha": alpha})
    return rankings, learned
