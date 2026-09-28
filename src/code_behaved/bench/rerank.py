"""A cascade: a cheap ranking narrows the code to K candidates, an LLM reorders them.

The first stage is a method of the benchmark (text, execution, graphs). The
LLM (Claude through ``claude -p``, without tools) reads the issue, the failing
tests when the stage is told of them, and the candidates' source, and returns
the candidates in the order it would change them. With ``context`` each
candidate also says what the execution and the call graph know of it: whether
the failing tests ran it, which of its lines they ran that the passing tests
seldom do (SBFL on lines), whether it is on a failing test's traceback, and the
other candidates it calls or is called by: the small subgraph the LLM reasons
on. The candidates it leaves out, then the rest of the first-stage ranking,
follow its order, so the benchmark's metrics apply unchanged.

Only tasks reproduced by a failing test are asked, so that every stage runs
on the same tasks. Answers are appended to the output as they come, and a
stage already answered for a task is not asked again: a run resumes.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

from ..store import Store
from . import failing
from .corpus import CorpusView, Unit, rank
from .failing import FailingTests
from .history import ancestors, is_git_repository, unit_history
from .metrics import bootstrap, evaluate
from .mine import changed_files, git, is_test_path
from .retrieval import Retriever
from .run import _by_workspace, load_spectra, read_status
from .tasks import Task

MAX_LINES = 80  # of one candidate's source
MAX_TEST_PATCH = 8000  # characters
MARK = 0.5  # a line the failing tests run is marked from this Ochiai score on
SYSTEM = (
    "You localize the code a bug fix must change. You are given an issue and numbered "
    "candidate code units (functions, methods, class headers) from the repository. Rank "
    "every candidate by how likely it must be changed to fix the issue, most likely first."
)
SCHEMA = {
    "type": "object",
    "properties": {"ranking": {"type": "array", "items": {"type": "integer"}}},
    "required": ["ranking"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Stage:
    """A first-stage method, the candidates the LLM reads, and what it is told."""

    method: str
    k: int
    test: bool  # the failing tests (names and the patch adding them) are in the prompt
    context: bool  # each candidate carries the execution and call-graph notes

    @classmethod
    def parse(cls, spec: str) -> Stage:
        """``METHOD:K[:test][:context]``; a method using the failing execution
        always tells the LLM of the tests, and context implies them."""
        method, k, *flags = spec.split(":")
        if set(flags) - {"test", "context"}:
            raise ValueError(f"{spec!r}: flags are test and context")
        test = "test" in flags or "context" in flags or _uses_execution(method)
        return cls(method, int(k), test, "context" in flags)

    @property
    def regime(self) -> str:
        return "issue+test" if self.test else "issue"

    @property
    def name(self) -> str:
        told = "+test" if self.test and not _uses_execution(self.method) else ""
        return f"{self.method}>llm@{self.k}{told}" + ("+context" if self.context else "")


def _uses_execution(method: str) -> bool:
    return "sbfl" in method or "stack" in method


# ------------------------------------------------------------------ prompts


def prompt(
    task: Task,
    units: list[Unit],
    *,
    tests: list[str] = (),
    notes: dict[str, str] | None = None,
    marks: dict[str, set[int]] | None = None,
) -> str:
    parts = [f"<issue>\n{task.issue or task.query('masked')}\n</issue>"]
    if tests:
        parts.append("<failing_tests>\n" + "\n".join(tests) + "\n</failing_tests>")
        if whole := test_patch(task):
            cut = "\n... (cut)" if len(whole) > MAX_TEST_PATCH else ""
            parts.append(f"<test_patch>\n{whole[:MAX_TEST_PATCH]}{cut}\n</test_patch>")
    if marks:
        parts.append(
            "In a candidate's source, `!` marks a line the failing tests run and few "
            "passing tests do."
        )
    blocks = []
    for i, u in enumerate(units, 1):
        head = f"[{i}] {u.file}:{u.start}-{u.end} {u.id}"
        note = (notes or {}).get(u.id)
        lines = u.text.splitlines()
        marked = (marks or {}).get(u.id, set())
        body = [
            f"{n:>6}{'!' if n in marked else ' '} {line}"
            for n, line in enumerate(lines[:MAX_LINES], u.start)
        ]
        if len(lines) > MAX_LINES:
            body.append(f"       ... ({len(lines) - MAX_LINES} more lines)")
        blocks.append("\n".join([head, *([f"note: {note}"] if note else []), *body]))
    parts.append("<candidates>\n" + "\n\n".join(blocks) + "\n</candidates>")
    parts.append(
        f"Return the numbers of all {len(units)} candidates, from the most to the least "
        "likely to need a change."
    )
    return "\n\n".join(parts)


def test_patch(task: Task) -> str:
    """The patch adding the failing tests: SWE-bench's, or for a mined task
    the fix commit's diff of its test files."""
    if task.test_patch or task.issue:
        return task.test_patch
    repo = Path(task.repo_path)
    paths = {
        path
        for c in changed_files(repo, task.base_commit, task.fix_commit)
        if (path := c.new_path or c.old_path) and is_test_path(path)
    }
    if not paths:
        return ""
    return git(repo, "diff", task.base_commit, task.fix_commit, "--", *sorted(paths))


