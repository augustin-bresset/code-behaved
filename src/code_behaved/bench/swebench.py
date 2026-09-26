"""SWE-bench tasks: real GitHub issues of large Python projects.

Each instance gives the repository, its base commit, the issue text, the
gold patch (source only), the test patch, and the tests that must go from
failing to passing (FAIL_TO_PASS) or keep passing (PASS_TO_PASS). The dataset
is read from the Hugging Face datasets server (no dependency), repositories
are cloned bare once, and the gold is every function, method or class body
the gold patch changes at the base commit, as for mined tasks.

Execution (tracing the tests) needs the instance's environment: the official
images ``swebench/sweb.eval.x86_64.<instance>`` (Python 3.5 to 3.11).
"""

from __future__ import annotations

import json
import subprocess
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from ..parser.symbols import Project
from .mine import (
    FileChange,
    checkout,
    gold_units,
    mask_identifiers,
    names_gold,
    project_symbols,
    workspace,
)
from .tasks import Task

DATASETS = {
    "verified": "princeton-nlp/SWE-bench_Verified",
    "lite": "princeton-nlp/SWE-bench_Lite",
}
_ROWS = "https://datasets-server.huggingface.co/rows"
_PAGE = 100


def fetch_dataset(name: str, cache: Path) -> list[dict]:
    """Every instance of a SWE-bench dataset (``verified``, ``lite`` or a
    Hugging Face id), cached as JSON."""
    dataset = DATASETS.get(name, name)
    path = cache / f"{dataset.replace('/', '__')}.json"
    if path.exists():
        return json.loads(path.read_text())
    rows: list[dict] = []
    while True:
        query = urllib.parse.urlencode(
            {"dataset": dataset, "config": "default", "split": "test",
             "offset": len(rows), "length": _PAGE}
        )  # fmt: skip
        with urllib.request.urlopen(f"{_ROWS}?{query}", timeout=60) as response:
            page = json.load(response)
        rows += [r["row"] for r in page["rows"]]
        if not page["rows"] or len(rows) >= page["num_rows_total"]:
            break
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows))
    return rows


def repo_name(repo: str) -> str:
    """``django/django`` -> ``django__django``, as SWE-bench instance ids do."""
    return repo.replace("/", "__")


def clone(repo: str, repos_dir: Path) -> Path:
    """A bare clone of ``owner/name`` (every branch: base commits live on
    release branches too), fetched once."""
    path = repos_dir / f"{repo_name(repo)}.git"
    if not path.exists():
        repos_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "clone", "--bare", "--quiet", f"https://github.com/{repo}.git", str(path)],
            check=True,
        )
    return path


def image(instance_id: str) -> str:
    """The official evaluation image of an instance."""
    return f"swebench/sweb.eval.x86_64.{instance_id.replace('__', '_1776_')}:latest"


def parse_patch(patch: str) -> list[FileChange]:
    """Exact changed lines of a unified diff with context: on the old side,
    runs of removed lines as (start, count) and pure insertions as
    (line after which, 0), as ``git diff -U0`` would report them."""
    changes: list[FileChange] = []
    current: FileChange | None = None
    old = new = 0
    removed: list[int] = []  # the current run of '-' lines
    inserted_after: int | None = None
    added: list[int] = []

    def flush() -> None:
        nonlocal removed, inserted_after, added
        if current is not None:
            if removed:
                current.old_ranges.append((removed[0], len(removed)))
            elif inserted_after is not None:
                current.old_ranges.append((inserted_after, 0))
            if added:
                current.new_ranges.append((added[0], len(added)))
        removed, inserted_after, added = [], None, []

    for line in patch.splitlines():
        if line.startswith("diff --git "):
            flush()
            current = FileChange(None, None)
            changes.append(current)
        elif current is None:
            continue
        elif line.startswith("--- "):
            current.old_path = None if line[4:].strip() == "/dev/null" else line[6:].strip()
        elif line.startswith("+++ "):
            current.new_path = None if line[4:].strip() == "/dev/null" else line[6:].strip()
        elif line.startswith("@@"):
            flush()
            header = line.split("@@")[1].split()
            old = int(header[0][1:].split(",")[0])
            new = int(header[1][1:].split(",")[0])
        elif line.startswith("-"):
            removed.append(old)
            old += 1
        elif line.startswith("+"):
            if not removed and inserted_after is None:
                inserted_after = old - 1
            added.append(new)
            new += 1
        elif line.startswith("\\"):
            continue  # "\ No newline at end of file"
        else:  # context
            flush()
            old += 1
            new += 1
    flush()
    return changes


def import_tasks(
    dataset: str,
    workdir: Path,
    repos_dir: Path,
    *,
    repos: tuple[str, ...] = (),
    instances: tuple[str, ...] = (),
    limit: int | None = None,
    jobs: int = 1,
    echo=print,
) -> list[Task]:
    """Instances of ``dataset`` (optionally only some repos or instance ids)
    as tasks: repositories cloned, base commits checked out and parsed."""
    rows = fetch_dataset(dataset, workdir / "swebench")
    if repos:
        rows = [r for r in rows if r["repo"] in repos or repo_name(r["repo"]) in repos]
    if instances:
        rows = [r for r in rows if r["instance_id"] in instances]
    rows = rows[:limit] if limit else rows
    paths = {}
    for repo in sorted({r["repo"] for r in rows}):
        echo(f"clone {repo}")
        paths[repo] = clone(repo, repos_dir)
    tasks: dict[str, Task] = {}

    def done(task: Task) -> None:
        tasks[task.id] = task
        echo(f"[{len(tasks)}/{len(rows)}] {task.id}: {len(task.gold)} gold units")

    if jobs <= 1:
        for row in rows:
            done(to_task(row, paths[row["repo"]], workdir))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            futures = [pool.submit(to_task, r, paths[r["repo"]], workdir) for r in rows]
            for future in as_completed(futures):
                done(future.result())
    return [tasks[r["instance_id"]] for r in rows]


def to_task(instance: dict, repo_path: Path, workdir: Path) -> Task:
    """An instance as a benchmark task, its base commit checked out and parsed."""
    repo = repo_name(instance["repo"])
    base = instance["base_commit"]
    project = Project.parse(checkout(repo_path, base, workspace(workdir, repo, base)))
    gold, files, module_level = gold_units(project, parse_patch(instance["patch"]))
    issue = instance["problem_statement"].strip()
    title = issue.splitlines()[0] if issue else ""

    def tests(key: str) -> list[str]:
        value = instance.get(key) or []
        return json.loads(value) if isinstance(value, str) else list(value)

    return Task(
        id=instance["instance_id"],
        repo=repo,
        repo_path=str(repo_path),
        fix_commit="",
        base_commit=base,
        subject=title,
        body=issue[len(title) :].strip(),
        masked=mask_identifiers(issue, project_symbols(project)),
        gold=gold,
        gold_files=files,
        fix_tests=tests("FAIL_TO_PASS"),
        module_level_lines=module_level,
        leaky=names_gold(issue, gold),
        issue=issue,
        test_patch=instance.get("test_patch", ""),
        fail_to_pass=tests("FAIL_TO_PASS"),
        pass_to_pass=tests("PASS_TO_PASS"),
        version=str(instance.get("version", "")),
    )
