"""code-behaved-bench: mine tasks, prepare workspaces, run methods, report."""

from __future__ import annotations

import os
from pathlib import Path

import click

from . import agent, swebench
from . import run as bench
from .mine import DEFAULT_PATTERN, mine
from .tasks import ALL_REGIMES, read_tasks, write_tasks


def _default_workdir() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(cache) / "code-behaved" / "bench"


_WORKDIR = click.option(
    "--workdir",
    type=click.Path(file_okay=False, path_type=Path),
    default=_default_workdir,
    show_default="~/.cache/code-behaved/bench",
    help="Where base commits are checked out, indexed and traced.",
)
_FILE = click.Path(dir_okay=False, path_type=Path)


def _parse_layers(_ctx, param, value: str) -> tuple[str, ...]:
    from ..tracing.layers import LAYERS

    layers = LAYERS if value == "all" else tuple(x for x in value.split(",") if x)
    if set(layers) - set(LAYERS):
        raise click.BadParameter(f"known layers: {', '.join(LAYERS)}", param=param)
    return layers


_LAYERS = click.option(
    "-l",
    "--layers",
    default="",
    callback=_parse_layers,
    help="Trace layers, comma-separated, or all (see `code-behaved trace`).",
)


@click.group()
def main() -> None:
    """Localization benchmark mined from a repository's fix history."""


@main.command("mine")
@click.argument("repo", type=click.Path(file_okay=False, path_type=Path))
@click.option("-o", "--output", type=_FILE, required=True, help="Tasks JSONL to write.")
@click.option("--pattern", default=DEFAULT_PATTERN, show_default=True, help="Subject regex.")
@click.option("--limit", type=int, help="Stop after this many tasks.")
@click.option("--name", help="Repository name in task ids [default: directory name].")
@_WORKDIR
def mine_command(
    repo: Path, output: Path, pattern: str, limit: int | None, name: str | None, workdir: Path
) -> None:
    """Turn REPO's fix commits into tasks (gold = units the fix touched)."""
    tasks, report = mine(repo, workdir, pattern=pattern, limit=limit, name=name)
    write_tasks(output, tasks)
    click.echo(f"{report.matched} matching commits -> {report.tasks} tasks in {output}")
    for reason, n in sorted(report.skipped.items()):
        click.echo(f"  skipped {n}: {reason}")


@main.command()
@click.argument("tasks", type=_FILE)
@click.option("--python", help="Interpreter for the tests [default: REPO/.venv/bin/python].")
@click.option("--no-trace", is_flag=True, help="Index only (static methods).")
@click.option("-j", "--jobs", default=1, show_default=True, help="Workspaces prepared at once.")
@click.option("--keep-traces", is_flag=True, help="Keep raw trace files after ingestion.")
@_LAYERS
@_WORKDIR
def prepare(
    tasks: Path,
    python: str | None,
    no_trace: bool,
    jobs: int,
    keep_traces: bool,
    layers: tuple[str, ...],
    workdir: Path,
) -> None:
    """Check out, index and trace the base commit of every task (cached)."""
    statuses = bench.prepare(
        read_tasks(tasks),
        workdir,
        python=python,
        trace=not no_trace,
        jobs=jobs,
        keep_traces=keep_traces,
        layers=layers,
        echo=click.echo,
    )
    traced = sum(bool(s.get("traced")) for s in statuses)
    click.echo(f"{len(statuses)} workspaces ready, {traced} traced")


@main.command("reproduce")
@click.argument("tasks", type=_FILE)
@click.option("--python", help="Interpreter for the tests [default: REPO/.venv/bin/python].")
@click.option("-j", "--jobs", default=1, show_default=True, help="Tasks reproduced at once.")
@_LAYERS
@_WORKDIR
def reproduce_command(
    tasks: Path, python: str | None, jobs: int, layers: tuple[str, ...], workdir: Path
) -> None:
    """Run each fix's tests on the code before the fix, under the tracer (cached)."""
    results = bench.reproduce(
        read_tasks(tasks), workdir, python=python, jobs=jobs, layers=layers, echo=click.echo
    )
    failing = sum(any(t["outcome"] == "failed" for t in r["tests"].values()) for r in results)
    click.echo(f"{failing} of {len(results)} tasks reproduced by a failing test")


