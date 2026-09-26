"""Turn a repository's fix commits into localization tasks.

For each commit whose subject matches a pattern (conventional ``fix`` by
default), the parent commit is extracted into a workspace and parsed. The
gold answer is every function, method or class body of the *parent* that the
fix's diff touches; nested functions count as their enclosing function, since
that is what one would open. Changes to tests are recorded separately: they are
the tests that reproduce the bug, useful to later regimes, never gold.
"""

from __future__ import annotations

import ast
import io
import re
import subprocess
import tarfile
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from ..parser.modules import is_test_file
from ..parser.symbols import Project
from ..schema import NodeType
from .tasks import Task

DEFAULT_PATTERN = r"^fix\b"
_UNIT_KINDS = (NodeType.FUNCTION, NodeType.METHOD, NodeType.CLASS)
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_CONVENTIONAL = re.compile(r"^\w+(\([^)]*\))?!?:\s*")
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


@dataclass
class FileChange:
    old_path: str | None  # None: the fix created the file
    new_path: str | None  # None: the fix deleted the file
    old_ranges: list[tuple[int, int]] = field(default_factory=list)  # (start, count)
    new_ranges: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class MineReport:
    matched: int = 0
    tasks: int = 0
    skipped: dict[str, int] = field(default_factory=dict)

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


def git(repo: Path, *args: str) -> str:
    """git's output as text; bytes that are not UTF-8 (old latin-1 files in a
    diff) are replaced rather than fatal."""
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def is_test_path(path: str) -> bool:
    p = Path(path)
    return is_test_file(p) or p.name == "conftest.py" or bool({"test", "tests"} & set(p.parts))


# ------------------------------------------------------------------ history


def fix_commits(repo: Path, pattern: str = DEFAULT_PATTERN) -> Iterator[tuple[str, str, str, str]]:
    """(sha, parent, subject, body) of single-parent commits matching ``pattern``."""
    regex = re.compile(pattern)
    log = git(repo, "log", "--format=%H%x1f%P%x1f%s%x1f%b%x1e")
    for entry in log.split("\x1e"):
        entry = entry.strip("\n")
        if not entry:
            continue
        sha, parents, subject, body = entry.split("\x1f")
        parents = parents.split()
        if len(parents) == 1 and regex.search(subject):
            yield sha, parents[0], subject, body.strip()


def parse_diff(diff: str) -> list[FileChange]:
    changes: list[FileChange] = []
    current: FileChange | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            current = FileChange(None, None)
            changes.append(current)
        elif current is None:
            continue
        elif line.startswith("--- "):
            current.old_path = None if line[4:] == "/dev/null" else line[6:]
        elif line.startswith("+++ "):
            current.new_path = None if line[4:] == "/dev/null" else line[6:]
        elif m := _HUNK.match(line):
            a, b, c, d = m.groups()
            current.old_ranges.append((int(a), 1 if b is None else int(b)))
            current.new_ranges.append((int(c), 1 if d is None else int(d)))
    return changes


def changed_files(repo: Path, base: str, fix: str) -> list[FileChange]:
    return parse_diff(git(repo, "diff", "-U0", "-M", base, fix, "--", "*.py"))


