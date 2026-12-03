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
code-behaved trace -l all         # also record the trace layers (see below)
code-behaved stats
code-behaved levels               # levels of abstraction, and flags

code-behaved outline              # map of the code: directories
code-behaved outline pkg/models   # the files of a directory
code-behaved outline pkg/models/loader.py --signatures   # classes and functions of a file
code-behaved outline --grep load --grep save             # only matching names

code-behaved callers Loader.load -d 2
code-behaved callees run_pipeline --dynamic
code-behaved path test_run_double double
code-behaved related normalize -k 10
code-behaved tests dispatch
code-behaved callers area --json     # every query has --json
```

`outline` is the map to read before opening a file, so that you read 40 lines of a 1,000-line file instead of the whole file. It has three levels. With no path, one line per directory holding indexed files (files, classes, functions and methods, source lines). With a directory, one line per file under it. With a file, its classes with their methods, then its module-level functions, each with its line range and the first line of its docstring (read from the file with `ast`, 80 characters at most); nested functions are not listed. Several paths can be mixed. `--grep WORD` (repeatable, case-insensitive, on the qualified name) keeps only matching classes, methods and functions under their file and class headers, over the whole index when no path is given. Test code is left out unless `--tests` is given. `--signatures` shows each signature. If a listed file changed after the index was written (judged by the build time the index records), a warning says to run `code-behaved index`, since line numbers would be off.

Symbols can be given as a full id (`pkg.mod:Class.method`), as a `mod:qualname` or `Class.method` suffix, or as a bare name. Ambiguous names list their candidates.

`trace` runs pytest with `REPO/.venv/bin/python` by default (`--python` to override). It puts a symlink to this package plus the repository's package roots on `PYTHONPATH`, so the project is traced from source even when its venv holds an installed copy. State lives in `REPO/.code-behaved/`, which ignores itself in git.

`code-behaved index` rebuilds only the static side. Existing traces are re-merged, not lost.

The index stores each node id once, as an integer handle, and each module or file name once. Tables refer to them by number, and views give the names back (`nodes`, `edges`, `trace_edges`), so an index takes 19 MB instead of 51 MB on a sympy instance. An index in the former layout is converted when first opened.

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

### Trace layers

`trace -l lines,exceptions,values,context,order` (or `-l all`) records more per test. Each layer is independent and off by default, and is written to its own sidecar (`trace.<layer>.json`), so the trace stays in the cgr format:

| layer | per test | cost |
|---|---|---|
| `lines` | lines run per function, and branch arcs | low (each line reports once per test) |
| `exceptions` | per function and type: raised, caught, propagated out | low |
| `values` | the shape of what functions return: `int:neg`, `list:empty`, `None`... | returns of project functions |
| `context` | calling contexts: the callee and its last callers (k = 3, `CODE_BEHAVED_CONTEXT_DEPTH`), which recur across tests | starts of project functions |
| `order` | project functions in the order they start, run-length encoded (10k runs kept) | starts of project functions |

The legacy tracer (Python 3.5 to 3.11, used in SWE-bench images) records the same layers. Calls alone still use `setprofile`; lines, exceptions and values switch to `settrace`. It then also keeps the traceback of each failing test. On the toy repository both tracers agree on every layer except the arcs (branch events on 3.12+, jumps between lines before). On a sympy SWE-bench instance, all five layers cost 86 s against 67 s and 2.5 MB of a 51 MB index.

The store keeps layers against the static graph. A node is referred to by a stable integer (`symbols`); executed lines are a bitmap from the function's static first line; arcs are int16 offsets from that line.

### `levels`

A function's level is its height in the call graph, following Lakos's levelization. It is 0 for a function that calls no other project function, and one more than the highest function it calls otherwise. Only exact or observed calls count, and cycles are folded into one level. Modules are leveled the same way on the import graph, and test code is left out. Levels are grouped into bands (leaf, low, mid, high) to show where the code and the trace volume go. Four flags point at levels that look badly made:
- **cycle**: functions of several modules that call each other, or modules that import each other.
- **mixed**: two or more callees near the top of the function's callee levels, and two or more at least four levels below. The project's vocabulary (its 1 % most called-from functions) does not count. This is SLAP (one level of abstraction per function).
- **pass-through**: a function that only forwards its arguments. Operator methods are exempt, since forwarding is their idiom. This is one of Ousterhout's red flags.
- **hub**: a function that calls far more distinct functions than the rest.

On django, 51 of 7.5k functions are flagged `mixed`, among them `ModelAdmin._changeform_view`: 3 callees at levels 8–9 and 25 at levels 0–5.

### `stats`

- **precision** (per static resolution): of the static edges whose caller ran, the share that was observed.
- **recall**: of the edges observed at runtime, the share the static pass predicted.
- **coverage**: the share of functions and methods that ran during the tests.
- With layers: the share of the run functions' static line spans that executed, exceptions raised and caught, functions returning more than one shape, calling contexts per function, and the recorded sequences.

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

## Evaluation: does behavior help find the right code?

`code-behaved-bench` measures **localization**: given the description of a bug fix and the code *before* the fix, how early does a method rank the functions the fix changed?

```bash
code-behaved-bench mine ~/dev/apairo/apairo -o bench/apairo/tasks.jsonl   # fix commits -> tasks
code-behaved-bench prepare bench/apairo/tasks.jsonl                         # checkout, index, trace each parent
code-behaved-bench reproduce bench/apairo/tasks.jsonl                       # the fix's tests on the parent
code-behaved-bench run bench/apairo/tasks.jsonl -o results.jsonl           # rank, score, report
```

`prepare` and `reproduce` take `-l` to record the trace layers, as `trace` does.

**Tasks.** Every commit whose subject matches `^fix` becomes a task, seen from its parent commit. The parent's tree is extracted with `git archive`, so the mined repository isn't touched. The gold answer is every function, method or class body the diff touches there. Nested functions count as their enclosing function, and functions the fix creates don't count, since they don't exist yet. The tests the fix adds are recorded for later regimes but are never gold.

**Query regimes.** The query comes in three forms, because commit messages leak the answer:
- `title`: the subject alone, like an issue title.
- `masked`: the whole message, with backticked code and code-shaped identifiers of the project hidden. Plain words stay, even when they're function names.
- `message`: the raw message. It's an upper bound, since it often names the function it changes.

**Methods.**
- `grep`: counts the distinct query words a unit contains.
- `bm25`: lexical ranking over each unit's source.
- The three graph methods use one rule, so that only the graph differs. The top 20 BM25 hits pull their neighbours up by `0.5 × edge weight × seed score`, taking the max over seeds rather than the sum. The graphs are:
  - `bm25+static`: predicted call edges (exact 1, heuristic 0.5).
  - `bm25+observed`: calls seen while the parent's tests ran.
  - `bm25+npmi`: units that run in the same tests (NPMI > 0).

**Metrics.**
- `acc@k`: all gold units are in the top k.
- `recall@k`, MRR.
- `recall@Ntok`: the gold units an agent finds by reading the ranking in order until N tokens are spent.
- `file_acc@1`.

Means come with bootstrap 95 % intervals. Each method is paired against BM25 per task: Δ with its interval, plus wins/ties/losses.

A **reach diagnostic** looks at the gold units BM25 leaves out of its top 10. It counts how many each graph reaches in one hop from the seeds, among how many new candidates, and compares that with a random draw. This bounds what any expansion rule over that graph could recover.

**First run, apairo (53 tasks, [details](bench/apairo/README.md)).**
- BM25 beats grep.
- Every graph expansion adds a few points of recall within a token budget, but none is significant at n = 52.
- The call graphs and co-occurrence all point to missed gold about 3.5× better than random. At equal candidate budget, co-occurrence doesn't beat the static call graph.
- Only 66 % of the gold runs in the tests.

The regime where behavior should matter most is still to come: a failing test, compared against spectrum-based fault localization.

**Second run, multi-graph fusion.** Seven graphs (structure, behavior, git co-change) vote for the neighbours of the top BM25 hits, and their votes add up. This is the first significant gain: recall@8ktok +0.05 to +0.08 over BM25 with the masked query, and with weights cross-validated, 12 wins and 0 losses out of 52. Agreement between graphs and between seeds is what makes it work. Within the fusion, behavior trades a little budget recall for a better top of the ranking; nothing is significant yet.

**sqlglot (60 tasks, 7× larger, [details](bench/sqlglot/README.md)).**
- Grep is useless at this size, and single-graph expansion hurts.
- Fusion only helps with the title query.
- Yet every precise graph (inheritance, co-change, static and observed calls) points to missed gold 6–23× better than random, and agreement between graphs still predicts gold (×6 → ×10 → ×16 for 1 → 2 → 3+ graphs).
- The loss comes from dense graphs (a class with a thousand methods) drowning the precise ones. The next step is to learn how much to trust each graph from its features, across repositories.

**With a failing test (`code-behaved-bench reproduce`).** The fix's tests are laid over the code before the fix and run under the tracer; they reproduce the bug in 37/53 apairo tasks and 40/60 sqlglot tasks. Adding the failing execution (spectrum-based fault localization, Ochiai) to the text is the largest gain measured:
- recall@8ktok +0.13 to +0.15 and MRR +0.11 to +0.19 over BM25;
- text + execution + graphs beats the best text-only method by MRR +0.14 to +0.19 and recall +0.11 to +0.23.

All of these are significant in all four settings. Behavior pays as the record of what ran when the bug happened, rather than as a neighbourhood around words.

**With only a traceback** (a crash in project code: 24 apairo tasks):
- BM25 + traceback raises MRR from 0.39 to 0.69.
- Adding graphs brings recall@8ktok from 0.50 to 0.65 (12 wins, 0 losses).

That is as good as the whole failing execution. sqlglot's bugs rarely crash (3/40): they produce wrong output, and there only the failing execution helps.

**SWE-bench Verified ([details](bench/swebench-verified/README.md)).** The 500 instances import as tasks and are queried with their issue text. `swebench-trace` runs each instance's tests in its official Docker image, with a `sys.setprofile` tracer for their old interpreters (Python 3.5–3.11). This makes the failing-test regimes and `suspects` available on the standard benchmark of coding agents.

**Finer spectra, from the trace layers.** A function can score by its most suspicious line or branch rather than by whether the failing test ran it. This is the largest gain measured since the failing execution itself.
- On the 99 reproduced SWE-bench tasks, dense + the line spectrum ranks the bug first in 46% of tasks, against 38% with the function spectrum. MRR goes from 0.54 to 0.63; both gains are significant.
- The mined bugs confirm it without text: lines beat functions on apairo and sqlglot. Over dense, apairo gains too (MRR +0.12 with the masked query), but sqlglot does not.
- Calling contexts, return shapes and exceptions add nothing over the text.

**A cascade (`code-behaved-bench rerank`).** Cheap retrieval keeps K candidates, and an LLM reorders them. On the same 99 tasks, Haiku reranking the top 30 of dense + the line spectrum ranks the bug first in 65% of tasks (MRR 0.86), for $0.03 a task.
- The execution still matters in front of the LLM: with dense alone as the first stage, Haiku reaches 53%, because the code to change is among the candidates less often (70% against 85%).
- Giving the LLM the execution as notes on the candidates adds nothing: the execution pays as a filter.
- SWE-bench is public, and the model may have seen these fixes. The mined bugs of apairo and sqlglot date from 2026, after Haiku 4.5's release, and they show the same picture. The failing execution in the first stage raises Haiku's MRR by 0.17 on apairo (to 0.92) and 0.20 on sqlglot (to 0.67).

## Limitations (v0.1)

- **Python only.** An MCP server (`code-behaved mcp`, needs the `mcp` extra) serves `suspects`, `callers`, `callees` and `tests_for`; the other commands are CLI only.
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