@main.command("run")
@click.argument("tasks", type=_FILE)
@click.option("-o", "--output", type=_FILE, required=True, help="Results JSONL to write.")
@click.option(
    "-m",
    "--method",
    "methods",
    multiple=True,
    type=click.Choice(bench.ALL_METHODS),
    help="Methods [default: all but the dense ones, which need the `dense` extra].",
)
@click.option(
    "-r",
    "--regime",
    "regimes",
    multiple=True,
    type=click.Choice(ALL_REGIMES),
    help="Query forms [default: issue for SWE-bench tasks, title/masked/message otherwise].",
)
@click.option(
    "--dense-power",
    default=1.0,
    show_default=True,
    help="Exponent on dense scores before they are fused: the dense ranking is unchanged, "
    "its scores decay faster (2 gives about BM25's decay on SWE-bench).",
)
@_WORKDIR
def run_command(
    tasks: Path,
    output: Path,
    methods: tuple[str, ...],
    regimes: tuple[str, ...],
    dense_power: float,
    workdir: Path,
) -> None:
    """Rank every unit for every task with every method; write metrics."""
    rows = bench.run(
        read_tasks(tasks),
        workdir,
        methods=methods or bench.METHODS,
        regimes=regimes or None,
        dense_power=dense_power,
    )
    bench.write_rows(output, rows)
    click.echo(bench.report(rows))


@main.command("report")
@click.argument("results", type=_FILE)
@click.option("-o", "--output", type=_FILE, help="Also write the report there (Markdown).")
@click.option("--baseline", default="bm25", show_default=True)
def report_command(results: Path, output: Path | None, baseline: str) -> None:
    """Aggregate a results file: means, bootstrap intervals, paired deltas."""
    text = bench.report(bench.read_rows(results), baseline)
    if output:
        output.write_text(text)
    click.echo(text)


@main.command("rerank")
@click.argument("tasks", type=_FILE)
@click.option("-o", "--output", type=_FILE, required=True, help="Results JSONL (resumed).")
@click.option(
    "-s",
    "--stage",
    "stages",
    multiple=True,
    required=True,
    help="METHOD:K[:test][:context], e.g. dense:30 or dense+sbfl-lines:30:context.",
)
@click.option("--model", default="haiku", show_default=True)
@click.option("--thinking", type=int, help="Max thinking tokens (0: none) [default: Claude's].")
@click.option("-j", "--jobs", default=4, show_default=True, help="LLM calls at once.")
@click.option("--dense-power", default=2.0, show_default=True)
@click.option("--max-cost", type=float, help="Stop asking once this many USD are spent.")
@click.option("--limit", type=int, help="At most this many tasks.")
@_WORKDIR
def rerank_command(
    tasks: Path,
    output: Path,
    stages: tuple[str, ...],
    model: str,
    thinking: int | None,
    jobs: int,
    dense_power: float,
    max_cost: float | None,
    limit: int | None,
    workdir: Path,
) -> None:
    """A cascade: a first-stage ranking's top K, reordered by an LLM (claude -p)."""
    from functools import partial

    from . import rerank

    chosen = read_tasks(tasks)
    rows = rerank.rerank(
        chosen[:limit] if limit else chosen,
        workdir,
        [rerank.Stage.parse(s) for s in stages],
        output,
        ask=partial(rerank.ask_claude, model=model, thinking=thinking),
        jobs=jobs,
        dense_power=dense_power,
        max_cost=max_cost,
        echo=click.echo,
    )
    click.echo(rerank.summary(rows))


