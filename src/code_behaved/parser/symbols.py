"""First pass: every definition, import and class base of the project, plus
the name resolution the call pass relies on.

Resolution is deliberately lean: lexical scopes, imports (relative, aliased,
re-exported through ``__init__``, star), and a static MRO. Anything bound at
runtime (registries, ``getattr``, injected objects) is left to the tracer.
"""

from __future__ import annotations

import ast
import logging
import warnings
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ..schema import NodeType, node_id
from .modules import is_test_file, iter_python_files, module_names

log = logging.getLogger(__name__)

_DEF_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_IMPORT_TYPES = (ast.Import, ast.ImportFrom)

# A resolved name: ("module", "pkg.mod") or ("def", "pkg.mod:Class.method").
Target = tuple[str, str]


@dataclass(frozen=True, slots=True)
class Binding:
    """What an import statement binds a name to."""

    module: str
    attr: str | None = None  # None: the module itself


@dataclass(eq=False)
class Scope:
    module: str
    qualname: str  # "" for the module scope
    kind: NodeType
    node: ast.AST
    parent: Scope | None
    defs: dict[str, str] = field(default_factory=dict)  # local name -> qualname
    imports: dict[str, Binding] = field(default_factory=dict)
    star_imports: list[str] = field(default_factory=list)
    locals: set[str] = field(default_factory=set)  # params and assigned names

    @property
    def id(self) -> str:
        return node_id(self.module, self.qualname)


@dataclass(eq=False)
class Definition:
    scope: Scope  # the definition's own scope
    name: str
    line_start: int
    line_end: int
    signature: str
    is_property: bool = False

    @property
    def id(self) -> str:
        return self.scope.id

    @property
    def kind(self) -> NodeType:
        return self.scope.kind


@dataclass(eq=False)
class ModuleInfo:
    name: str
    path: Path
    file: str  # posix path relative to the project root
    is_package: bool
    tree: ast.Module
    scope: Scope
    imported: list[Binding] = field(default_factory=list)