def context_notes(
    candidates: list[str],
    retriever: Retriever,
    spectra: FailingTests,
    lines: dict[str, dict[int, float]],
) -> tuple[dict[str, str], dict[str, set[int]]]:
    """What the execution and the call graph say of each candidate, and the
    lines to mark in its source (``lines``: the line scores of the spectra)."""
    number = {uid: i for i, uid in enumerate(candidates, 1)}
    executed = spectra.executed()
    on_stack = {u for frames in spectra.stacks for u in frames}
    notes: dict[str, str] = {}
    marks: dict[str, set[int]] = {}
    for uid in candidates:
        ran = uid in executed
        said = ["the failing tests run it" if ran else "the failing tests do not run it"]
        marks[uid] = {n for n, s in lines.get(uid, {}).items() if s >= MARK}
        if uid in on_stack:
            said.append("it is on a failing test's traceback")
        linked = {**retriever.graph.static_of(uid), **retriever.graph.observed_of(uid)}
        others = sorted(number[v] for v in linked if v in number and v != uid)
        if others:
            said.append("calls or is called by " + ", ".join(f"[{n}]" for n in others))
        notes[uid] = "; ".join(said)
    return notes, marks


# ---------------------------------------------------------------------- LLM


def ask_claude(
    text: str, model: str = "haiku", timeout: int = 300, thinking: int | None = None
) -> dict:
    """One tool-less ``claude -p`` call: the ranking, what it cost, its tokens.
    ``thinking`` caps the thinking tokens (0: none); by default Claude Code's
    own budget, which on these prompts made the answer's cost."""
    cmd = [
        "claude", "-p", "--model", model, "--tools", "",
        "--system-prompt", SYSTEM, "--json-schema", json.dumps(SCHEMA),
        "--output-format", "json", "--setting-sources", "", "--strict-mcp-config",
        "--no-session-persistence",
    ]  # fmt: skip
    # An independent session: nothing inherited from a Claude Code running us.
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    if thinking is not None:
        env["MAX_THINKING_TOKENS"] = str(thinking)
    for _ in range(2):  # one retry, for API errors
        try:
            done = subprocess.run(
                cmd, input=text, capture_output=True, text=True, env=env,
                cwd=tempfile.gettempdir(), timeout=timeout,
            )  # fmt: skip
            out = json.loads(done.stdout)
        except (subprocess.TimeoutExpired, json.JSONDecodeError):
            continue
        answer = out.get("structured_output") or {}
        if not out.get("is_error") and isinstance(answer.get("ranking"), list):
            usage = out.get("usage") or {}
            return {
                "ranking": answer["ranking"],
                "cost_usd": out.get("total_cost_usd", 0.0),
                "input_tokens": usage.get("input_tokens", 0)
                + usage.get("cache_read_input_tokens", 0)
                + usage.get("cache_creation_input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
            }
    return {"ranking": [], "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0, "failed": True}


def reordered(candidates: list[str], answer: list, rest: list[str]) -> list[str]:
    """The LLM's order over the candidates (valid numbers, first mention), the
    candidates it left out in their first-stage order, then the rest."""
    chosen = []
    for n in answer:
        if isinstance(n, int) and 1 <= n <= len(candidates) and candidates[n - 1] not in chosen:
            chosen.append(candidates[n - 1])
    return chosen + [u for u in candidates if u not in chosen] + rest


# ---------------------------------------------------------------------- run


def rerank(
    tasks: list[Task],
    workdir: Path,
    stages: list[Stage],
    output: Path,
    *,
    ask: Callable[[str], dict] = ask_claude,
    jobs: int = 4,
    dense_power: float = 2.0,
    max_cost: float | None = None,
    echo: Callable[[str], None] = print,
) -> list[dict]:
    """Ask every stage on every reproduced task (resuming ``output``); one row
    per first-stage ranking and one per LLM answer. Stops asking once
    ``max_cost`` dollars are spent (it may go over by the ``jobs`` calls out
    when it is reached)."""
    rows = [json.loads(line) for line in output.read_text().splitlines()] if output.exists() else []
    done = {(r["task"], r["method"]) for r in rows}
    spent = sum(r.get("cost_usd", 0.0) for r in rows)
    dense = None
    if any(s.method.startswith("dense") for s in stages):
        from .dense import EmbeddingCache, SentenceEncoder

        dense = (SentenceEncoder(), EmbeddingCache(workdir / "dense" / "embeddings.sqlite"))
    histories: dict[str, dict[str, list[str]]] = {}
    output.parent.mkdir(parents=True, exist_ok=True)
    pending: list[tuple[Future, dict, list[str], list[str], set[str], CorpusView]] = []

    def write(row: dict) -> None:
        rows.append(row)
        with output.open("a") as fh:
            fh.write(json.dumps(row) + "\n")

    def collect(until: int) -> None:
        """Record the answers in, waiting until at most ``until`` calls are out."""
        while len(pending) > until:
            wait([p[0] for p in pending], return_when=FIRST_COMPLETED)
            collect_done()

    def collect_done() -> None:
        nonlocal spent
        for item in [p for p in pending if p[0].done()]:
            future, row, candidates, rest, gold, view = item
            answer = future.result()
            spent += answer["cost_usd"]
            ranking = reordered(candidates, answer.pop("ranking"), rest)
            position = {uid: i + 1 for i, uid in enumerate(ranking)}
            row.update(evaluate(ranking, gold, view), **answer)
            row["gold_ranks"] = {g: position.get(g) for g in sorted(gold)}
            write(row)
            pending.remove(item)
            echo(f"{row['task']} {row['method']}: mrr {row['mrr']:.2f} (${spent:.2f} spent)")

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for ws, group in _by_workspace(tasks, workdir).items():
            todo = [t for t in group if any((t.id, s.name) not in done for s in stages)]
            status = read_status(ws)
            if not todo or not status.get("traced"):
                continue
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
                spectra = load_spectra(ws, store, retriever.corpus, status)
                if not spectra:
                    continue
                view = retriever.corpus.view()
                lines: dict[str, dict[int, float]] | None = None  # line scores, once
                for task in todo:
                    gold = set(task.gold)
                    if not gold:
                        continue
                    query = task.query("issue" if task.issue else "masked")
                    tests = sorted(failing.failing_names(failing.read_repro(ws) or {}))
                    for stage in stages:
                        if (task.id, stage.name) in done:
                            continue
                        # At most `jobs` calls out: the budget is known before the next one.
                        collect(until=jobs - 1)
                        if max_cost is not None and spent >= max_cost:
                            echo(f"stopped: ${spent:.2f} spent, the budget is ${max_cost:.2f}")
                            collect(until=0)
                            return rows
                        scores = failing.rank_scores(retriever, spectra, stage.method, query)
                        ranking = rank(retriever.corpus, scores)
                        base = {"kind": "result", "task": task.id, "regime": stage.regime}
                        if (task.id, stage.method) not in done:
                            position = {uid: i + 1 for i, uid in enumerate(ranking)}
                            write(
                                {
                                    **base,
                                    "method": stage.method,
                                    **evaluate(ranking, gold, view),
                                    "gold_ranks": {g: position.get(g) for g in sorted(gold)},
                                }
                            )
                            done.add((task.id, stage.method))
                        candidates, rest = ranking[: stage.k], ranking[stage.k :]
                        notes, marks = None, None
                        if stage.context:
                            if lines is None:
                                lines = spectra.layers.line_scores() if spectra.layers else {}
                            notes, marks = context_notes(candidates, retriever, spectra, lines)
                        text = prompt(
                            task,
                            [retriever.corpus.units[u] for u in candidates],
                            tests=tests if stage.test else (),
                            notes=notes,
                            marks=marks,
                        )
                        row = {
                            **base,
                            "method": stage.name,
                            "stage": stage.method,
                            "k": stage.k,
                            "gold_in_candidates": len(gold & set(candidates)) / len(gold),
                            "prompt_chars": len(text),
                        }
                        pending.append((pool.submit(ask, text), row, candidates, rest, gold, view))
                        done.add((task.id, stage.name))
                    collect_done()
            finally:
                store.close()
        collect(until=0)
    return rows


# ------------------------------------------------------------------ summary


def summary(rows: list[dict]) -> str:
    """Per LLM stage: means over its tasks, the ceiling its candidates set,
    what it cost, and its gain over its own first stage (paired)."""
    by: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        if r.get("kind") == "result":
            by[r["method"]][r["task"]] = r
    metrics = ("acc@1", "acc@5", "mrr", "file_acc@1")
    lines = [
        "| method | tasks | " + " | ".join(metrics) + " | gold in candidates | $ / task |",
        "|---|---|" + "---|" * (len(metrics) + 2),
    ]
    for method, cells in by.items():
        n = len(cells)
        means = [sum(c[m] for c in cells.values()) / n for m in metrics]
        stage = next(iter(cells.values())).get("stage")
        ceiling = f"{sum(c['gold_in_candidates'] for c in cells.values()) / n:.2f}" if stage else ""
        cost = f"{sum(c.get('cost_usd', 0.0) for c in cells.values()) / n:.4f}" if stage else ""
        lines.append(
            f"| {method} | {n} | "
            + " | ".join(f"{x:.2f}" for x in means)
            + f" | {ceiling} | {cost} |"
        )
    lines += ["", "Each LLM stage against its first stage (Δ mean [95% CI], wins/losses):", ""]
    for method, cells in by.items():
        stage = next(iter(cells.values())).get("stage")
        if not stage or stage not in by:
            continue
        common = sorted(set(cells) & set(by[stage]))
        said = []
        for m in ("acc@1", "mrr"):
            d = [cells[t][m] - by[stage][t][m] for t in common]
            mean, lo, hi = bootstrap(d)
            wins, losses = sum(x > 0 for x in d), sum(x < 0 for x in d)
            said.append(f"{m} {mean:+.3f} [{lo:+.3f}, {hi:+.3f}] {wins}/{losses}")
        failed = sum(bool(cells[t].get("failed")) for t in common)
        tail = f" ({failed} unanswered)" if failed else ""
        lines.append(f"- {method} (n={len(common)}): " + "; ".join(said) + tail)
    return "\n".join(lines)