@main.command("agent")
@click.argument("tasks", type=_FILE)
@click.option("--python", required=True, help="Interpreter of the repository's tests.")
@click.option("-n", "--count", default=10, show_default=True, help="Tasks to sample.")
@click.option("--only", multiple=True, help="Run these task ids instead of sampling.")
@click.option("--seed", default=0, show_default=True)
@click.option("--reps", default=1, show_default=True, help="Runs per task and condition.")
@click.option("--condition", "conditions", multiple=True, type=click.Choice(agent.CONDITIONS))
@click.option("--model", default="sonnet", show_default=True)
@click.option("--budget", default=2.0, show_default=True, help="Max USD per run.")
@click.option("--timeout", default=1200, show_default=True, help="Max seconds per run.")
@click.option("-j", "--jobs", default=2, show_default=True, help="Agents at once.")
@click.option("--out-dir", type=click.Path(file_okay=False, path_type=Path), required=True)
@_WORKDIR
def agent_command(
    tasks: Path,
    python: str,
    count: int,
    only: tuple[str, ...],
    seed: int,
    reps: int,
    conditions: tuple[str, ...],
    model: str,
    budget: float,
    timeout: int,
    jobs: int,
    out_dir: Path,
    workdir: Path,
) -> None:
    """Claude Code fixing reproduced bugs, with and without code-behaved."""
    all_tasks = read_tasks(tasks)
    chosen = (
        [t for t in all_tasks if t.id in only]
        if only
        else agent.select(all_tasks, workdir, count, seed)
    )
    click.echo(f"{len(chosen)} tasks: {', '.join(t.id for t in chosen)}")
    rows = agent.run_all(
        chosen,
        workdir,
        out_dir,
        python=python,
        conditions=conditions or agent.CONDITIONS,
        reps=reps,
        model=model,
        budget=budget,
        timeout=timeout,
        jobs=jobs,
        echo=click.echo,
    )
    bench.write_rows(out_dir / "results.jsonl", rows)
    click.echo(agent.summary(rows))


@main.command("agent-report")
@click.argument("tasks", type=_FILE)
@click.argument(
    "out_dirs", nargs=-1, required=True, type=click.Path(file_okay=False, path_type=Path)
)
def agent_report_command(tasks: Path, out_dirs: tuple[Path, ...]) -> None:
    """Summarize agent runs (one or more --out-dir), with localization speed."""
    all_tasks = read_tasks(tasks)
    rows = []
    for out_dir in out_dirs:
        rows += agent.with_localization(
            bench.read_rows(out_dir / "results.jsonl"), all_tasks, out_dir
        )
    click.echo(agent.summary(rows))


@main.command("swebench")
@click.argument("dataset", default="verified")
@click.option("-o", "--output", type=_FILE, required=True, help="Tasks JSONL to write.")
@click.option("--repo", "repos", multiple=True, help="Only this repository (owner/name).")
@click.option("--instance", "instances", multiple=True, help="Only this instance id.")
@click.option("--limit", type=int, help="At most this many instances.")
@click.option("-j", "--jobs", default=4, show_default=True, help="Instances converted at once.")
@click.option(
    "--repos-dir",
    type=click.Path(file_okay=False, path_type=Path),
    help="Where repositories are cloned [default: WORKDIR/../repos].",
)
@_WORKDIR
def swebench_command(
    dataset: str,
    output: Path,
    repos: tuple[str, ...],
    instances: tuple[str, ...],
    limit: int | None,
    jobs: int,
    repos_dir: Path | None,
    workdir: Path,
) -> None:
    """Import SWE-bench (verified, lite, or a Hugging Face id) as tasks."""
    tasks = swebench.import_tasks(
        dataset,
        workdir,
        repos_dir or workdir.parent / "repos",
        repos=repos,
        instances=instances,
        limit=limit,
        jobs=jobs,
        echo=click.echo,
    )
    write_tasks(output, tasks)
    empty = sum(not t.gold for t in tasks)
    click.echo(
        f"{len(tasks)} tasks in {output}" + (f" ({empty} without gold units)" if empty else "")
    )


@main.command("swebench-trace")
@click.argument("tasks", type=_FILE)
@click.option("--instance", "instances", multiple=True, help="Only this instance id.")
@click.option("--limit", type=int, help="At most this many tasks.")
@click.option("-j", "--jobs", default=2, show_default=True, help="Containers at once.")
@click.option("--timeout", default=3600, show_default=True, help="Max seconds per instance.")
@click.option(
    "--remove-images", is_flag=True, help="Delete each image it pulled, after use (disk)."
)
@_LAYERS
@click.option("--retrace", is_flag=True, help="Trace again the tasks already traced.")
@_WORKDIR
def swebench_trace_command(
    tasks: Path,
    instances: tuple[str, ...],
    limit: int | None,
    jobs: int,
    timeout: int,
    remove_images: bool,
    layers: tuple[str, ...],
    retrace: bool,
    workdir: Path,
) -> None:
    """Run each SWE-bench task's tests in its official image, traced."""
    chosen = [t for t in read_tasks(tasks) if not instances or t.id in instances]
    chosen = chosen[:limit] if limit else chosen
    statuses = swebench.trace_all(
        chosen,
        workdir,
        jobs=jobs,
        timeout=timeout,
        remove_images=remove_images,
        layers=layers,
        retrace=retrace,
        echo=click.echo,
    )
    reproduced = sum(s.get("f2p_failing", 0) > 0 for s in statuses)
    click.echo(f"{sum(s['traced'] for s in statuses)} traced, {reproduced} reproduced")