class Project:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.modules: dict[str, ModuleInfo] = {}
        self.definitions: dict[str, Definition] = {}
        # Every definition scope, including those sharing an id with an earlier
        # one (a property's setter is `Class.prop` too, like its getter).
        self.scopes: list[Scope] = []
        self.errors: list[str] = []
        self._namespaces: set[str] = set()
        self._mro: dict[str, list[str]] = {}
        self._bases: dict[str, list[str]] | None = None
        self._subclasses: dict[str, list[str]] | None = None
        self.methods_by_name: dict[str, list[str]] = defaultdict(list)

    # ------------------------------------------------------------------ build

    @classmethod
    def parse(cls, root: Path) -> Project:
        project = cls(root)
        files = list(iter_python_files(project.root))
        for path, name in module_names(project.root, files).items():
            project._add_module(path, name)
        for name in project.modules:
            parts = name.split(".")
            project._namespaces.update(".".join(parts[:i]) for i in range(1, len(parts)))
        for d in project.definitions.values():
            if d.kind is NodeType.METHOD:
                project.methods_by_name[d.name].append(d.id)
        return project

    def _add_module(self, path: Path, name: str) -> None:
        try:
            with warnings.catch_warnings():  # old code: invalid escapes and the like
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(path.read_bytes(), filename=str(path))
        except (SyntaxError, ValueError) as e:
            self.errors.append(f"{path}: {e}")
            return
        scope = Scope(name, "", NodeType.MODULE, tree, None)
        info = ModuleInfo(
            name=name,
            path=path,
            file=path.relative_to(self.root).as_posix(),
            is_package=path.name == "__init__.py",
            tree=tree,
            scope=scope,
        )
        self.modules[name] = info
        self._collect(info, scope, is_test_file(path))

    def _collect(self, info: ModuleInfo, scope: Scope, test_file: bool) -> None:
        for child in _scope_members(scope.node):
            if isinstance(child, _IMPORT_TYPES):
                self._record_import(info, scope, child)
                continue
            if scope.kind is NodeType.MODULE:
                qualname = child.name
            elif scope.kind is NodeType.CLASS:
                qualname = f"{scope.qualname}.{child.name}"
            else:
                qualname = f"{scope.qualname}.<locals>.{child.name}"
            kind = _kind(child, scope, test_file)
            inner = Scope(info.name, qualname, kind, child, scope)
            if not isinstance(child, ast.ClassDef):
                inner.locals = _function_locals(child)
            scope.defs[child.name] = qualname
            self.scopes.append(inner)
            role = _property_role(child) if scope.kind is NodeType.CLASS else None
            known = self.definitions.get(inner.id)
            if not (role == "accessor" and known is not None and known.is_property):
                decorators = [d.lineno for d in child.decorator_list]
                self.definitions[inner.id] = Definition(
                    scope=inner,
                    name=child.name,
                    line_start=min([child.lineno, *decorators]),
                    line_end=child.end_lineno or child.lineno,
                    signature=_signature(child),
                    is_property=role is not None,
                )
            self._collect(info, inner, test_file)

    def _record_import(self, info: ModuleInfo, scope: Scope, node: ast.stmt) -> None:
        if isinstance(node, ast.Import):
            for alias in node.names:
                info.imported.append(Binding(alias.name))
                if alias.asname:
                    scope.imports[alias.asname] = Binding(alias.name)
                else:
                    top = alias.name.split(".")[0]
                    scope.imports[top] = Binding(top)
            return
        assert isinstance(node, ast.ImportFrom)
        base = _absolute_module(info, node.module, node.level)
        if base is None:
            return
        for alias in node.names:
            if alias.name == "*":
                scope.star_imports.append(base)
                info.imported.append(Binding(base))
            else:
                binding = Binding(base, alias.name)
                scope.imports[alias.asname or alias.name] = binding
                info.imported.append(binding)

    # ------------------------------------------------------------- resolution

    def is_module(self, name: str) -> bool:
        return name in self.modules or name in self._namespaces

    def lookup_global(
        self, module: str, name: str, _seen: frozenset = frozenset()
    ) -> Target | None:
        """What ``name`` is in ``module``'s global namespace (follows re-exports)."""
        key = (module, name)
        if key in _seen:
            return None
        _seen = _seen | {key}
        info = self.modules.get(module)
        if info is not None:
            scope = info.scope
            if name in scope.defs:
                return ("def", node_id(module, scope.defs[name]))
            if name in scope.imports:
                return self.resolve_binding(scope.imports[name], _seen)
            for star in scope.star_imports:
                target = self.lookup_global(star, name, _seen)
                if target is not None:
                    return target
        sub = f"{module}.{name}"
        return ("module", sub) if self.is_module(sub) else None

    def resolve_binding(self, binding: Binding, _seen: frozenset = frozenset()) -> Target | None:
        if binding.attr is None:
            return ("module", binding.module) if self.is_module(binding.module) else None
        return self.lookup_global(binding.module, binding.attr, _seen)

    def lookup_name(self, scope: Scope, name: str) -> Target | None:
        """Python's LEGB lookup, minus builtins; class bodies are only visible
        from themselves, and a local variable shadows everything outside."""
        s: Scope | None = scope
        while s is not None and s.kind is not NodeType.MODULE:
            if s.kind is not NodeType.CLASS or s is scope:
                if name in s.defs:
                    return ("def", node_id(s.module, s.defs[name]))
                if name in s.imports:
                    return self.resolve_binding(s.imports[name])
                if name in s.locals:
                    return None
            s = s.parent
        return self.lookup_global(scope.module, name)

    def resolve_expr(self, scope: Scope, expr: ast.expr) -> Target | None:
        if isinstance(expr, ast.Name):
            return self.lookup_name(scope, expr.id)
        if isinstance(expr, ast.Attribute):
            base = self.resolve_expr(scope, expr.value)
            return self.member(base, expr.attr) if base is not None else None
        return None

    def member(self, target: Target, attr: str) -> Target | None:
        kind, name = target
        if kind == "module":
            return self.lookup_global(name, attr)
        definition = self.definitions.get(name)
        if definition is not None and definition.kind is NodeType.CLASS:
            found = self.lookup_method(name, attr)
            return ("def", found) if found else None
        return None

    # --------------------------------------------------------------- classes

    def bases(self, class_id: str) -> list[str]:
        if self._bases is None:
            self._bases = {}
            for d in self.definitions.values():
                if d.kind is NodeType.CLASS:
                    self._bases[d.id] = self._resolve_bases(d)
        return self._bases.get(class_id, [])

    def _resolve_bases(self, d: Definition) -> list[str]:
        node = d.scope.node
        assert isinstance(node, ast.ClassDef) and d.scope.parent is not None
        found = []
        for base in node.bases:
            target = self.resolve_expr(d.scope.parent, base)
            if target and target[0] == "def" and self._is_class(target[1]):
                found.append(target[1])
        return found

    def _is_class(self, def_id: str) -> bool:
        d = self.definitions.get(def_id)
        return d is not None and d.kind is NodeType.CLASS

    def is_property(self, def_id: str) -> bool:
        d = self.definitions.get(def_id)
        return d is not None and d.is_property

    def mro(self, class_id: str, _stack: tuple[str, ...] = ()) -> list[str]:
        """Depth-first, keep-last-occurrence linearisation: equals C3 on the
        hierarchies real code uses (single inheritance, diamonds)."""
        if class_id in self._mro:
            return self._mro[class_id]
        if class_id in _stack:
            return [class_id]
        sequence = [class_id]
        for base in self.bases(class_id):
            sequence += self.mro(base, (*_stack, class_id))
        seen: set[str] = set()
        order = []
        for c in reversed(sequence):
            if c not in seen:
                seen.add(c)
                order.append(c)
        order.reverse()
        self._mro[class_id] = order
        return order

    def lookup_method(self, class_id: str, name: str, *, skip_self: bool = False) -> str | None:
        for c in self.mro(class_id)[1 if skip_self else 0 :]:
            scope = self.definitions[c].scope
            if name in scope.defs:
                return node_id(scope.module, scope.defs[name])
        return None

    def overrides(self, class_id: str, name: str) -> list[str]:
        """``name`` as redefined by project subclasses of ``class_id``."""
        if self._subclasses is None:
            self._subclasses = defaultdict(list)
            for d in self.definitions.values():
                if d.kind is NodeType.CLASS:
                    for base in self.bases(d.id):
                        self._subclasses[base].append(d.id)
        found, stack, seen = [], list(self._subclasses.get(class_id, [])), set()
        while stack:
            c = stack.pop()
            if c in seen:
                continue
            seen.add(c)
            scope = self.definitions[c].scope
            if name in scope.defs:
                found.append(node_id(scope.module, scope.defs[name]))
            stack.extend(self._subclasses.get(c, []))
        return sorted(found)


