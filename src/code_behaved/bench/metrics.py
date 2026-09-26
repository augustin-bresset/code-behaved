"""Localization metrics for one ranking, and bootstrap intervals over tasks.

acc@k        every gold unit is in the top k (the task is solved at k)
recall@k     share of gold units in the top k
mrr          1 / rank of the first gold unit
recall@Ntok  share of gold units an agent reads when it reads the ranking in
             order until N tokens are spent: the number that matters for a
             context window
file_acc@k   every gold file is among the first k files of the ranking
"""

from __future__ import annotations

import random
from collections.abc import Sequence

from .corpus import Corpus, CorpusView

ACC_K = (1, 5, 10)
RECALL_K = (5, 10, 20)
BUDGETS = (2000, 8000)
FILE_K = (1, 3, 5)


def evaluate(
    ranking: Sequence[str], gold: set[str], corpus: Corpus | CorpusView
) -> dict[str, float]:
    position = {uid: i + 1 for i, uid in enumerate(ranking)}
    ranks = sorted(position[g] for g in gold if g in position)
    found_all = len(ranks) == len(gold) and bool(ranks)
    n = len(gold)
    m: dict[str, float] = {}
    for k in ACC_K:
        m[f"acc@{k}"] = float(found_all and ranks[-1] <= k)
    for k in RECALL_K:
        m[f"recall@{k}"] = sum(r <= k for r in ranks) / n
    m["mrr"] = 1 / ranks[0] if ranks else 0.0
    for budget in BUDGETS:
        spent, hits = 0, 0
        for uid in ranking:
            spent += corpus.units[uid].cost
            if spent > budget:
                break
            hits += uid in gold
        m[f"recall@{budget // 1000}ktok"] = hits / n
    gold_files = {corpus.units[g].file for g in gold if g in corpus.units}
    files: list[str] = []
    for uid in ranking:
        f = corpus.units[uid].file
        if f not in files:
            files.append(f)
        if len(files) >= max(FILE_K):
            break
    for k in FILE_K:
        m[f"file_acc@{k}"] = float(bool(gold_files) and gold_files <= set(files[:k]))
    return m


def bootstrap(values: Sequence[float], n: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    """(mean, 2.5th, 97.5th percentile) of the mean over resampled tasks."""
    if not values:
        return (float("nan"),) * 3
    rng = random.Random(seed)
    k = len(values)
    means = sorted(sum(rng.choices(values, k=k)) / k for _ in range(n))
    return sum(values) / k, means[int(0.025 * n)], means[int(0.975 * n) - 1]