@main.command("agent-swebench")
@click.argument("tasks", type=_FILE)
@click.option("-n", "--count", default=10, show_default=True, help="Reproduced tasks to sample.")
@click.option("--only", multiple=True, help="Run these task ids instead of sampling.")
@click.option("--seed", default=0, show_default=True)
@click.option("--reps", default=1, show_default=True, help="Runs per task and condition.")
@click.option("--condition", "conditions", multiple=True, type=click.Choice(agent.CONDITIONS))
@click.option("--model", default="sonnet", show_default=True)
@click.option("--budget", default=3.0, show_default=True, help="Max USD per run.")
@click.option("--timeout", default=1800, show_default=True, help="Max seconds per run.")
@click.option("-j", "--jobs", default=2, show_default=True, help="Agents (and containers) at once.")
@click.option("--out-dir", type=click.Path(file_okay=False, path_type=Path), required=True)
@_WORKDIR
def agent_swebench_command(
    tasks: Path,
    count: int,
    only: tuple[str, ...],
    seed: int,
    reps: int,
    conditions: tuple[str, ...],
    model: str,
    budget: float,
    timeout: int,
    jobs: int,
    out_dir: Path,
    workdir: Path,
) -> None:
    """Claude Code resolving traced SWE-bench issues, with and without code-behaved."""
    import random

    from . import swebench_agent
    from .failing import read_repro
    from .mine import workspace

    def reproduced(task) -> bool:
        repro = read_repro(workspace(workdir, task.repo, task.base_commit)) or {}
        return any(r["outcome"] == "failed" for r in repro.get("tests", {}).values())

    all_tasks = read_tasks(tasks)
    candidates = [t for t in all_tasks if reproduced(t)]
    chosen = (
        [t for t in all_tasks if t.id in only]
        if only
        else random.Random(seed).sample(candidates, min(count, len(candidates)))
    )
    click.echo(
        f"{len(candidates)} reproduced; running {len(chosen)}: {', '.join(t.id for t in chosen)}"
    )

    def one(task, condition, rep):
        return swebench_agent.run_one(
            task, condition, rep, workdir, out_dir, model=model, budget=budget, timeout=timeout
        )

    rows = agent.run_all(
        chosen, workdir, out_dir, python="", conditions=conditions or agent.CONDITIONS,
        reps=reps, jobs=jobs, echo=click.echo, run=one,
    )  # fmt: skip
    bench.write_rows(out_dir / "results.jsonl", rows)
    click.echo(agent.summary(rows))


@main.command("agent-swebench-regrade")
@click.argument("tasks", type=_FILE)
@click.argument("out_dir", type=click.Path(file_okay=False, path_type=Path))
@_WORKDIR
def agent_swebench_regrade_command(tasks: Path, out_dir: Path, workdir: Path) -> None:
    """Grade finished SWE-bench agent runs again from their saved patches."""
    import json

    from . import swebench_agent
    from .mine import workspace

    by_id = {t.id: t for t in read_tasks(tasks)}
    for result in sorted(out_dir.glob("*/*/result.json")):
        row = json.loads(result.read_text())
        task = by_id[row["task"]]
        [instance] = swebench_agent.fetch_dataset_for_ids([task.id], workdir)
        ws = workspace(workdir, task.repo, task.base_commit)
        verdict = swebench_agent.regrade(task, instance, result.parent, ws)
        changed = verdict["resolved"] != row["resolved"]
        row.update(verdict)
        result.write_text(json.dumps(row, indent=2))
        click.echo(
            f"{task.id} {row['condition']}#{row['rep']}: {verdict['grade']}"
            + (" (changed)" if changed else "")
        )
