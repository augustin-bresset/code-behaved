"""MCP server: the questions an agent debugging a repository asks.

Register it with an MCP client, e.g. Claude Code::

    claude mcp add code-behaved -- code-behaved mcp --repo /path/to/repo

The repository must be indexed and its suite traced (``code-behaved trace``).
Needs the ``mcp`` extra: ``pip install 'code-behaved[mcp]'``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from . import query, render
from .store import Store, StoreNotFound
from .suspects import Runner, find_suspects

INSTRUCTIONS = """\
code-behaved knows this repository's call graph: calls found in the source,
merged with the calls its test suite actually makes when it runs.
- A test fails? Call `suspects` with its node id(s) first: it runs them and
  ranks the functions most likely holding the bug, including bugs that do not
  crash (wrong results), where a traceback only shows the test.
- `callers` / `callees`: who really calls a function, dynamic dispatch included.
- `tests_for`: the tests that exercise a function; run them after changing it."""


def create_server(repo: Path, python: str | None = None, runner: Runner | None = None) -> MCPServer:
    """``runner`` runs the tests suspects traces (default: pytest in ``python``)."""
    repo = repo.resolve()
    server = MCPServer("code-behaved", instructions=INSTRUCTIONS)

    def with_store(answer: Callable[[Store], str]) -> str:
        try:
            store = Store.open(repo)
        except StoreNotFound as e:
            return str(e)
        try:
            return answer(store)
        except query.AmbiguousSymbol as e:
            return f"{e}, be more specific:\n  " + "\n  ".join(e.candidates[:20])
        except query.SymbolNotFound as e:
            return str(e)
        finally:
            store.close()

    @server.tool()
    def suspects(tests: list[str], description: str = "", limit: int = 15) -> str:
        """Localize a bug from failing tests. Runs the given pytest node ids
        (e.g. "tests/test_x.py::test_y") under a tracer and ranks the functions
        most likely responsible: those the failing tests ran but passing tests
        rarely run, those on the traceback, and those matching `description`
        (the bug report, in words). Use it before reading code when a test fails."""
        return render.suspects(
            find_suspects(repo, tests, description, python=python, limit=limit, runner=runner)
        )

    @server.tool()
    def callers(symbol: str, depth: int = 1) -> str:
        """Functions that call `symbol` (a name, `Class.method` or
        `module:qualname`): calls found in the source plus calls observed while
        the test suite ran (registries, callbacks, dynamic dispatch). `depth`
        also expands the callers' callers."""
        return with_store(
            lambda s: render.tree(
                query.call_tree(s, query.resolve_symbol(s, symbol), "callers", depth), "←"
            )
        )

    @server.tool()
    def callees(symbol: str, depth: int = 1) -> str:
        """Functions `symbol` calls, statically and as observed at runtime."""
        return with_store(
            lambda s: render.tree(
                query.call_tree(s, query.resolve_symbol(s, symbol), "callees", depth), "→"
            )
        )

    @server.tool()
    def tests_for(symbol: str) -> str:
        """Tests whose execution reaches `symbol`: the ones to run after changing it."""
        return with_store(
            lambda s: render.tests(
                (nid := query.resolve_symbol(s, symbol)), query.tests_for(s, nid)
            )
        )

    return server
