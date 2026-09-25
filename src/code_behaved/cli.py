"""code-behaved command line."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import wraps
from pathlib import Path

import click

from . import query
from .graph import behavioral, build
from .store import STATE_DIR, Store, StoreNotFound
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
@click.argument("pytest_args", nargs=-1, type=click.UNPROCESSED)
def trace(repo: Path, python: str | None, pytest_args: tuple[str, ...]) -> None:
    """Index, run the test suite under the tracer, and ingest the trace.

    Extra arguments go to pytest: `code-behaved trace -- -x tests/unit`.
    """
    repo = repo.resolve()
    _echo_index(build.index(repo))
    out = repo / STATE_DIR / "trace.jsonl"
    code = run_pytest(repo, out, python, pytest_args)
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
        return tree, lambda: _render_tree(tree, arrow)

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
        click.echo(f"{chain[0]['id']}  {_where(chain[0])}")
        for step in chain[1:]:
            click.echo(f"  → {step['id']}  {_edge_label(step['edge'])}  {_where(step)}")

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
@click.argument("symbol")
@_query_command
def tests(store: Store, symbol: str):
    """Tests whose execution reaches SYMBOL."""
    nid = query.resolve_symbol(store, symbol)
    found = query.tests_for(store, nid)

    def render() -> None:
        click.echo(f"{nid} is reached by {len(found)} test{'s' if len(found) != 1 else ''}")
        for t in found:
            failed = "  FAILED" if t["outcome"] == "failed" else ""
            click.echo(f"  ×{t['calls']:<5} {t['test']}{failed}")

    return {"id": nid, "tests": found}, render


@main.command()
@_query_command
def stats(store: Store):
    """Graph size, static vs runtime agreement, coverage."""
    data = query.stats(store)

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

    return data, render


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
    for reason, n in report.skipped.most_common():
        click.echo(f"  skipped {n} frames: {reason}")
    if report.dynamic_only:
        click.secho(f"  {len(report.dynamic_only)} frames have no static node:", fg="yellow")
        for nid in report.dynamic_only[:10]:
            click.echo(f"    {nid}")


def _render_tree(tree: dict, arrow: str) -> None:
    click.echo(f"{tree['id']}  {_where(tree)}")
    _render_children(tree, arrow, "")


def _render_children(node: dict, arrow: str, indent: str) -> None:
    for child in node.get("children", []):
        seen = "  (expanded above)" if child.get("repeated") else ""
        click.echo(f"{indent}  {arrow} {child['id']}  {_edge_label(child['edge'])}{seen}")
        _render_children(child, arrow, indent + "    ")
    if node.get("truncated"):
        click.echo(f"{indent}    ... {node['truncated']} more")


def _edge_label(edge: dict) -> str:
    parts = [edge["resolution"]]
    if edge["calls"]:
        n = edge["tests"]
        tests = f" in {n} test{'s' if n > 1 else ''}" if n else ""
        parts.append(f"×{edge['calls']}{tests}")
        if edge["p"] is not None:
            parts.append(f"p={edge['p']:.2f}")
    return "[" + " ".join(parts) + "]"


def _where(node: dict) -> str:
    return f"{node['file']}:{node['line']}" if node.get("file") else ""


def _pct(rate: float | None) -> str:
    return "  n/a" if rate is None else f"{rate:5.0%}"
