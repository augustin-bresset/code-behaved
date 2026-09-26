"""Suspects of a failing test: which functions most likely hold the bug.

The failing tests are run under the tracer, on the code as it is now. A
function is suspect when it ran in the failing tests and rarely in the
passing ones (spectrum-based fault localization, Ochiai; the passing side
comes from the suite traced by ``code-behaved trace``), when it is on the
traceback (the frame that raised first), and when it matches the words of
the bug report (BM25). That combination is what the benchmark found best
(bench/*/README.md): it beats the text alone by +0.11 to +0.19 MRR, and
covers bugs that do not crash, where a traceback shows only the test.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from .bench.corpus import Corpus
from .bench.failing import ochiai
from .bench.fusion import normalise
from .bench.retrieval import BM25
from .bench.text import tokenize
from .graph.behavioral import TraceIndex
from .graph.build import FrameMapper
from .store import STATE_DIR, Store
from .tracing.records import FramePoint, failures_path, outcomes_path, read_trace
from .tracing.runner import default_python, run_pytest


@dataclass
class Suspect:
    id: str
    file: str
    line: int
    score: float
    failing: int  # failing tests that ran it
    passing: int  # passing tests that ran it
    traceback: int | None  # 0 = raised the exception, 1 = its caller... None = not on it
    text: float  # match with the description, 0..1


@dataclass
class Execution:
    """What a traced test run produced, wherever it ran."""

    trace: Path | None  # cgr JSONL, None when nothing ran
    outcomes: dict[str, str]  # workload -> passed / failed / skipped
    stacks: dict[str, list]  # workload -> [[path, qualname, line], ...] (may be empty)
    exit: int | None
    log: Path


Runner = Callable[[Path, list[str]], Execution]


def run_locally(python: str | None = None) -> Runner:
    """Tests run with pytest in the repository's own interpreter."""

    def run(repo: Path, tests: list[str]) -> Execution:
        state = repo / STATE_DIR
        out = state / "suspects-trace.jsonl"
        args = (*tests, "-q", "-p", "no:cacheprovider", "--continue-on-collection-errors")
        log = state / "suspects.log"
        code = run_pytest(repo, out, python or default_python(repo), args, log=log)
        if not out.exists():
            return Execution(None, {}, {}, code, log)
        return Execution(
            out,
            json.loads(outcomes_path(out).read_text()),
            json.loads(failures_path(out).read_text()),
            code,
            log,
        )

    return run


def find_suspects(
    repo: Path,
    tests: list[str],
    description: str = "",
    *,
    python: str | None = None,
    limit: int = 15,
    runner: Runner | None = None,
) -> dict:
    """Run ``tests`` under the tracer and rank the functions they implicate."""
    repo = repo.resolve()
    execution = (runner or run_locally(python))(repo, tests)
    try:
        return rank_suspects(repo, execution, description, limit=limit)
    finally:
        if execution.trace is not None:
            for path in (
                execution.trace,
                outcomes_path(execution.trace),
                failures_path(execution.trace),
            ):
                path.unlink(missing_ok=True)


def rank_suspects(
    repo: Path, execution: Execution, description: str = "", *, limit: int = 15
) -> dict:
    result: dict = {"exit": execution.exit, "failing": [], "passed": [], "suspects": []}
    if execution.trace is None:
        result["error"] = (
            f"the tests exited with {execution.exit} and ran nothing (see {execution.log})"
        )
        return result
    store = Store.open(repo)
    try:
        outcomes, stacks = execution.outcomes, execution.stacks
        corpus = Corpus(repo, store)
        ran = _units_per_test(repo, store, corpus, execution.trace)
        failing = [t for t, o in outcomes.items() if o == "failed"]
        result["failing"] = failing
        result["passed"] = [t for t, o in outcomes.items() if o == "passed"]
        if not failing:
            return result
        passing, suite = _passing_runs(store, corpus)
        for t in result["passed"]:
            passing.update(ran.get(t, set()))
        result["suite_traced"] = suite
        depth = _traceback_depths(repo, store, corpus, stacks, failing)
        suspicion = normalise(ochiai([ran.get(t, set()) for t in failing], passing))
        text = normalise(BM25(corpus.tokens).scores(tokenize(description))) if description else {}
        scores: dict[str, float] = defaultdict(float)
        for uid, s in suspicion.items():
            scores[uid] += s
        for uid, s in text.items():
            scores[uid] += s
        for uid, d in depth.items():
            scores[uid] += 1 / (d + 1)
        ef = Counter(u for t in failing for u in ran.get(t, set()))
        best = sorted(scores, key=lambda u: (-scores[u], u))[:limit]
        result["suspects"] = [
            asdict(
                Suspect(
                    id=uid,
                    file=corpus.units[uid].file,
                    line=corpus.units[uid].start,
                    score=round(scores[uid], 3),
                    failing=ef[uid],
                    passing=passing[uid],
                    traceback=depth.get(uid),
                    text=round(text.get(uid, 0.0), 3),
                )
            )
            for uid in best
        ]
        return result
    finally:
        store.close()


def _units_per_test(repo: Path, store: Store, corpus: Corpus, trace: Path) -> dict[str, set[str]]:
    header, records = read_trace(trace)
    resolve = FrameMapper(repo, store, header.repo_root)
    ran: dict[str, set[str]] = defaultdict(set)
    for record in records:
        ends = {resolve(record.caller), resolve(record.callee)} - {None}
        units = {u for n in ends if (u := corpus.unit_of(n))}
        for workload in record.per_workload():
            ran[workload] |= units
    return ran


def _passing_runs(store: Store, corpus: Corpus) -> tuple[Counter[str], int]:
    """How many passing tests of the traced suite run each unit."""
    failed = {r[0] for r in store.conn.execute("SELECT id FROM traces WHERE outcome = 'failed'")}
    index = TraceIndex(store)
    runs: dict[str, set[int]] = defaultdict(set)
    for node, traces in index.traces_of.items():
        if unit := corpus.unit_of(node):
            runs[unit] |= traces - failed
    return Counter({u: len(t) for u, t in runs.items()}), index.total - len(failed)


def _traceback_depths(
    repo: Path, store: Store, corpus: Corpus, stacks: dict, failing: list[str]
) -> dict[str, int]:
    resolve = FrameMapper(repo, store)
    depth: dict[str, int] = {}
    for test in failing:
        frames = [FramePoint(str(p), str(q), int(n)) for p, q, n in stacks.get(test, [])]
        units = [u for f in reversed(frames) if (n := resolve(f)) and (u := corpus.unit_of(n))]
        for d, unit in enumerate(dict.fromkeys(units)):
            depth[unit] = min(depth.get(unit, d), d)
    return depth
