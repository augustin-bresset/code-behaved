"""Graph vocabulary shared by the parser, the trace ingestion and the queries.

Node ids are ``module`` for modules and ``module:qualname`` for everything else,
where ``qualname`` is exactly CPython's ``co_qualname`` (``Class.method``,
``outer.<locals>.inner``) so runtime frames map onto static definitions.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class NodeType(StrEnum):
    MODULE = "module"
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    TEST = "test"


class EdgeType(StrEnum):
    CALLS = "calls"
    IMPORTS = "imports"
    INHERITS = "inherits"


class Resolution(StrEnum):
    """How a ``calls`` edge is known; same vocabulary as code-graph-rag."""

    EXACT = "exact"  # static, bound through scope, import or class hierarchy
    HEURISTIC = "heuristic"  # static, bound by method name only
    TRACE_CONFIRMED = "trace_confirmed"  # static edge observed at runtime
    DYNAMIC = "dynamic"  # observed at runtime only


@dataclass(frozen=True, slots=True)
class Node:
    id: str
    type: NodeType
    name: str
    module: str
    qualname: str
    file: str
    line_start: int
    line_end: int
    parent: str | None = None
    signature: str = ""
    dynamic_only: bool = False


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    target: str
    type: EdgeType
    static_resolution: Resolution | None = None


def node_id(module: str, qualname: str = "") -> str:
    return f"{module}:{qualname}" if qualname else module


def resolution_of(static_resolution: str | None, dyn_count: int) -> Resolution:
    if dyn_count:
        return Resolution.TRACE_CONFIRMED if static_resolution else Resolution.DYNAMIC
    return Resolution(static_resolution)


def normalize_qualname(qualname: str) -> str:
    """Fold synthetic code objects onto their lexical parent.

    ``f.<locals>.<lambda>`` -> ``f``, ``C.m.<locals>.<genexpr>`` -> ``C.m``,
    ``<module>`` -> ``""`` (the module itself).
    """
    parts = qualname.split(".")
    while parts and parts[-1].startswith("<"):
        parts.pop()
    return ".".join(parts)
