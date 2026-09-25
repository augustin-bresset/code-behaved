"""Retrieval units of one indexed workspace: every function, method and class
of the project code (tests excluded), with the source an agent would read.

Nested functions are not units: they belong to their enclosing function, as
in the gold answers. A class unit is its header (signature, docstring, class
attributes), since its methods are units of their own.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path

from ..store import Store
from .mine import is_test_path
from .text import tokenize

CHARS_PER_TOKEN = 4


@dataclass(frozen=True, slots=True)
class Unit:
    id: str
    type: str
    file: str
    start: int
    end: int
    text: str
    cost: int  # tokens an agent spends reading it (rough: 4 characters per token)


def unit_id(node_id: str) -> str:
    """The unit a node belongs to: nested definitions fold into their owner."""
    cut = node_id.find(".<locals>")
    return node_id if cut < 0 else node_id[:cut]


class Corpus:
    def __init__(self, root: Path, store: Store) -> None:
        rows = store.conn.execute(
            """SELECT id, type, qualname, file, line_start, line_end, parent FROM nodes
               WHERE type IN ('function', 'method', 'class') AND dynamic_only = 0
               ORDER BY file, line_start"""
        ).fetchall()
        first_member: dict[str, int] = {}
        for r in rows:
            if r["parent"] and r["line_start"] < first_member.get(r["parent"], 1 << 30):
                first_member[r["parent"]] = r["line_start"]
        sources: dict[str, list[str]] = {}
        self.units: dict[str, Unit] = {}
        for r in rows:
            if "<locals>" in r["qualname"] or is_test_path(r["file"]):
                continue
            if r["file"] not in sources:
                sources[r["file"]] = (root / r["file"]).read_text(errors="replace").splitlines()
            end = r["line_end"]
            if r["type"] == "class" and r["id"] in first_member:
                end = min(end, first_member[r["id"]] - 1)
            text = "\n".join(sources[r["file"]][r["line_start"] - 1 : end])
            cost = max(1, len(text) // CHARS_PER_TOKEN)
            self.units[r["id"]] = Unit(
                r["id"], r["type"], r["file"], r["line_start"], end, text, cost
            )
        self.order = {uid: i for i, uid in enumerate(self.units)}
        self.tokens: dict[str, Counter[str]] = {
            uid: Counter(tokenize(f"{u.file} {uid.replace(':', ' ')} {u.text}"))
            for uid, u in self.units.items()
        }

    def __len__(self) -> int:
        return len(self.units)

    def unit_of(self, node_id: str) -> str | None:
        uid = unit_id(node_id)
        return uid if uid in self.units else None

    def view(self) -> CorpusView:
        return CorpusView(self)


class CorpusView:
    """What ranking and scoring need from a corpus (order, files, costs),
    without source text or tokens: cheap to keep for many tasks at once."""

    def __init__(self, corpus: Corpus) -> None:
        self.units = {uid: replace(u, text="") for uid, u in corpus.units.items()}
        self.order = corpus.order

    def __len__(self) -> int:
        return len(self.units)


def rank(corpus: Corpus | CorpusView, scores: dict[str, float]) -> list[str]:
    """Every unit, best first; unscored units keep corpus order at the end."""
    return sorted(corpus.units, key=lambda uid: (-scores.get(uid, 0.0), corpus.order[uid]))