# ---------------------------------------------------------------- helpers


def _scope_members(node: ast.AST):
    """Definitions and imports belonging to ``node``'s scope, including those
    nested in if/try/with/for blocks, but not those of nested scopes."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _DEF_TYPES + _IMPORT_TYPES):
            yield child
        elif isinstance(child, ast.stmt | ast.excepthandler | ast.match_case):
            yield from _scope_members(child)


def _kind(node: ast.AST, parent: Scope, test_file: bool) -> NodeType:
    if isinstance(node, ast.ClassDef):
        return NodeType.CLASS
    assert isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    is_test_name = test_file and node.name.startswith("test")
    if parent.kind is NodeType.CLASS:
        if is_test_name and parent.qualname.split(".")[-1].startswith("Test"):
            return NodeType.TEST
        return NodeType.METHOD
    if parent.kind is NodeType.MODULE and is_test_name:
        return NodeType.TEST
    return NodeType.FUNCTION


def _property_role(node: ast.AST) -> str | None:
    """ "property" for @property / @cached_property, "accessor" for
    @x.setter / @x.getter / @x.deleter, None for anything else."""
    for d in getattr(node, "decorator_list", ()):
        if isinstance(d, ast.Name) and d.id in ("property", "cached_property"):
            return "property"
        if isinstance(d, ast.Attribute):
            if d.attr == "cached_property":
                return "property"
            if d.attr in ("setter", "getter", "deleter"):
                return "accessor"
    return None


def _signature(node: ast.AST) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        return f"({bases})" if bases else ""
    assert isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    sig = f"({ast.unparse(node.args)})"
    if node.returns is not None:
        sig += f" -> {ast.unparse(node.returns)}"
    return sig


def _function_locals(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    args = node.args
    names = {a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)}
    names.update(a.arg for a in (args.vararg, args.kwarg) if a is not None)
    declared_global: set[str] = set()
    stack: list[ast.AST] = list(node.body)
    while stack:
        n = stack.pop()
        if isinstance(n, (*_DEF_TYPES, ast.Lambda)):
            continue  # nested scope: its names are not ours
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            names.add(n.id)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            names.add(n.name)
        elif isinstance(n, ast.Global | ast.Nonlocal):
            declared_global.update(n.names)
        stack.extend(ast.iter_child_nodes(n))
    return names - declared_global


def _absolute_module(info: ModuleInfo, module: str | None, level: int) -> str | None:
    if level == 0:
        return module
    package = info.name if info.is_package else info.name.rpartition(".")[0]
    parts = package.split(".") if package else []
    if level - 1 > len(parts):
        return None
    parts = parts[: len(parts) - (level - 1)]
    if module:
        parts.append(module)
    return ".".join(parts) or None
