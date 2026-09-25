"""Second pass: static ``calls`` / ``imports`` / ``inherits`` edges.

Callers are the innermost *named* scope: calls inside lambdas, comprehensions
and generator expressions belong to the enclosing function, decorators and
default values to the scope where the ``def`` statement runs.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

from ..schema import Edge, EdgeType, Node, NodeType, Resolution
from .symbols import Project, Scope

MAX_HEURISTIC_CANDIDATES = 3


def build_static_graph(root: Path) -> tuple[Project, list[Node], list[Edge]]:
    project = Project.parse(root)
    return project, _nodes(project), _edges(project)


def _nodes(project: Project) -> list[Node]:
    nodes = []
    for info in project.modules.values():
        nodes.append(
            Node(
                id=info.name,
                type=NodeType.MODULE,
                name=info.name.rpartition(".")[2],
                module=info.name,
                qualname="",
                file=info.file,
                line_start=1,
                line_end=max((getattr(n, "end_lineno", 1) or 1 for n in info.tree.body), default=1),
            )
        )
    for d in project.definitions.values():
        parent = d.scope.parent
        assert parent is not None
        nodes.append(
            Node(
                id=d.id,
                type=d.kind,
                name=d.name,
                module=d.scope.module,
                qualname=d.scope.qualname,
                file=project.modules[d.scope.module].file,
                line_start=d.line_start,
                line_end=d.line_end,
                parent=parent.id,
                signature=d.signature,
            )
        )
    return nodes


def _edges(project: Project) -> list[Edge]:
    found: dict[tuple[str, str, EdgeType], Resolution | None] = {}

    def add(source: str, target: str, type_: EdgeType, res: Resolution | None = None) -> None:
        key = (source, target, type_)
        if key not in found or res is Resolution.EXACT:
            found[key] = res

    for info in project.modules.values():
        for binding in info.imported:
            target = _imported_module(project, binding.module, binding.attr)
            if target and target != info.name:
                add(info.name, target, EdgeType.IMPORTS)
        _scope_calls(project, info.scope, info.tree.body, add)

    for scope in project.scopes:
        node = scope.node
        assert isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
        _scope_calls(project, scope, node.body, add)
    for d in project.definitions.values():
        if d.kind is NodeType.CLASS:
            for base in project.bases(d.id):
                add(d.id, base, EdgeType.INHERITS)

    return [Edge(s, t, typ, res) for (s, t, typ), res in found.items()]


def _imported_module(project: Project, module: str, attr: str | None) -> str | None:
    if attr is not None and f"{module}.{attr}" in project.modules:
        return f"{module}.{attr}"
    while module:
        if module in project.modules:
            return module
        module = module.rpartition(".")[0]
    return None


def _scope_calls(project: Project, scope: Scope, body: list[ast.stmt], add) -> None:
    """Calls, plus property reads: a getter runs on attribute access."""
    call_targets: set[int] = set()
    for stmt in body:
        for node in _scope_nodes(stmt):  # pre-order: a Call comes before its func
            if isinstance(node, ast.Call):
                call_targets.add(id(node.func))
                found = resolve_call(project, scope, node)
            elif (
                isinstance(node, ast.Attribute)
                and isinstance(node.ctx, ast.Load)
                and id(node) not in call_targets
            ):
                found = resolve_property_read(project, scope, node)
            else:
                continue
            for target, res in found:
                add(scope.id, target, EdgeType.CALLS, res)


def _scope_nodes(node: ast.AST) -> Iterator[ast.AST]:
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        # Only what runs when the `def` statement executes.
        args = node.args
        for part in (*node.decorator_list, *args.defaults, *filter(None, args.kw_defaults)):
            yield from _scope_nodes(part)
        return
    if isinstance(node, ast.ClassDef):
        for part in (*node.decorator_list, *node.bases, *(k.value for k in node.keywords)):
            yield from _scope_nodes(part)
        return
    yield node
    for child in ast.iter_child_nodes(node):
        yield from _scope_nodes(child)


def resolve_call(project: Project, scope: Scope, call: ast.Call) -> list[tuple[str, Resolution]]:
    func = call.func
    if isinstance(func, ast.Attribute):
        receiver = func.value
        if _is_super_call(receiver):
            cls = _enclosing_class(project, scope)
            if cls is None:
                return []
            found = project.lookup_method(cls, func.attr, skip_self=True)
            return [(found, Resolution.EXACT)] if found else []
        if isinstance(receiver, ast.Name) and receiver.id in ("self", "cls"):
            cls = _enclosing_class(project, scope)
            if cls is not None:
                return _self_call(project, cls, func.attr)
        if isinstance(receiver, ast.Call):  # Cls(...).m(): the instance type is known
            made = project.resolve_expr(scope, receiver.func)
            if made and made[0] == "def" and project.definitions[made[1]].kind is NodeType.CLASS:
                found = project.lookup_method(made[1], func.attr)
                return [(found, Resolution.EXACT)] if found else []

    target = project.resolve_expr(scope, func)
    if target is not None:
        kind, name = target
        definition = project.definitions.get(name) if kind == "def" else None
        if definition is None:
            return []
        if definition.kind is NodeType.CLASS:
            init = project.lookup_method(name, "__init__")
            return [(init, Resolution.EXACT)] if init else []
        return [(name, Resolution.EXACT)]

    if isinstance(func, ast.Attribute):
        return _by_name(project.methods_by_name, func.attr)
    return []


def resolve_property_read(
    project: Project, scope: Scope, node: ast.Attribute
) -> list[tuple[str, Resolution]]:
    """``x.attr`` read where ``attr`` is a project property: its getter runs.

    Only receivers of known type count (``self``/``cls`` through the MRO, plus
    overrides, and ``Cls(...)``). Matching property names on unknown receivers
    was measured on apairo at 3-29% precision: ``shape``, ``name`` or ``path``
    are mostly numpy, dict or Path attributes, not project properties.
    """
    attr, receiver = node.attr, node.value
    if isinstance(receiver, ast.Name) and receiver.id in ("self", "cls"):
        cls = _enclosing_class(project, scope)
        if cls is None:
            return []
        found = project.lookup_method(cls, attr)
        if found is not None and not project.is_property(found):
            return []
        result = [(found, Resolution.EXACT)] if found else []
        result += [
            (o, Resolution.HEURISTIC)
            for o in project.overrides(cls, attr)
            if o != found and project.is_property(o)
        ]
        return result
    if isinstance(receiver, ast.Call):
        made = project.resolve_expr(scope, receiver.func)
        if made and made[0] == "def" and project.definitions[made[1]].kind is NodeType.CLASS:
            found = project.lookup_method(made[1], attr)
            return [(found, Resolution.EXACT)] if found and project.is_property(found) else []
    return []


def _self_call(project: Project, cls: str, attr: str) -> list[tuple[str, Resolution]]:
    """``self.m()``: the MRO hit is exact; overrides in subclasses are what a
    virtual call may also reach, so they are kept as heuristic."""
    found = project.lookup_method(cls, attr)
    result = [(found, Resolution.EXACT)] if found else []
    result += [(o, Resolution.HEURISTIC) for o in project.overrides(cls, attr) if o != found]
    return result or _by_name(project.methods_by_name, attr)


def _by_name(index: dict[str, list[str]], attr: str) -> list[tuple[str, Resolution]]:
    candidates = index.get(attr, [])
    if 0 < len(candidates) <= MAX_HEURISTIC_CANDIDATES:
        return [(c, Resolution.HEURISTIC) for c in candidates]
    return []


def _is_super_call(node: ast.expr) -> bool:
    return (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "super"
    )


def _enclosing_class(project: Project, scope: Scope) -> str | None:
    s: Scope | None = scope
    while s is not None and s.parent is not None:
        if s.parent.kind is NodeType.CLASS and s.kind is not NodeType.CLASS:
            return s.parent.id
        s = s.parent
    return None
