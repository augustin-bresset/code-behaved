"""Prepare workspaces, run every method on every task, aggregate a report."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from ..graph import build
from ..store import STATE_DIR, Store
from ..tracing.layers import layer_path
from ..tracing.records import outcomes_path
from ..tracing.runner import default_python, run_pytest
from . import failing
from .corpus import Corpus, rank
from .failing import FailingTests, read_repro
from .fusion import Sample, cross_validate
from .history import ancestors, is_git_repository, unit_history
from .layer_spectra import LayerSpectra
from .layer_spectra import methods as layer_methods
from .metrics import bootstrap, evaluate
from .mine import checkout, workspace
from .retrieval import SEEDS, Retriever
from .tasks import ALL_REGIMES, Task, default_regimes

STATUS = "bench-status.json"
QUIET = ("-q", "-p", "no:cacheprovider")


def _status_path(ws: Path) -> Path:
    return ws / STATE_DIR / STATUS


def read_status(ws: Path) -> dict:
    path = _status_path(ws)
    return json.loads(path.read_text()) if path.exists() else {}


def traced_with(status: dict, layers: tuple[str, ...]) -> bool:
    """Whether a workspace's status says it was traced with at least these layers."""
    return bool(status.get("traced")) and set(layers) <= set(status.get("layers", ()))


def _by_workspace(tasks: Iterable[Task], workdir: Path) -> dict[Path, list[Task]]:
    groups: dict[Path, list[Task]] = defaultdict(list)
    for task in tasks:
        groups[workspace(workdir, task.repo, task.base_commit)].append(task)
    return groups


# ------------------------------------------------------------------ prepare


def _prepare_workspace(
    ws: Path,
    task: Task,
    python: str | None,
    trace: bool,
    keep_trace: bool,
    layers: tuple[str, ...] = (),
) -> dict:
    started = time.monotonic()
    checkout(Path(task.repo_path), task.base_commit, ws)
    index = build.index(ws)
    status = {"base": task.base_commit, "units": index.nodes, "traced": False}
    if trace:
        out = ws / STATE_DIR / "trace.jsonl"
        interpreter = python or default_python(Path(task.repo_path))
        log = ws / STATE_DIR / "pytest.log"
        code = run_pytest(ws, out, interpreter, QUIET, log=log, layers=layers)
        status["pytest_exit"] = code
        if out.exists():
            (ws / STATE_DIR / failing.REPRO_DB).unlink(missing_ok=True)  # copies the old index
            report = build.ingest(ws, out)
            status.update(
                traced=True,
                traces=report.traces,
                edges=report.edges,
                skipped=dict(report.skipped),
                dynamic_only=len(report.dynamic_only),
                layers=list(report.layers),
            )
            if not keep_trace:  # ingested; the raw file can weigh more than the index
                for path in (out, outcomes_path(out), *(layer_path(out, x) for x in layers)):
                    path.unlink(missing_ok=True)
        elif (before := read_status(ws)).get("traced"):
            # The run died (killed, out of memory): the index keeps the traces it
            # had, and so does the status.
            status = {**before, "retrace_exit": code}
    status["seconds"] = round(time.monotonic() - started, 1)
    _status_path(ws).write_text(json.dumps(status, indent=2))
    return status


def prepare(
    tasks: list[Task],
    workdir: Path,
    *,
    python: str | None = None,
    trace: bool = True,
    jobs: int = 1,
    keep_traces: bool = False,
    layers: tuple[str, ...] = (),
    echo: Callable[[str], None] = print,
) -> list[dict]:
    """Index (and trace, with ``layers``) each base commit once; cached across
    calls, and run ``jobs`` workspaces at a time. SWE-bench tasks are traced
    in their own images (``swebench-trace``), not here: they are only indexed."""
    if trace and any(t.test_patch for t in tasks):
        echo("SWE-bench tasks: indexing only here, trace them with `swebench-trace`")
        trace = False
    groups = _by_workspace(tasks, workdir)
    statuses: dict[Path, dict] = {}
    todo = []
    for ws, group in groups.items():
        status = read_status(ws)
        if status and (not trace or traced_with(status, layers)):
            statuses[ws] = status
        else:
            todo.append((ws, group[0]))

    def done(ws: Path, status: dict) -> None:
        statuses[ws] = status
        detail = (
            f"{status.get('traces', 0)} tests traced, pytest exit {status.get('pytest_exit')}"
            if trace
            else "indexed"
        )
        echo(f"[{len(statuses)}/{len(groups)}] {ws.name}: {detail} ({status['seconds']}s)")

    if jobs <= 1:
        for ws, task in todo:
            done(ws, _prepare_workspace(ws, task, python, trace, keep_traces, layers))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = {
                pool.submit(_prepare_workspace, ws, task, python, trace, keep_traces, layers): ws
                for ws, task in todo
            }
            for future in as_completed(futures):
                done(futures[future], future.result())
    return [statuses[ws] for ws in groups]


