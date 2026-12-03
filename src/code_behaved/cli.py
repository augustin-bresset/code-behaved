"""code-behaved command line."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import wraps
from pathlib import Path

import click

from . import levels as levels_module
from . import query
from . import render as render_module
from .graph import behavioral, build
from .store import STATE_DIR, Store, StoreNotFound
from .suspects import find_suspects
from .tracing.layers import LAYERS
from .tracing.runner import run_pytest

_PATH = click.Path(file_okay=False, path_type=Path)


@click.group()
@click.version_option(package_name="code-behaved")
def main() -> None:
    """Behavioral code graph: static calls merged with what the tests actually run."""


# ------------------------------------------------------------------- building


@main.command()
@click.option("-r", "--repo", type=_PATH, default=".", show_default=True)
def index(repo: Path) -> None:
    """Parse the repository into the static graph (re-merges existing traces)."""
    _echo_index(build.index(repo))


@main.command(context_settings={"ignore_unknown_options": True})
@click.option("-r", "--repo", type=_PATH, default=".", show_default=True)
@click.option("--python", help="Interpreter to run pytest with [default: REPO/.venv/bin/python].")
@click.option(
    "-l",
    "--layers",
    default="",
    help=f"Extra trace layers, comma-separated: {', '.join(LAYERS)}, or all.",
)
@click.argument("pytest_args", nargs=-1, type=click.UNPROCESSED)
def trace(repo: Path, python: str | None, layers: str, pytest_args: tuple[str, ...]) -> None:
    """Index, run the test suite under the tracer, and ingest the trace.

    Extra arguments go to pytest: `code-behaved trace -- -x tests/unit`.
    """
    chosen = LAYERS if layers == "all" else tuple(x for x in layers.split(",") if x)
    unknown = set(chosen) - set(LAYERS)
    if unknown:
        raise click.BadParameter(f"unknown layers {sorted(unknown)}", param_hint="--layers")
    repo = repo.resolve()
    _echo_index(build.index(repo))
    out = repo / STATE_DIR / "trace.jsonl"
    code = run_pytest(repo, out, python, pytest_args, layers=chosen)
    if not out.exists():
        raise click.ClickException(f"pytest exited with code {code} and wrote no trace")
    if code == 1:
        click.secho("some tests failed; their traces are kept", fg="yellow")
    elif code != 0:
        click.secho(f"pytest exited with code {code}; ingesting what was traced", fg="yellow")
    _echo_ingest(build.ingest(repo, out))


@main.command()
@click.argument("trace_file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("-r", "--repo", type=_PATH, help="Repository root [default: nearest index].")
@click.option("--append", is_flag=True, help="Add to the traces already ingested.")
def ingest(trace_file: Path, repo: Path | None, append: bool) -> None:
    """Ingest a trace file (code-behaved or `pytest --cgr-trace` JSONL)."""
    root = repo.resolve() if repo else _open(None).repo
    _echo_ingest(build.ingest(root, trace_file, append=append))


# -------------------------------------------------------------------- queries


def _query_command(fn: Callable) -> Callable:
    """Shared --repo/--json options and error reporting for read commands."""

    @click.option("-r", "--repo", type=_PATH, help="Repository root [default: nearest index].")
    @click.option("--json", "as_json", is_flag=True, help="Print JSON.")
    @wraps(fn)
    def wrapper(repo: Path | None, as_json: bool, **kwargs):
        store = _open(repo)
        try:
            result = fn(store, **kwargs)
        except query.AmbiguousSymbol as e:
            shown = "\n  ".join(e.candidates[:20])
            more = f"\n  ... {len(e.candidates) - 20} more" if len(e.candidates) > 20 else ""
            raise click.ClickException(f"{e}, be more specific:\n  {shown}{more}") from e
        except query.SymbolNotFound as e:
            raise click.ClickException(str(e)) from e
        finally:
            store.close()
        data, render = result
        if as_json:
            click.echo(json.dumps(data, indent=2))
        else:
            render()

    return wrapper


def _tree_command(direction: str):
    arrow = "←" if direction == "callers" else "→"

    @click.argument("symbol")
    @click.option("-d", "--depth", default=1, show_default=True, help="Levels to expand.")
    @click.option("--static", "only", flag_value="static", help="Only statically known edges.")
    @click.option("--dynamic", "only", flag_value="dynamic", help="Only edges seen at runtime.")
    @click.option("--limit", default=25, show_default=True, help="Max children per node.")
    @_query_command
    def command(store: Store, symbol: str, depth: int, only: str | None, limit: int):
        nid = query.resolve_symbol(store, symbol)
        tree = query.call_tree(store, nid, direction, depth, only, limit)
        return tree, lambda: click.echo(render_module.tree(tree, arrow))

    command.__doc__ = (
        "Functions that call SYMBOL." if direction == "callers" else "Functions SYMBOL calls."
    )
    return command


main.command("callers")(_tree_command("callers"))
main.command("callees")(_tree_command("callees"))


@main.command()
@click.argument("source")
@click.argument("target")
@click.option("--observed-only", is_flag=True, help="Only follow edges seen at runtime.")
@_query_command
def path(store: Store, source: str, target: str, observed_only: bool):
    """Cheapest call chain from SOURCE to TARGET (observed edges preferred)."""
    a, b = query.resolve_symbol(store, source), query.resolve_symbol(store, target)
    chain = query.shortest_path(store, a, b, observed_only=observed_only)

    def render() -> None:
        if not chain:
            click.echo(f"no call path from {a} to {b}")
            return
        click.echo(f"{chain[0]['id']}  {render_module.where(chain[0])}")
        for step in chain[1:]:
            label, where = render_module.edge_label(step["edge"]), render_module.where(step)
            click.echo(f"  → {step['id']}  {label}  {where}")

    return chain, render


@main.command()
@click.argument("symbol")
@click.option("-k", "--top", "k", default=10, show_default=True)
@click.option("--tests", "include_tests", is_flag=True, help="Include test functions.")
@_query_command
def related(store: Store, symbol: str, k: int, include_tests: bool):
    """Functions that run in the same tests as SYMBOL, ranked by NPMI."""
    nid = query.resolve_symbol(store, symbol)
    mine, total, ranked = behavioral.related(store, nid, k, include_tests=include_tests)
    data = {
        "id": nid,
        "traces": mine,
        "total_traces": total,
        "related": [r.as_dict() for r in ranked],
    }

    def render() -> None:
        if not total:
            click.echo("no trace data: run `code-behaved trace` first")
            return
        click.echo(f"{nid} runs in {mine} of {total} traced tests")
        if ranked:
            click.echo("   npmi  shared  symbol")
        for r in ranked:
            click.echo(f"  {r.npmi:5.2f}  {r.shared:>3}/{r.traces:<3} {r.id}")

    return data, render


@main.command()
@click.argument("paths", nargs=-1)
@click.option("--grep", "greps", multiple=True, help="Only names containing WORD (repeatable).")
@click.option("--tests", "include_tests", is_flag=True, help="Include test code.")
@click.option("--signatures", is_flag=True, help="Show signatures.")
@_query_command
def outline(
    store: Store,
    paths: tuple[str, ...],
    greps: tuple[str, ...],
    include_tests: bool,
    signatures: bool,
):
    """Map of the code: directories, the files of a directory, or a file's classes and functions.

    PATH is relative to the repository root, or absolute inside it.
    """
    result = query.outline(store, paths, greps, include_tests, signatures)
    return result, lambda: click.echo(render_module.outline(result))


@main.command()
@click.argument("symbol")
@_query_command
def tests(store: Store, symbol: str):
    """Tests whose execution reaches SYMBOL."""
    nid = query.resolve_symbol(store, symbol)
    found = query.tests_for(store, nid)

    def render() -> None:
        click.echo(render_module.tests(nid, found))

    return {"id": nid, "tests": found}, render


@main.command()
@_query_command
def stats(store: Store):
    """Graph size, static vs runtime agreement, coverage, trace layers."""
    data = query.stats(store)
    data["layers"] = query.layer_stats(store)

    def render() -> None:
        nodes = ", ".join(f"{n} {t}" for t, n in sorted(data["nodes"].items()))
        click.echo(f"nodes      {nodes}")
        if data["dynamic_only_nodes"]:
            click.secho(
                f"           {data['dynamic_only_nodes']} runtime frames without a static node",
                fg="yellow",
            )
        edges = ", ".join(f"{n} {t}" for t, n in sorted(data["edges"].items()))
        click.echo(f"edges      {edges}")
        calls = data["calls"]
        click.echo(
            f"calls      {calls['exact']} exact, {calls['heuristic']} heuristic (static); "
            f"{calls['trace_confirmed']} trace_confirmed, {calls['dynamic']} dynamic-only"
        )
        click.echo(f"traces     {data['traces']} tests")
        if not data["traces"]:
            return
        for res, v in sorted(data["static_precision"].items()):
            click.echo(
                f"precision  {res:<9} {_pct(v['rate'])} of {v['edges']} static edges whose "
                "caller ran were observed"
            )
        click.echo(
            f"recall     {_pct(data['static_recall'])} of observed edges predicted statically"
        )
        cov = data["coverage"]
        click.echo(
            f"coverage   {_pct(cov['rate'])} of functions/methods ran "
            f"({cov['executed']}/{cov['callables']})"
        )
        _render_layers(data["layers"])

    return data, render


def _render_layers(layers: dict) -> None:
    if "lines" in layers:
        v = layers["lines"]
        rate = v["lines_run"] / v["static_span"] if v["static_span"] else None
        click.echo(
            f"lines      {_pct(rate)} of the static line spans of the {v['functions']} functions "
            f"run were executed; {v['rows']} rows, {v['bytes'] / 1024:.0f} KiB"
        )
    if "exceptions" in layers:
        v = layers["exceptions"]
        click.echo(f"exceptions {v['raised']} raised in project functions, {v['handled']} caught")
    if "values" in layers:
        v = layers["values"]
        click.echo(
            f"values     {v['shapes']} return shapes; {v['mixed']} of {v['functions']} "
            "functions return more than one"
        )
    if "context" in layers:
        v = layers["context"]
        click.echo(
            f"contexts   {v['contexts']} calling contexts over {v['functions']} functions "
            f"(up to {v['most']} for one)"
        )
    if "order" in layers:
        v = layers["order"]
        click.echo(
            f"order      {v['calls']} calls in sequence, {v['bytes'] / 1024:.0f} KiB; "
            f"{v['truncated']} tests truncated"
        )


@main.command("levels")
@_query_command
@click.option("-k", "--kind", "kinds", multiple=True,
              type=click.Choice(["cycle", "mixed", "pass-through", "hub"]),
              help="Only these flags.")  # fmt: skip
@click.option("-n", "--limit", default=15, show_default=True, help="Flags shown per kind.")
def levels_command(store: Store, kinds: tuple[str, ...], limit: int):
    """Levels of abstraction, where code and trace volume sit, and flags."""
    found = levels_module.compute(store)
    summary = levels_module.report(store, found)
    rows = [r for r in levels_module.flag_rows(found) if not kinds or r["kind"] in kinds]
    data = {**summary, "flags": rows}

    def render() -> None:
        histogram = ", ".join(f"{lv}: {n}" for lv, n in summary["histogram"].items())
        click.echo(f"function levels  {histogram}")
        modules = ", ".join(f"{lv}: {n}" for lv, n in summary["modules"].items())
        click.echo(f"module levels    {modules}")
        largest = summary["largest_cycle"]
        if largest["functions"]:
            click.echo(
                f"largest cycle    {largest['functions']} functions of {largest['modules']} "
                f"modules, level {largest['level']} "
                f"({largest['functions'] / summary['functions']:.0%} of the functions)"
            )
        bands = summary["bands"]
        totals = {k: sum(b[k] for b in bands.values()) for k in next(iter(bands.values()))}
        shown = [k for k, total in totals.items() if total]
        click.echo("band    " + "".join(f"{k:>11}" for k in shown))
        for name, b in bands.items():
            click.echo(f"{name:<7} " + "".join(f"{b[k] / totals[k]:>11.0%}" for k in shown))
        if summary["hot"]:
            click.echo("most called")
            for h in summary["hot"][:5]:
                click.echo(f"  {h['calls']:>9}  level {h['level']:<2} {h['node']}")
        by_kind: dict[str, list[dict]] = {}
        for r in rows:
            by_kind.setdefault(r["kind"], []).append(r)
        for kind, found_rows in by_kind.items():
            click.secho(f"{kind} ({len(found_rows)})", fg="yellow")
            for r in found_rows[:limit]:
                click.echo(f"  {r['node']} [level {r['level']}]: {r['detail']}")

    return data, render


@main.command("suspects")
@click.argument("tests", nargs=-1, required=True)
@click.option("-d", "--description", default="", help="The bug report, in words.")
@click.option("-r", "--repo", type=_PATH, default=".", show_default=True)
@click.option("--python", help="Interpreter for the tests [default: REPO/.venv/bin/python].")
@click.option("-k", "--limit", default=15, show_default=True)
@click.option("--json", "as_json", is_flag=True, help="Print JSON.")
def suspects_command(
    tests: tuple[str, ...],
    description: str,
    repo: Path,
    python: str | None,
    limit: int,
    as_json: bool,
) -> None:
    """Run failing TESTS under the tracer and rank the functions likely at fault."""
    result = find_suspects(repo, list(tests), description, python=python, limit=limit)
    click.echo(json.dumps(result, indent=2) if as_json else render_module.suspects(result))


@main.command()
@click.option("-r", "--repo", type=_PATH, default=".", show_default=True)
@click.option("--python", help="Interpreter for the tests [default: REPO/.venv/bin/python].")
@click.option(
    "--sandbox",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Run tests in a benchmark sandbox container (its state file).",
)
def mcp(repo: Path, python: str | None, sandbox: Path | None) -> None:
    """Serve suspects, callers, callees and tests_for over MCP (stdio)."""
    try:
        from .mcp_server import create_server
    except ImportError as e:
        raise click.ClickException("the MCP server needs: pip install 'code-behaved[mcp]'") from e
    runner = None
    if sandbox:
        from .bench.swebench_agent import container_runner

        runner = container_runner(sandbox)
    create_server(repo, python, runner).run()


# -------------------------------------------------------------------- output


def _open(repo: Path | None) -> Store:
    try:
        return Store.open(repo) if repo else Store.find(Path.cwd())
    except StoreNotFound as e:
        raise click.ClickException(str(e)) from e


def _echo_index(report: build.IndexReport) -> None:
    edges = ", ".join(f"{n} {t}" for t, n in sorted(report.edges.items()))
    click.echo(f"indexed {report.modules} modules: {report.nodes} nodes, {edges}")
    for error in report.errors:
        click.secho(f"  skipped (syntax error) {error}", fg="yellow")


def _echo_ingest(report: build.IngestReport) -> None:
    click.echo(
        f"ingested {report.records} call records: {report.edges} edges over {report.traces} tests"
    )
    if report.layers:
        click.echo(f"  with layers: {', '.join(report.layers)}")
    for reason, n in report.skipped.most_common():
        click.echo(f"  skipped {n} frames: {reason}")
    if report.dynamic_only:
        click.secho(f"  {len(report.dynamic_only)} frames have no static node:", fg="yellow")
        for nid in report.dynamic_only[:10]:
            click.echo(f"    {nid}")


def _pct(rate: float | None) -> str:
    return "  n/a" if rate is None else f"{rate:5.0%}"
