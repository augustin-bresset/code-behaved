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


def related(
    store: Store, nid: str, k: int = 10, *, include_tests: bool = False
) -> tuple[int, int, list[Related]]:
    """Returns (traces containing ``nid``, total traces, top-k related nodes)."""
    c = store.conn
    total = c.execute("SELECT COUNT(*) FROM traces").fetchone()[0]
    mine = [r[0] for r in c.execute("SELECT trace_id FROM trace_nodes WHERE node_id = ?", (nid,))]
    if not mine or not total:
        return len(mine), total, []
    marks = ",".join("?" * len(mine))
    shared = {
        r[0]: r[1]
        for r in c.execute(
            f"SELECT node_id, COUNT(*) FROM trace_nodes WHERE trace_id IN ({marks}) "
            "GROUP BY node_id",
            mine,
        )
    }
    frequency = {
        r[0]: r[1] for r in c.execute("SELECT node_id, COUNT(*) FROM trace_nodes GROUP BY node_id")
    }
    excluded = {"module"} if include_tests else {"module", "test"}
    types = {
        r["id"]: r["type"]
        for r in c.execute(
            f"SELECT id, type FROM nodes WHERE id IN ({','.join('?' * len(shared))})",
            list(shared),
        )
    }
    p_a = len(mine) / total
    ranked = [
        Related(other, npmi(p_a, frequency[other] / total, n / total), n, frequency[other])
        for other, n in shared.items()
        if other != nid and types.get(other) not in excluded
    ]
    ranked.sort(key=lambda r: (-r.npmi, -r.shared, r.id))
    return len(mine), total, ranked[:k]