# ---------------------------------------------------------------------- run

FAILING = "+test"  # suffix of the failing-test regimes: "masked+test"...
STACK = "+stack"  # ...and of the traceback-only ones, for crashes
FAILING_BASELINE = "sbfl"
CV_METHOD = "bm25+fusion-cv"  # weights learned on the other folds' tasks
METHODS = (*Retriever.METHODS, CV_METHOD)
ALL_METHODS = (*METHODS, *Retriever.DENSE_METHODS)  # dense ones are opt-in (`dense` extra)
_NEEDS_TRACES = {
    "bm25+observed",
    "bm25+npmi",
    "bm25+fusion-behavior",
    "bm25+fusion-all",
    "dense+fusion-all",
}


def run(
    tasks: list[Task],
    workdir: Path,
    *,
    methods: Iterable[str] = METHODS,
    regimes: Iterable[str] | None = None,
    dense: tuple | None = None,
    dense_power: float = 1.0,
) -> list[dict]:
    """One ``task`` row per task, one ``result`` row per (task, regime, method)."""
    methods = list(methods)
    regimes = list(regimes or default_regimes(tasks))
    if dense is None and any(m.startswith("dense") for m in methods):
        from .dense import EmbeddingCache, SentenceEncoder

        dense = (SentenceEncoder(), EmbeddingCache(workdir / "dense" / "embeddings.sqlite"))
    rows: list[dict] = []
    histories: dict[str, dict[str, list[str]]] = {}
    samples: dict[str, list[Sample]] = defaultdict(list)  # regime -> fusion inputs
    for ws, group in _by_workspace(tasks, workdir).items():
        status = read_status(ws)
        if not status:
            raise FileNotFoundError(f"{ws} is not prepared (run `code-behaved-bench prepare`)")
        store = Store.open(ws)
        try:
            retriever = Retriever(ws, store, dense=dense, dense_power=dense_power)
            repo = Path(group[0].repo_path)
            if is_git_repository(repo):
                if group[0].repo not in histories:
                    cache = workdir / group[0].repo / "unit-history.json"
                    histories[group[0].repo] = unit_history(repo, cache)
                past = ancestors(repo, group[0].base_commit)
                retriever.use_history(histories[group[0].repo], past)
            view = None
            executed = {
                retriever.corpus.unit_of(r[0])
                for r in store.conn.execute("SELECT DISTINCT node_id FROM trace_nodes")
            }
            for task in group:
                gold = set(task.gold)
                if not gold:  # the fix changes no function (module-level code only)
                    continue
                task_row = {
                    "kind": "task",
                    "task": task.id,
                    "gold": len(gold),
                    "unreachable": len(gold - retriever.corpus.units.keys()),
                    "gold_executed": len(gold & executed) / len(gold),
                    "leaky": task.leaky,
                    "traced": bool(status.get("traced")),
                    "units": len(retriever.corpus),
                }
                rows.append(task_row)
                spectra = load_spectra(ws, store, retriever.corpus, status)
                if spectra is not None:
                    task_row["reproduced"] = bool(spectra)
                    task_row["layers"] = list(spectra.layers.available())
                    if spectra:
                        task_row["gold_in_failing"] = len(gold & spectra.executed()) / len(gold)
                        task_row["crashed"] = spectra.crashed()
                        rows += _failing_rows(
                            task, retriever, spectra, gold, regimes, dense=dense is not None
                        )
                for regime in regimes:
                    query = task.query(regime)
                    if status.get("traced"):
                        rows.append(_reach(task.id, regime, retriever, query, gold))
                        if CV_METHOD in methods:
                            view = view or retriever.corpus.view()
                            base, received = retriever.fusion_inputs(query)
                            samples[regime].append(Sample(task.id, base, received, gold, view))
                    for method in methods:
                        if method == CV_METHOD:
                            continue
                        if method in _NEEDS_TRACES and not status.get("traced"):
                            continue
                        ranking = retriever.ranking(method, query)
                        position = {uid: i + 1 for i, uid in enumerate(ranking)}
                        rows.append(
                            {
                                "kind": "result",
                                "task": task.id,
                                "regime": regime,
                                "method": method,
                                **evaluate(ranking, gold, retriever.corpus),
                                "gold_ranks": {g: position.get(g) for g in sorted(gold)},
                            }
                        )
        finally:
            store.close()
    for regime, group in samples.items():
        rankings, learned = cross_validate(group)
        for s in group:
            ranking = rankings[s.task]
            position = {uid: i + 1 for i, uid in enumerate(ranking)}
            rows.append(
                {
                    "kind": "result",
                    "task": s.task,
                    "regime": regime,
                    "method": CV_METHOD,
                    **evaluate(ranking, s.gold, s.corpus),
                    "gold_ranks": {g: position.get(g) for g in sorted(s.gold)},
                }
            )
        rows += [{"kind": "weights", "regime": regime, **fold} for fold in learned]
    return rows


