"""Co-change: units that past commits modified together.

Code that changed together tends to change together again ("logical
coupling"). For a task, only the ancestors of its base commit count, so the
fix it asks about, and anything after it, never leak in.

A unit is keyed by ``path::qualname`` as it was in each commit, and matched to
the base commit's units by the same key; code renamed since is simply lost.
"""

from __future__ import annotations

import ast
import json
import math
import subprocess
import warnings
from collections import Counter, defaultdict
from collections.abc import Iterable
from itertools import combinations
from pathlib import Path

from ..parser.symbols import _scope_members
from .mine import _enclosing, git, is_test_path, parse_diff

MAX_UNITS_PER_COMMIT = 30  # bulk renames and formatting passes say nothing about coupling
MAX_COMMITS = 3000  # the most recent history: enough coupling, bounded cost
_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


class CatFile:
    """One ``git cat-file --batch`` process for every blob we read."""

    def __init__(self, repo: Path) -> None:
        self.proc = subprocess.Popen(
            ["git", "-C", str(repo), "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

    def read(self, rev_path: str) -> tuple[str, bytes] | None:
        """(blob sha, content), or None when the path does not exist there."""
        assert self.proc.stdin and self.proc.stdout
        self.proc.stdin.write(rev_path.encode() + b"\n")
        self.proc.stdin.flush()
        header = self.proc.stdout.readline()
        if header.endswith(b" missing\n"):
            return None
        sha, _, size = header.split()
        data = self.proc.stdout.read(int(size))
        self.proc.stdout.read(1)  # the newline after each object
        return sha.decode(), data

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        self.proc.wait()


def source_units(source: bytes) -> list[tuple[int, int, str]]:
    """(first line, last line, qualname) of classes, methods and module-level
    functions: the units of the benchmark, without nested functions."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    units: list[tuple[int, int, str]] = []

    def walk(node: ast.AST, prefix: str) -> None:
        for child in _scope_members(node):
            if not isinstance(child, _DEFS):
                continue
            qualname = f"{prefix}.{child.name}" if prefix else child.name
            start = min([child.lineno, *(d.lineno for d in child.decorator_list)])
            units.append((start, child.end_lineno or child.lineno, qualname))
            if isinstance(child, ast.ClassDef):
                walk(child, qualname)

    walk(tree, "")
    return units


def _touched(
    cat: CatFile,
    rev: str,
    path: str | None,
    ranges: list[tuple[int, int]],
    parsed: dict[str, list[tuple[int, int, str]]],
) -> set[str]:
    if path is None or is_test_path(path) or not ranges:
        return set()
    blob = cat.read(f"{rev}:{path}")
    if blob is None:
        return set()
    if blob[0] not in parsed:  # a file's "after" is often the next commit's "before"
        parsed[blob[0]] = source_units(blob[1])
    units = parsed[blob[0]]
    touched = set()
    for start, count in ranges:
        spans = [(line, line) for line in range(start, start + count)] or [(start, start + 1)]
        for first, last in spans:
            if qualname := _enclosing(units, first, last):
                touched.add(f"{path}::{qualname}")
    return touched


def unit_history(repo: Path, cache: Path, max_commits: int = MAX_COMMITS) -> dict[str, list[str]]:
    """Commit sha -> units it modified (on either side of its diff), for the
    ``max_commits`` most recent non-merge commits touching Python files.
    Cached; only new commits are read."""
    history: dict[str, list[str]] = json.loads(cache.read_text()) if cache.exists() else {}
    log = git(
        repo,
        "log",
        "--no-merges",
        f"--max-count={max_commits}",
        "-U0",
        "-M",
        "--format=%x00%H %P",
        "--",
        "*.py",
    )
    cat = CatFile(repo)
    parsed: dict[str, list[tuple[int, int, str]]] = {}
    try:
        for chunk in log.split("\x00")[1:]:
            header, _, diff = chunk.partition("\n")
            sha, *parents = header.split()
            if sha in history:
                continue
            keys: set[str] = set()
            if parents:  # the root commit adds everything: no coupling to learn
                for change in parse_diff(diff):
                    keys |= _touched(cat, parents[0], change.old_path, change.old_ranges, parsed)
                    keys |= _touched(cat, sha, change.new_path, change.new_ranges, parsed)
            history[sha] = sorted(keys)
    finally:
        cat.close()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(history))
    return history


def cochange_graph(
    history: dict[str, list[str]], ancestors: set[str], key_to_unit: dict[str, str]
) -> dict[str, dict[str, float]]:
    """Units linked by how often they changed together before the base:
    ``together / sqrt(changes(a) * changes(b))`` (cosine, in (0, 1])."""
    changes: Counter[str] = Counter()
    together: Counter[tuple[str, str]] = Counter()
    for sha in ancestors:
        units = {key_to_unit[k] for k in history.get(sha, ()) if k in key_to_unit}
        if len(units) > MAX_UNITS_PER_COMMIT:
            continue
        changes.update(units)
        together.update(combinations(sorted(units), 2))
    graph: dict[str, dict[str, float]] = defaultdict(dict)
    for (a, b), n in together.items():
        graph[a][b] = graph[b][a] = n / math.sqrt(changes[a] * changes[b])
    return graph


def is_git_repository(path: Path) -> bool:
    """A work tree or a bare clone (SWE-bench repositories are cloned bare)."""
    if not path.exists():
        return False
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--git-dir"], capture_output=True, text=True
    )
    return result.returncode == 0


def ancestors(repo: Path, commit: str) -> set[str]:
    return set(git(repo, "rev-list", commit).split())


def unit_keys(units: Iterable[tuple[str, str]]) -> dict[str, str]:
    """``path::qualname`` -> unit id, for (unit id, file) pairs."""
    return {f"{file}::{uid.partition(':')[2]}": uid for uid, file in units}