def checkout(repo: Path, commit: str, dest: Path) -> Path:
    """Extract ``commit``'s tree into ``dest`` (read-only for ``repo``; cached)."""
    marker = dest / ".code-behaved-checkout"
    if marker.exists():
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(
        ["git", "-C", str(repo), "archive", "--format=tar", commit],
        capture_output=True,
        check=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(dest, filter="data")
    marker.write_text(commit + "\n")
    return dest


def workspace(workdir: Path, repo_name: str, commit: str) -> Path:
    return workdir / repo_name / commit[:12]


# --------------------------------------------------------------------- gold


def _units_by_file(project: Project) -> dict[str, list[tuple[int, int, str]]]:
    units: dict[str, list[tuple[int, int, str]]] = {}
    for d in project.definitions.values():
        if d.kind not in _UNIT_KINDS or "<locals>" in d.scope.qualname:
            continue
        file = project.modules[d.scope.module].file
        units.setdefault(file, []).append((d.line_start, d.line_end, d.id))
    return units


def _enclosing(units: list[tuple[int, int, str]], first: int, last: int) -> str | None:
    """Innermost unit containing lines ``first..last``."""
    best = None
    for start, end, uid in units:
        if start <= first and last <= end and (best is None or end - start < best[1] - best[0]):
            best = (start, end, uid)
    return best[2] if best else None


def gold_units(project: Project, changes: list[FileChange]) -> tuple[list[str], list[str], int]:
    """(units, files, module-level lines) the fix touches on the base side."""
    units = _units_by_file(project)
    gold: set[str] = set()
    files: set[str] = set()
    module_level = 0
    for change in changes:
        path = change.old_path
        if path is None or is_test_path(path):
            continue
        files.add(path)
        in_file = units.get(path, [])
        for start, count in change.old_ranges:
            if count:  # modified or deleted lines
                for line in range(start, start + count):
                    uid = _enclosing(in_file, line, line)
                    if uid:
                        gold.add(uid)
                    else:
                        module_level += 1
            else:  # pure insertion after line `start`: inside a unit iff both neighbours are
                uid = _enclosing(in_file, start, start + 1) if start else None
                if uid:
                    gold.add(uid)
                else:
                    module_level += 1
    return sorted(gold), sorted(files), module_level


def fix_tests(repo: Path, fix: str, changes: list[FileChange]) -> list[str]:
    """pytest node ids (without parameters) of tests the fix adds or edits."""
    found: set[str] = set()
    for change in changes:
        path = change.new_path
        if path is None or not is_test_path(path):
            continue
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(git(repo, "show", f"{fix}:{path}"))
        except SyntaxError:
            continue
        lines = {line for start, count in change.new_ranges for line in range(start, start + count)}
        for nodeid, start, end in _test_functions(path, tree):
            if any(start <= line <= end for line in lines):
                found.add(nodeid)
    return sorted(found)


def _test_functions(path: str, tree: ast.Module) -> Iterator[tuple[str, int, int]]:
    def span(node: ast.AST) -> tuple[int, int]:
        decorators = [d.lineno for d in getattr(node, "decorator_list", [])]
        return min([node.lineno, *decorators]), node.end_lineno or node.lineno

    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith(
            "test"
        ):
            yield (f"{path}::{node.name}", *span(node))
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for item in node.body:
                if isinstance(
                    item, ast.FunctionDef | ast.AsyncFunctionDef
                ) and item.name.startswith("test"):
                    yield (f"{path}::{node.name}::{item.name}", *span(item))


# -------------------------------------------------------------------- query


def project_symbols(project: Project) -> set[str]:
    names = {d.name for d in project.definitions.values()}
    names.update(m.rpartition(".")[2] for m in project.modules)
    return names


def mask_identifiers(message: str, symbols: set[str]) -> str:
    """Hide what grep could match verbatim: backticked code, and code-shaped
    tokens (dotted, snake_case, camelCase) naming a project symbol. Plain words
    stay, even when a function shares their name: a user would write them too."""
    text = _CONVENTIONAL.sub("", message)
    text = re.sub(r"`[^`\n]+`", "…", text)

    def replace(m: re.Match) -> str:
        token = m.group(0)
        code_shaped = "." in token or "_" in token or re.search(r"[a-z][A-Z]", token)
        if code_shaped and any(part in symbols for part in token.split(".")):
            return "…"
        return token

    return _IDENTIFIER.sub(replace, text)


def names_gold(message: str, gold: list[str]) -> bool:
    for uid in gold:
        name = uid.rpartition(":")[2].rpartition(".")[2]
        if len(name) >= 3 and re.search(rf"(?<![\w.]){re.escape(name)}(?!\w)", message):
            return True
    return False


# --------------------------------------------------------------------- mine


def mine(
    repo: Path,
    workdir: Path,
    *,
    pattern: str = DEFAULT_PATTERN,
    limit: int | None = None,
    name: str | None = None,
) -> tuple[list[Task], MineReport]:
    repo = repo.resolve()
    repo_name = name or repo.name
    report = MineReport()
    tasks: list[Task] = []
    for sha, base, subject, body in fix_commits(repo, pattern):
        if limit is not None and len(tasks) >= limit:
            break
        report.matched += 1
        changes = changed_files(repo, base, sha)
        if not any(c.old_path and not is_test_path(c.old_path) for c in changes):
            report.skip("no python source changed")
            continue
        project = Project.parse(checkout(repo, base, workspace(workdir, repo_name, base)))
        gold, files, module_level = gold_units(project, changes)
        if not gold:
            report.skip("no function, method or class touched")
            continue
        message = f"{subject}\n\n{body}".strip()
        tasks.append(
            Task(
                id=f"{repo_name}@{sha[:8]}",
                repo=repo_name,
                repo_path=str(repo),
                fix_commit=sha,
                base_commit=base,
                subject=subject,
                body=body,
                masked=mask_identifiers(message, project_symbols(project)),
                gold=gold,
                gold_files=files,
                fix_tests=fix_tests(repo, sha, changes),
                module_level_lines=module_level,
                leaky=names_gold(message, gold),
            )
        )
        report.tasks += 1
    return tasks, report