REACH_TOP = 10


def _reach(task_id: str, regime: str, retriever: Retriever, query: str, gold: set[str]) -> dict:
    """Diagnostic: of the gold units BM25 leaves out of its top 10, how many
    does each graph reach in one hop from the seeds, among how many candidates?
    This bounds what any expansion rule over that graph can recover."""
    lexical = retriever.ranking("bm25", query)
    top = set(lexical[:REACH_TOP])
    missed = gold - top
    graphs = {}
    for name, neighbours in retriever.graph.neighbourhoods().items():
        reached = set().union(*(neighbours(s).keys() for s in lexical[:SEEDS])) - top
        graphs[name] = [len(reached), len(missed & reached)]
    return {
        "kind": "reach",
        "task": task_id,
        "regime": regime,
        "missed": len(missed),
        "pool": len(retriever.corpus) - len(top),
        "graphs": graphs,
    }


def load_spectra(ws: Path, store: Store, corpus: Corpus, status: dict) -> FailingTests | None:
    """The failing tests' spectra of a traced workspace, layers included when
    traced (None without a reproduction)."""
    repro = read_repro(ws)
    if repro is None or not status.get("traced"):
        return None
    spectra = FailingTests(repro, store, corpus)
    copy = ws / STATE_DIR / failing.REPRO_DB  # the fix's tests, with layers
    layered = Store.open(ws, db=copy) if copy.exists() else store
    try:
        spectra.layers = LayerSpectra(layered, corpus, failing.failing_names(repro))
    finally:
        if layered is not store:
            layered.close()
    return spectra


def _failing_rows(
    task: Task,
    retriever: Retriever,
    spectra: FailingTests,
    gold: set[str],
    regimes: list[str],
    *,
    dense: bool = False,
) -> list[dict]:
    """The failing-test regimes, for each text query but the leaky raw message:
    the whole failing execution ("+test"), and only its traceback when the
    test crashed in project code ("+stack")."""
    rows = []
    for regime in regimes:
        if regime == "message":
            continue
        query = task.query(regime)
        extra = layer_methods(spectra.layers.available(), dense=dense) if spectra.layers else ()
        cases = [(FAILING, failing.METHODS + (failing.DENSE_METHODS if dense else ()) + extra)]
        if spectra.crashed():
            cases.append((STACK, failing.STACK_METHODS))
        for suffix, methods in cases:
            for method in methods:
                scores = failing.rank_scores(retriever, spectra, method, query)
                ranking = rank(retriever.corpus, scores)
                position = {uid: i + 1 for i, uid in enumerate(ranking)}
                rows.append(
                    {
                        "kind": "result",
                        "task": task.id,
                        "regime": f"{regime}{suffix}",
                        "method": method,
                        **evaluate(ranking, gold, retriever.corpus),
                        "gold_ranks": {g: position.get(g) for g in sorted(gold)},
                    }
                )
    return rows


