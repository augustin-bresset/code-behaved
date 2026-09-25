# code-behaved

A **behavioral code graph** for Python repositories. It merges the static call graph with what the test suite actually executes, then answers the questions a coding agent otherwise gets through repeated grep and file reads:

- *What really leads to `foo`?* (`callers`)
- *What does `foo` trigger?* (`callees`)
- *How does execution get from A to B?* (`path`)
- *Which functions behave together at runtime?* (`related`)
- *Which tests exercise `foo`?* (`tests`)

It runs with no infrastructure: SQLite, `ast`, and a stdlib-only tracer. Nothing gets installed in the target repository's environment.

## Install

```bash
uv tool install --editable ~/projects/code-behaved   # or: uv run --project ~/projects/code-behaved code-behaved ...
```

Requires Python ≥ 3.12 (`sys.monitoring`) for both code-behaved and the traced project.

## Usage

```bash
cd my-repo
code-behaved trace                # index + run pytest under the tracer + ingest
code-behaved trace -- -x tests/unit   # extra args go to pytest
code-behaved stats

code-behaved callers Loader.load -d 2
code-behaved callees run_pipeline --dynamic
code-behaved path test_run_double double
code-behaved related normalize -k 10
code-behaved tests dispatch
code-behaved callers area --json     # every query has --json
```

Symbols can be given as a full id (`pkg.mod:Class.method`), as a `mod:qualname` or `Class.method` suffix, or as a bare name. Ambiguous names list their candidates.

`trace` runs pytest with `REPO/.venv/bin/python` by default (`--python` to override). It puts a symlink to this package plus the repository's package roots on `PYTHONPATH`, so the project is traced from source even when its venv holds an installed copy. State lives in `REPO/.code-behaved/`, which ignores itself in git.

`code-behaved index` rebuilds only the static side. Existing traces are re-merged, not lost.

## How it works

```
source ──ast──▶ static graph ───────┐
                (exact / heuristic)  ├──▶ edges(static_resolution, dyn_count, workload_count, p_transition)
tests ──sys.monitoring──▶ traces ───┘            + trace_edges (per test)  ──▶ NPMI
```

**Static pass** (`parser/`). It produces definitions with ids `module:co_qualname`, and resolves calls through lexical scopes, imports (relative, aliased, re-exported, star), `self`/`cls`/`super()` via a static MRO, and constructors. Those edges are `exact`. Property reads count as calls when the receiver's type is known (`self.prop`, `Cls(...).prop`), because the getter runs. `obj.m()` with an unknown receiver becomes a `heuristic` edge to project methods named `m`, but only if there are ≤ 3 of them. So do overrides reachable through `self.m()` or `self.prop`. Property names are never matched on unknown receivers: on apairo that was 3–29 % precise, since `shape`, `name` or `path` are mostly numpy, dict or `Path` attributes.

**Tracer** (`tracing/monitor.py`). One `PY_START` callback:
- Code outside the project returns `DISABLE`, so it costs nothing after its first call.
- For project code, the caller is the **nearest project frame**, which sees through stdlib and library frames. `heapq.nsmallest(key=weight)` records `top_two → weight`.
- Lambda and genexpr frames are skipped, so a registry lambda's call is attributed to the function that dispatched it.
- The pytest plugin sets one *workload* per test (setup, call and teardown).

**Merge**. A static edge seen at runtime becomes `trace_confirmed`. An edge only seen at runtime is `dynamic`. `p_transition(A→B) = calls(A→B) / Σ calls(A→·)`.

**Behavioral similarity** (`related`). Normalized PMI over tests. A node belongs to a test's trace when it calls or is called in it:

```
NPMI(A,B) = log(P(A,B) / (P(A)·P(B))) / −log P(A,B)      ∈ [−1, 1]
```

Raw co-occurrence would rank logging helpers and fixtures first. NPMI sends everything-everywhere functions to ~0 and keeps 1 for functions that only ever run together.

### `stats`

- **precision** (per static resolution): of the static edges whose caller ran, the share that was observed.
- **recall**: of the edges observed at runtime, the share the static pass predicted.
- **coverage**: the share of functions and methods that ran during the tests.

## Relation to code-graph-rag

[code-graph-rag](https://github.com/vitali87/code-graph-rag) (cgr) also merges static `CALLS` edges with a `sys.monitoring` pytest trace, on tree-sitter + Memgraph. code-behaved deliberately **stays compatible** with it:

- **Same trace interchange format.** It's JSONL v1. `code-behaved ingest cgr-trace.jsonl` accepts the output of `pytest --cgr-trace`. Our traces add an optional `workload_counts` key that cgr ignores.
- **Same edge vocabulary:** `exact`, `heuristic`, `trace_confirmed`, `dynamic`.

The differences:
- No Docker or database server, and nothing installed in the target venv.
- Calls through library frames are kept, attributed to the nearest project caller, and out-of-project code is disabled after its first call.
- The focus is the **behavioral layer** (per-test co-occurrence, transitions) rather than multi-language parsing.

## First results: apairo (12k lines, 735 tests)

| | |
|---|---|
| tracing overhead | pytest time 7.16 s → 7.33 s (≈ +2 %) |
| graph | 1,727 nodes, 3,315 call edges, 707 traced tests |
| static `exact` precision | 98 % of edges whose caller ran were observed |
| static `heuristic` precision | 46 % |
| static recall | 65 % of observed edges predicted statically |

Most of the missed third is protocol calls with no call syntax (`len(x)` → `__len__`, `x[i]` → `__getitem__`) and property reads on receivers of unknown type. There is also real runtime dispatch, such as loader classes picked from a registry and argparse `set_defaults(func=...)`. The traces supply both.

## Limitations (v0.1)

- **Python only.** No MCP server or retrieval benchmark yet.
- **Coverage is honest, not complete.** A missing dynamic edge means the tests never took that path, not that it's dead code.
- **Threads, asyncio tasks and subprocesses.** Calls are attributed to the nearest project frame of the thread that ran them. Code in subprocesses, including pytest-xdist workers, isn't traced.
- **The static pass doesn't infer types.** Receivers other than `self`, `cls` or `Cls(...)` fall back to name matching.

## Development

```bash
uv sync
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

`tests/fixtures/toyrepo` is a small package with a known call structure: registry dispatch, virtual calls, closures, a callback through `heapq`, and a helper every test uses. The suite indexes it, traces it with its own tests, and checks every layer against it.
