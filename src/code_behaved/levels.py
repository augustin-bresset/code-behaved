"""Levels of abstraction, and flags on code whose levels look badly made.

A function's level is its height in the call graph (Lakos's levelization): 0
for a function that calls no other project function, else one more than the
highest function it calls. Functions calling each other in a cycle share a
level. Modules are levelized the same way on the import graph. Calls count
when static analysis resolved them exactly or when a trace observed them;
unconfirmed guesses (``heuristic``) would invent cycles. Test code (test
files, test directories, conftest) is left out: it sits on top of everything.

Levels are grouped into bands (leaf, low, mid, high) to see where the code
and the trace volume go, and they back four flags:

cycle         functions of several modules calling each other, or modules
              importing each other: code that cannot be levelized
mixed         a function calling far above and far below at once (it mixes
              orchestration with low-level detail: one level of abstraction
              per function, "SLAP"): two callees or more near the top of its
              callees' levels and two or more MIXED_SPREAD levels below.
              Calls within its own cycle do not count, nor calls to the
              project's vocabulary (the 1% most called-from functions, such
              as sympify), which every level uses
pass-through  a function that only forwards its arguments to another one, a
              level that adds nothing (Ousterhout's red flag); operator and
              protocol methods (``__add__`` -> ``add``) are the idiom, not it
hub           a function calling far more distinct functions than the rest
"""

from __future__ import annotations

import ast
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .graph.layers import read_order
from .parser.modules import is_test_file
from .store import Store

BANDS = (("leaf", 0, 0), ("low", 1, 2), ("mid", 3, 5), ("high", 6, None))
MIXED_SPREAD = 4  # levels between a function's highest and lowest callees
MIXED_EACH = 2  # callees needed at each end
VOCABULARY_MIN = 20  # distinct callers, and in the top 1%
HUB_MIN = 15  # distinct callees, and above the 99th percentile


def band(level: int) -> str:
    for name, low, high in BANDS:
        if level >= low and (high is None or level <= high):
            return name
    raise ValueError(level)


@dataclass
class Flag:
    kind: str
    node: str
    detail: str
    members: list[str] = field(default_factory=list)


@dataclass
class Levels:
    level: dict[str, int]  # function -> level
    module_level: dict[str, int]
    callees: dict[str, set[str]]
    cycles: list[list[str]]  # function SCCs of several functions
    module_cycles: list[list[str]]
    flags: list[Flag] = field(default_factory=list)

    def cycle_of(self) -> dict[str, int]:
        return {node: i for i, cycle in enumerate(self.cycles) for node in cycle}


def is_test_code(file: str) -> bool:
    path = Path(file)
    return (
        is_test_file(path)
        or path.name == "conftest.py"
        or any(part in ("test", "tests", "testing") for part in path.parts[:-1])
    )


# ------------------------------------------------------------ levelization