def reproduce(
    tasks: list[Task],
    workdir: Path,
    *,
    python: str | None = None,
    jobs: int = 1,
    layers: tuple[str, ...] = (),
    echo: Callable[[str], None] = print,
) -> list[dict]:
    """Run each fix's tests on its (prepared) base commit, ``jobs`` at a time,
    tracing ``layers`` too."""
    todo = []
    for task in tasks:
        ws = workspace(workdir, task.repo, task.base_commit)
        if not read_status(ws):
            raise FileNotFoundError(f"{ws} is not prepared (run `code-behaved-bench prepare`)")
        todo.append((task, ws, python or default_python(Path(task.repo_path))))
    results: dict[str, dict] = {}

    def done(task: Task, result: dict) -> None:
        results[task.id] = result
        failed = sum(t["outcome"] == "failed" for t in result["tests"].values())
        detail = result.get("reason") or f"{failed}/{len(result['tests'])} fix tests fail"
        echo(f"[{len(results)}/{len(todo)}] {task.id}: {detail}")

    if jobs <= 1:
        for task, ws, interpreter in todo:
            done(task, failing.reproduce(task, ws, interpreter, layers))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = {
                pool.submit(failing.reproduce, task, ws, interpreter, layers): task
                for task, ws, interpreter in todo
            }
            for future in as_completed(futures):
                done(futures[future], future.result())
    return [results[t.id] for t in tasks]


def write_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


# ------------------------------------------------------------------- report

COLUMNS = (
    "acc@1",
    "acc@5",
    "recall@10",
    "mrr",
    "recall@2ktok",
    "recall@8ktok",
    "file_acc@1",
    "file_acc@5",
)
KEY = ("mrr", "recall@8ktok")  # with intervals, and paired against the baseline


def report(rows: list[dict], baseline: str = "bm25") -> str:
    tasks = [r for r in rows if r["kind"] == "task"]
    results = [r for r in rows if r["kind"] == "result"]
    n = len(tasks)
    if not n:
        return "no tasks\n"
    lines = [
        f"**{n} tasks** · gold units per task: mean {sum(t['gold'] for t in tasks) / n:.1f}"
        f" · raw message names a gold unit: {sum(t['leaky'] for t in tasks) / n:.0%}"
        f" · traced: {sum(t['traced'] for t in tasks) / n:.0%}"
        f" · gold units executed by the tests: "
        f"{sum(t['gold_executed'] for t in tasks) / n:.0%}"
        f" · unreachable gold units: {sum(t['unreachable'] for t in tasks)}",
        "",
    ]
    by = defaultdict(dict)  # (regime, method) -> task -> row
    for r in results:
        by[r["regime"], r["method"]][r["task"]] = r
    order = [
        *ALL_REGIMES,
        *(f"{g}{FAILING}" for g in ALL_REGIMES),
        *(f"{g}{STACK}" for g in ALL_REGIMES),
    ]
    regimes = [g for g in order if any(k[0] == g for k in by)]
    reproduced = [t for t in tasks if t.get("reproduced")]
    if reproduced:
        lines[-1:-1] = [
            f"**Failing-test regime**: the fix's tests fail on the base code for "
            f"{len(reproduced)} of {n} tasks; those failing tests run "
            f"{sum(t['gold_in_failing'] for t in reproduced) / len(reproduced):.0%} of the "
            f"gold units. Its sections pair methods against {FAILING_BASELINE}, the classic "
            "spectrum-based fault localization. "
            f"{sum(bool(t.get('crashed')) for t in reproduced)} of them crash inside project "
            f"code: their traceback-only sections ({STACK}) pair methods against {baseline}.",
            "",
        ]
    methods = list(dict.fromkeys(r["method"] for r in results))
    for regime in regimes:
        # Means over the tasks every method answered, so rows are comparable.
        common = set.intersection(*(set(by[regime, m]) for m in methods if (regime, m) in by))
        lines += [f"### Query: {regime} ({len(common)} tasks with every method)", ""]
        lines.append("| method | " + " | ".join(COLUMNS) + " |")
        lines.append("|---" * (len(COLUMNS) + 1) + "|")
        for method in methods:
            cells = by.get((regime, method))
            if not cells:
                continue
            values = []
            for col in COLUMNS:
                mean, low, high = bootstrap([cells[t][col] for t in sorted(common)])
                values.append(
                    f"{mean:.2f} [{low:.2f}, {high:.2f}]" if col in KEY else f"{mean:.2f}"
                )
            lines.append(f"| {method} | " + " | ".join(values) + " |")
        against = FAILING_BASELINE if regime.endswith(FAILING) else baseline
        base = by.get((regime, against))
        if base:
            lines += ["", f"Paired against {against} (Δ mean [95% CI], wins/ties/losses):", ""]
            for method in methods:
                cells = by.get((regime, method))
                if method == against or not cells:
                    continue
                lines.append(f"- {method}: " + _paired(cells, base))
        # A layer's spectrum against the unit spectrum with the same text signal,
        # each on the tasks both answered (a layer is missing where the failing
        # tests left nothing in it, e.g. no exception).
        layered = [m for m in methods if "sbfl-" in m and (regime, m) in by]
        if layered:
            lines += ["", "Each layer against the unit spectrum (sbfl, bm25+sbfl, dense+sbfl):", ""]
            for method in layered:
                unit = by.get((regime, method.partition("sbfl-")[0] + "sbfl"))
                if unit:
                    cols = ("acc@1", *KEY)
                    lines.append(f"- {method}: " + _paired(by[regime, method], unit, cols))
        lines.append("")
        lines += _reach_table([r for r in rows if r["kind"] == "reach" and r["regime"] == regime])
        lines += _weights_table(
            [r for r in rows if r["kind"] == "weights" and r["regime"] == regime]
        )
    return "\n".join(lines)


