"""Spectrum-based fault localization on the trace layers.

Plain SBFL asks which units the failing tests ran and the passing ones did
not. The layers split a unit into finer elements, each with its own spectrum:

lines       (function, line) executed
arcs        (function, line, line) branch taken
context     a call string (the callee and its last callers)
values      (function, shape) a return of that shape (``list:empty``)
exceptions  (function, exception, raised / caught / propagated)

An element is suspect when the failing tests hit it and few passing tests do
(Ochiai, as for units); a unit scores the maximum over its elements, as
statement-level SBFL is lifted to methods. ``layers`` pools every element.
The failing side is the fix's failing tests, the passing side every other
traced test that passed.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from ..graph.layers import decode_lines, decode_pairs
from ..store import Store
from .corpus import Corpus
from .failing import ochiai

LAYERS = ("lines", "arcs", "context", "values", "exceptions")
POOLED = "layers"


def methods(available: tuple[str, ...], *, dense: bool = False) -> tuple[str, ...]:
    """The failing-test methods of the layers found: each alone, and with the
    text signal (BM25, and the dense retriever when configured)."""
    layers = (*available, POOLED) if available else ()
    texts = ("", "bm25+", *(("dense+",) if dense else ()))
    return tuple(f"{text}sbfl-{layer}" for layer in layers for text in texts)


_HOW = ("raised", "handled", "unwound")


class LayerSpectra:
    """Per test, the elements of each layer, and the unit each belongs to."""

    def __init__(self, store: Store, corpus: Corpus, failing: set[str]) -> None:
        c = store.conn
        names = {r[0]: r[1] for r in c.execute("SELECT id, name FROM traces")}
        outcome = dict(c.execute("SELECT id, outcome FROM traces"))
        self.failing_ids = {i for i, n in names.items() if n in failing}
        self.passing_ids = {
            i for i in names if i not in self.failing_ids and outcome.get(i) == "passed"
        }
        nodes = dict(c.execute("SELECT id, node FROM symbols"))
        unit_of = {sid: corpus.unit_of(node) for sid, node in nodes.items()}
        self.elements: dict[str, dict[int, set]] = {layer: defaultdict(set) for layer in LAYERS}
        self.unit: dict[tuple, str] = {}

        def add(layer: str, trace: int, element: tuple, unit: str | None) -> None:
            if unit is not None and trace in self.failing_ids | self.passing_ids:
                self.elements[layer][trace].add(element)
                self.unit[element] = unit

        for trace, symbol, base, lines, arcs in c.execute(
            "SELECT trace_id, symbol, base, lines, arcs FROM trace_lines"
        ):
            unit = unit_of.get(symbol)
            for line in decode_lines(lines, base):
                add("lines", trace, ("line", symbol, line), unit)
            for a, b in decode_pairs(arcs, base) if arcs else ():
                add("arcs", trace, ("arc", symbol, a, b), unit)
        last = dict(c.execute("SELECT id, symbol FROM contexts"))
        for trace, context in c.execute("SELECT trace_id, context FROM trace_contexts"):
            add("context", trace, ("context", context), unit_of.get(last.get(context)))
        for trace, symbol, shape in c.execute("SELECT trace_id, symbol, shape FROM trace_values"):
            add("values", trace, ("value", symbol, shape), unit_of.get(symbol))
        for trace, symbol, name, *counts in c.execute(
            "SELECT trace_id, symbol, exception, raised, handled, unwound FROM trace_exceptions"
        ):
            for how, n in zip(_HOW, counts, strict=True):
                if n:
                    add("exceptions", trace, ("exception", symbol, name, how), unit_of.get(symbol))

    def available(self) -> tuple[str, ...]:
        """Layers with elements on the failing side."""
        return tuple(
            layer for layer in LAYERS if any(self.elements[layer].get(t) for t in self.failing_ids)
        )

    def scores(self, layer: str) -> dict[str, float]:
        chosen = self.available() if layer == POOLED else (layer,)
        failing = [
            set().union(*(self.elements[x].get(t, set()) for x in chosen)) for t in self.failing_ids
        ]
        passing: Counter = Counter()
        for x in chosen:
            for t in self.passing_ids:
                passing.update(self.elements[x].get(t, ()))
        by_unit: dict[str, float] = {}
        for element, score in ochiai([f for f in failing if f], passing).items():
            unit = self.unit[element]
            by_unit[unit] = max(by_unit.get(unit, 0.0), score)
        return by_unit

    def line_scores(self) -> dict[str, dict[int, float]]:
        """Per unit, the score of each line the failing tests ran (file line numbers)."""
        failing = [self.elements["lines"].get(t, set()) for t in self.failing_ids]
        passing: Counter = Counter()
        for t in self.passing_ids:
            passing.update(self.elements["lines"].get(t, ()))
        by_unit: dict[str, dict[int, float]] = defaultdict(dict)
        for element, score in ochiai([f for f in failing if f], passing).items():
            by_unit[self.unit[element]][element[2]] = score
        return dict(by_unit)
