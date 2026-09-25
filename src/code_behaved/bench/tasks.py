"""A benchmark task: one historical fix, seen from the commit before it."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

# How much of the fix the query reveals, from least to most.
REGIMES = ("title", "masked", "message")


@dataclass
class Task:
    id: str  # "<repo>@<short fix sha>"
    repo: str
    repo_path: str
    fix_commit: str
    base_commit: str  # the fix's parent: the code the query is asked about
    subject: str
    body: str
    masked: str  # subject + body with the project's code identifiers masked
    gold: list[str]  # units (function, method, class) the fix modified, ids at base
    gold_files: list[str]
    fix_tests: list[str] = field(default_factory=list)  # tests the fix added or changed
    module_level_lines: int = 0  # changed source lines outside any unit
    leaky: bool = False  # the raw message names a gold unit

    def query(self, regime: str) -> str:
        if regime == "title":
            return self.subject
        if regime == "masked":
            return self.masked
        if regime == "message":
            return f"{self.subject}\n\n{self.body}".strip()
        raise ValueError(f"unknown regime {regime!r} (expected one of {REGIMES})")


def write_tasks(path: Path, tasks: Iterable[Task]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for task in tasks:
            fh.write(json.dumps(asdict(task)) + "\n")


def read_tasks(path: Path) -> list[Task]:
    with path.open(encoding="utf-8") as fh:
        return [Task(**json.loads(line)) for line in fh if line.strip()]