def _paired(cells: dict[str, dict], base: dict[str, dict], cols: tuple[str, ...] = KEY) -> str:
    """Per metric, Δ mean [95% CI] and wins/ties/losses over the shared tasks."""
    shared = sorted(cells.keys() & base.keys())
    parts = [f"n={len(shared)}"]
    for col in cols:
        deltas = [cells[t][col] - base[t][col] for t in shared]
        mean, low, high = bootstrap(deltas)
        wins = sum(d > 1e-9 for d in deltas)
        losses = sum(d < -1e-9 for d in deltas)
        parts.append(
            f"{col} {mean:+.3f} [{low:+.3f}, {high:+.3f}] "
            f"{wins}/{len(deltas) - wins - losses}/{losses}"
        )
    return "; ".join(parts)


def _weights_table(folds: list[dict]) -> list[str]:
    if not folds:
        return []
    graphs = list(folds[0]["weights"])
    lines = [
        f"Fusion weights learned by {CV_METHOD} ({len(folds)} folds; each fold learns on the "
        "others' tasks):",
        "",
        "| fold | " + " | ".join(graphs) + " | alpha |",
        "|---" * (len(graphs) + 2) + "|",
    ]
    for f in folds:
        cells = [f"{f['weights'][g]:g}" for g in graphs]
        lines.append(f"| {f['fold']} | " + " | ".join(cells) + f" | {f['alpha']:g} |")
    means = [sum(f["weights"][g] for f in folds) / len(folds) for g in graphs]
    alpha = sum(f["alpha"] for f in folds) / len(folds)
    lines.append("| mean | " + " | ".join(f"{m:.2f}" for m in means) + f" | {alpha:.2f} |")
    return [*lines, ""]


def _reach_table(reach: list[dict]) -> list[str]:
    if not reach:
        return []
    missed = sum(r["missed"] for r in reach)
    base = missed / max(1, sum(r["pool"] for r in reach))
    lines = [
        f"Reach: BM25 leaves {missed} gold units out of its top {REACH_TOP}. One hop from its "
        f"top {SEEDS} hits, each graph offers new candidates, some of them missed gold "
        f"(a random draw hits {base:.2%}):",
        "",
        "| graph | new candidates / task | missed gold reached | hit rate | lift over random |",
        "|---|---|---|---|---|",
    ]
    for name in reach[0]["graphs"]:
        candidates = sum(r["graphs"][name][0] for r in reach)
        hits = sum(r["graphs"][name][1] for r in reach)
        rate = hits / candidates if candidates else 0.0
        lift = f"×{rate / base:.1f}" if base else "n/a"
        lines.append(
            f"| {name} | {candidates / len(reach):.1f} | {hits} ({hits / max(1, missed):.0%}) "
            f"| {rate:.1%} | {lift} |"
        )
    return [*lines, ""]
