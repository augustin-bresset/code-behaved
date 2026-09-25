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

STRUCTURE = ("static", "class", "file", "inherit")
BEHAVIOR = ("observed", "npmi")
HISTORY = ("cochange",)
GRAPHS = STRUCTURE + BEHAVIOR + HISTORY
VARIANTS = {
    "bm25+fusion-structure": STRUCTURE,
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