def strongly_connected(nodes: list[str], succ: dict[str, set[str]]) -> list[list[str]]:
    """Tarjan's algorithm, iterative; components come callees first (a
    component's successors are all in components listed before it)."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    out: list[list[str]] = []
    for root in nodes:
        if root in index:
            continue
        work = [(root, iter(sorted(succ.get(root, ()))))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            for child in children:
                if child not in index:
                    index[child] = low[child] = len(index)
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(succ.get(child, ())))))
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[node])
                if low[node] == index[node]:
                    component = []
                    while True:
                        member = stack.pop()
                        on_stack.discard(member)
                        component.append(member)
                        if member == node:
                            break
                    out.append(sorted(component))
    return out


def levelize(nodes: list[str], succ: dict[str, set[str]]) -> tuple[dict[str, int], list[list[str]]]:
    """Level of every node, and the cycles (components of several nodes)."""
    level: dict[str, int] = {}
    cycles = []
    for component in strongly_connected(nodes, succ):
        members = set(component)
        below = [level[c] for m in component for c in succ.get(m, ()) if c not in members]
        value = 1 + max(below) if below else 0
        for m in component:
            level[m] = value
        if len(component) > 1:
            cycles.append(component)
    return level, cycles


def compute(store: Store, repo: Path | None = None) -> Levels:
    c = store.conn
    functions = [
        r[0]
        for r in c.execute(
            "SELECT id, file FROM nodes WHERE type IN ('function', 'method') AND dynamic_only = 0"
        )
        if r[1] and not is_test_code(r[1])
    ]
    known = set(functions)
    callees: dict[str, set[str]] = defaultdict(set)
    for source, target in c.execute(
        """SELECT source, target FROM edges WHERE type = 'calls'
           AND (static_resolution = 'exact' OR dyn_count > 0)"""
    ):
        if source in known and target in known and source != target:
            callees[source].add(target)
    level, cycles = levelize(functions, callees)
    modules = [
        r[0]
        for r in c.execute("SELECT id, file FROM nodes WHERE type = 'module'")
        if r[1] and not is_test_code(r[1])
    ]
    imports: dict[str, set[str]] = defaultdict(set)
    module_set = set(modules)
    for source, target in c.execute("SELECT source, target FROM edges WHERE type = 'imports'"):
        if source in module_set and target in module_set and source != target:
            imports[source].add(target)
    module_level, module_cycles = levelize(modules, imports)
    levels = Levels(level, module_level, callees, cycles, module_cycles)
    levels.flags = _flags(store, levels, repo or store.repo)
    return levels


# ------------------------------------------------------------------- flags


def _module_of(node: str) -> str:
    return node.partition(":")[0]


def _flags(store: Store, levels: Levels, repo: Path) -> list[Flag]:
    flags: list[Flag] = []
    for cycle in levels.cycles:
        modules = sorted({_module_of(n) for n in cycle})
        if len(modules) > 1:
            flags.append(
                Flag(
                    "cycle",
                    cycle[0],
                    f"{len(cycle)} functions of {len(modules)} modules call each other",
                    cycle,
                )
            )
    for cycle in levels.module_cycles:
        flags.append(Flag("cycle", cycle[0], f"{len(cycle)} modules import each other", cycle))
    fan_out = sorted(len(v) for v in levels.callees.values())
    hub_min = max(HUB_MIN, fan_out[int(len(fan_out) * 0.99)] if fan_out else HUB_MIN)
    cycle_of = levels.cycle_of()
    fan_in = Counter(c for called in levels.callees.values() for c in called)
    ins = sorted(fan_in.values())
    vocabulary_min = max(VOCABULARY_MIN, ins[int(len(ins) * 0.99)] if ins else VOCABULARY_MIN)
    for node, called in sorted(levels.callees.items()):
        mine = cycle_of.get(node)
        own = [
            c
            for c in called
            if (mine is None or cycle_of.get(c) != mine) and fan_in[c] < vocabulary_min
        ]
        heights = [levels.level[c] for c in own]
        top = max(heights, default=0)
        high = sum(h >= top - 1 for h in heights)
        low = sum(h <= top - MIXED_SPREAD for h in heights)
        if high >= MIXED_EACH and low >= MIXED_EACH:
            flags.append(
                Flag(
                    "mixed",
                    node,
                    f"calls {high} functions at levels {top - 1}-{top} and {low} at levels "
                    f"0-{top - MIXED_SPREAD} directly",
                )
            )
        if len(called) >= hub_min:
            flags.append(Flag("hub", node, f"calls {len(called)} distinct functions"))
    flags.extend(_pass_throughs(store, levels, repo))
    return flags


def _pass_throughs(store: Store, levels: Levels, repo: Path) -> list[Flag]:
    """Functions whose body (docstring aside) is one call to a project
    function, passed exactly their own parameters."""
    rows = store.conn.execute(
        """SELECT id, file, line_start, name FROM nodes
           WHERE type IN ('function', 'method') AND dynamic_only = 0"""
    ).fetchall()
    by_file: dict[str, list] = defaultdict(list)
    for node, file, line, name in rows:
        dunder = name.startswith("__") and name.endswith("__")
        if len(levels.callees.get(node, ())) == 1 and node in levels.level and not dunder:
            by_file[file].append((node, line, name))
    flags = []
    for file, wanted in by_file.items():
        try:
            tree = ast.parse((repo / file).read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError, ValueError):
            continue
        defs = {
            (d.lineno if not d.decorator_list else d.decorator_list[0].lineno, d.name): d
            for d in ast.walk(tree)
            if isinstance(d, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        for node, line, name in wanted:
            fn = defs.get((line, name))
            if fn is not None and _forwards(fn):
                [target] = levels.callees[node]
                flags.append(Flag("pass-through", node, f"only forwards to {target}"))
    return flags


def _forwards(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    body = fn.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]  # docstring
    if len(body) != 1 or not isinstance(body[0], ast.Return | ast.Expr):
        return False
    call = body[0].value
    if isinstance(call, ast.Await):
        call = call.value
    if not isinstance(call, ast.Call):
        return False
    params = [a.arg for a in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)]
    if params and params[0] in ("self", "cls"):
        params = params[1:]
    passed = [a.id for a in call.args if isinstance(a, ast.Name)]
    passed += [k.value.id for k in call.keywords if isinstance(k.value, ast.Name)]
    return len(passed) == len(call.args) + len(call.keywords) and passed == params


# ------------------------------------------------------------------ report


def report(store: Store, levels: Levels) -> dict:
    """Per band: functions, lines of code, and the trace volume they take
    (calls received, calling contexts, calls in the recorded sequences)."""
    c = store.conn
    spans = {
        r[0]: r[2] - r[1] + 1
        for r in c.execute(
            "SELECT id, line_start, line_end FROM nodes WHERE type IN ('function', 'method')"
        )
        if r[1] is not None and r[2] is not None
    }
    calls: Counter[str] = Counter()
    for target, n in c.execute(
        "SELECT target, SUM(dyn_count) FROM edges WHERE type = 'calls' GROUP BY target"
    ):
        calls[target] += n or 0
    contexts: Counter[str] = Counter(
        dict(
            c.execute(
                "SELECT s.node, COUNT(*) FROM contexts x JOIN symbols s ON s.id = x.symbol "
                "GROUP BY s.node"
            )
        )
    )
    sequenced: Counter[str] = Counter()
    for runs in read_order(store).values():
        for node, n in runs:
            sequenced[node] += n
    bands: dict[str, dict] = {
        name: {"functions": 0, "lines": 0, "calls": 0, "contexts": 0, "sequenced": 0}
        for name, _, _ in BANDS
    }
    for node, value in levels.level.items():
        b = bands[band(value)]
        b["functions"] += 1
        b["lines"] += spans.get(node, 0)
        b["calls"] += calls[node]
        b["contexts"] += contexts[node]
        b["sequenced"] += sequenced[node]
    histogram = Counter(levels.level.values())
    largest = max(levels.cycles, key=len, default=[])
    return {
        "functions": len(levels.level),
        "largest_cycle": {
            "functions": len(largest),
            "modules": len({_module_of(n) for n in largest}),
            "level": levels.level[largest[0]] if largest else None,
        },
        "bands": bands,
        "histogram": dict(sorted(histogram.items())),
        "modules": dict(sorted(Counter(levels.module_level.values()).items())),
        "flags": Counter(f.kind for f in levels.flags),
        "hot": [
            {"node": node, "level": levels.level[node], "calls": n}
            for node, n in calls.most_common(10)
            if node in levels.level
        ],
    }


def flag_rows(levels: Levels) -> list[dict]:
    return [{**asdict(f), "level": levels.level.get(f.node)} for f in levels.flags]
