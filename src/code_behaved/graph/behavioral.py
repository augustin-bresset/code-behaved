"""Behavioral similarity: functions that run in the same tests.

Each test is one trace; a node belongs to a trace when it called or was called
in it. Two nodes are related when they co-occur more than chance predicts,
measured by normalized pointwise mutual information over traces:

    NPMI(A, B) = log(P(A,B) / (P(A) P(B))) / -log P(A,B)      in [-1, 1]

Raw co-occurrence would rank fixtures and logging helpers first because they
appear everywhere; NPMI sends those towards 0 and keeps 1 for functions that
only ever run together. (Transition probabilities P(B|A) are computed in
``Store.merge_dynamic``, as ``edges.p_transition``.)
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

from ..store import Store


@dataclass(frozen=True, slots=True)
class Related:
    id: str
    npmi: float
    shared: int  # traces containing both
    traces: int  # traces containing this node

    def as_dict(self) -> dict:
        return asdict(self)


def npmi(p_a: float, p_b: float, p_ab: float) -> float:
    if p_ab <= 0.0:
        return -1.0
    if p_ab >= 1.0:  # both run in every trace: co-occurrence says nothing
        return 0.0
    return math.log(p_ab / (p_a * p_b)) / -math.log(p_ab)


class TraceIndex:
    """Which traces each node belongs to, held in memory: one query to load,
    then ``related`` is cheap enough to call for many seeds (the benchmark)."""

    def __init__(self, store: Store) -> None:
        c = store.conn
        self.total: int = c.execute("SELECT COUNT(*) FROM traces").fetchone()[0]
        self.traces_of: dict[str, set[int]] = defaultdict(set)
        self.nodes_in: dict[int, list[str]] = defaultdict(list)
        for trace_id, node in c.execute("SELECT trace_id, node_id FROM trace_nodes"):
            self.traces_of[node].add(trace_id)
            self.nodes_in[trace_id].append(node)
        self.types: dict[str, str] = dict(c.execute("SELECT id, type FROM nodes"))

    def related(self, nid: str, k: int = 10, *, include_tests: bool = False) -> list[Related]:
        mine = self.traces_of.get(nid)
        if not mine:
            return []
        shared: Counter[str] = Counter()
        for trace_id in mine:
            shared.update(self.nodes_in[trace_id])
        excluded = {"module"} if include_tests else {"module", "test"}
        p_a = len(mine) / self.total
        ranked = []
        for other, n in shared.items():
            if other == nid or self.types.get(other) in excluded:
                continue
            frequency = len(self.traces_of[other])
            score = npmi(p_a, frequency / self.total, n / self.total)
            ranked.append(Related(other, score, n, frequency))
        ranked.sort(key=lambda r: (-r.npmi, -r.shared, r.id))
        return ranked[:k]


def related(
    store: Store, nid: str, k: int = 10, *, include_tests: bool = False
) -> tuple[int, int, list[Related]]:
    """Returns (traces containing ``nid``, total traces, top-k related nodes)."""
    index = TraceIndex(store)
    mine = len(index.traces_of.get(nid, ()))
    return mine, index.total, index.related(nid, k, include_tests=include_tests)
