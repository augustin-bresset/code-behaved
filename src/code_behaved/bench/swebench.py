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
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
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


# ---------------------------------------------------------------- execution
#
# Tracing runs the instance's official evaluation script (swebench 3.0.17:
# apply the test patch, run the repository's test command on the test files,
# restore them) in its official image, with the legacy tracer switched on for
# the test command only. The log gives each test's official status, which is
# matched to the traced workloads; everything is ingested into the task's
# workspace index, and the FAIL_TO_PASS tests that fail make its reproduction.

LEGACY = Path(__file__).resolve().parents[1] / "tracing" / "legacy"
_START = ": '>>>>> Start Test Output'"
_FAILED = {"FAILED", "ERROR"}
_DJANGO = re.compile(r"^(\w+) \(([\w.]+)\)")


def _swebench():
    try:
        from swebench.harness.grading import get_logs_eval
        from swebench.harness.test_spec.test_spec import make_test_spec
    except ImportError as e:  # pragma: no cover - depends on the extra
        raise RuntimeError("tracing SWE-bench needs: pip install 'code-behaved[swebench]'") from e
    return make_test_spec, get_logs_eval


def traced_script(script: str, layers: tuple[str, ...] = ()) -> str:
    """The evaluation script with the tracer on for its test command only (not
    for the pip install or git steps around it), with the optional layers."""
    lines = script.splitlines()
    i = lines.index(_START)
    extra = f"CB_TRACE_LAYERS={','.join(layers)} " if layers else ""
    lines[i + 1] = (
        f"CB_TRACE_ROOT=/testbed CB_TRACE_OUT=/cbout {extra}"
        "PYTHONPATH=/cb${PYTHONPATH:+:$PYTHONPATH} " + lines[i + 1]
    )
    return "\n".join(lines) + "\n"


def match_tests(name: str, workloads: set[str]) -> set[str]:
    """Traced workloads (``path::Class::test``) an official test name denotes:
    pytest ids (parameters dropped), django's ``test (module.Class)``, or a
    bare function name (sympy)."""
    if "::" in name:
        base = name.split("[", 1)[0]
        if base in workloads:
            return {base}
        last = base.rpartition("::")[2]
        path = base.split("::", 1)[0]
        return {w for w in workloads if w.startswith(path) and w.endswith(f"::{last}")}
    if m := _DJANGO.match(name):
        method, dotted = m.groups()
        module, _, cls = dotted.rpartition(".")
        path = module.replace(".", "/")
        return {w for w in workloads if w.endswith(f"{path}.py::{cls}::{method}")}
    return {w for w in workloads if w.endswith(f"::{name}")}


def traced_with(status: dict, layers: tuple[str, ...]) -> bool:
    """Whether a workspace's status says it was traced with at least these layers."""
    return bool(status.get("traced")) and set(layers) <= set(status.get("layers", ()))


def trace_all(
    tasks: list[Task],
    workdir: Path,
    *,
    jobs: int = 2,
    timeout: int = 3600,
    remove_images: bool = False,
    layers: tuple[str, ...] = (),
    retrace: bool = False,
    echo=print,
) -> list[dict]:
    """Trace every task in its image, ``jobs`` containers at a time (cached:
    a workspace traced with these layers is skipped unless ``retrace``, so an
    interrupted run picks up where it stopped)."""
    from .run import read_status

    rows = {r["instance_id"]: r for r in fetch_dataset_for(tasks, workdir)}
    todo = [
        t
        for t in tasks
        if retrace
        or not traced_with(read_status(workspace(workdir, t.repo, t.base_commit)), layers)
    ]
    statuses: dict[str, dict] = {}

    def one(task: Task) -> dict:
        img = image(task.id)
        present = not subprocess.run(
            ["docker", "image", "inspect", img], capture_output=True
        ).returncode
        try:
            return trace_instance(task, rows[task.id], workdir, timeout=timeout, layers=layers)
        finally:
            if remove_images and not present:  # images already there stay (other campaigns)
                subprocess.run(["docker", "rmi", img], capture_output=True)

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for task, status in zip(todo, pool.map(one, todo), strict=True):
            statuses[task.id] = status
            detail = (
                f"{status['traces']} tests traced, FAIL_TO_PASS failing "
                f"{status['f2p_failing']}/{status['f2p']}"
                if status["traced"]
                else f"not traced (docker exit {status['docker_exit']})"
            )
            echo(f"[{len(statuses)}/{len(todo)}] {task.id}: {detail} ({status['seconds']}s)")
    return list(statuses.values())


def fetch_dataset_for(tasks: list[Task], workdir: Path) -> list[dict]:
    """The dataset the tasks came from (the cached one holding their ids)."""
    ids = {t.id for t in tasks}
    for cached in sorted((workdir / "swebench").glob("*.json")):
        rows = json.loads(cached.read_text())
        if ids <= {r["instance_id"] for r in rows}:
            return rows
    raise FileNotFoundError("import the tasks with `code-behaved-bench swebench` first")


def trace_instance(
    task: Task,
    instance: dict,
    workdir: Path,
    *,
    timeout: int = 3600,
    layers: tuple[str, ...] = (),
) -> dict:
    """Run and trace one instance's tests in its image; ingest into its workspace."""
    from ..graph import build
    from ..store import STATE_DIR
    from ..tracing.layers import layer_path, merge_layers
    from ..tracing.records import failures_path, outcomes_path
    from .failing import REPRO, _nodes_per_test

    make_test_spec, get_logs_eval = _swebench()
    ws = workspace(workdir, task.repo, task.base_commit)
    run_dir = ws / STATE_DIR / "swebench"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    (run_dir / "cbout").mkdir(parents=True)
    spec = make_test_spec(instance)
    script = traced_script(spec.eval_script, layers)
    script += f"chown -R {os.getuid()}:{os.getgid()} /cbout\n"
    (run_dir / "eval.sh").write_text(script)
    name = f"cb-{task.id.replace('__', '-')}-{os.getpid()}"
    img = image(task.id)
    if subprocess.run(["docker", "image", "inspect", img], capture_output=True).returncode:
        subprocess.run(["docker", "pull", "-q", img], check=True, capture_output=True)
    started = time.monotonic()
    log = run_dir / "run.log"
    with log.open("w") as fh:
        try:
            code = subprocess.run(
                ["docker", "run", "--rm", "--name", name,
                 "-v", f"{LEGACY}:/cb:ro", "-v", f"{run_dir / 'cbout'}:/cbout",
                 "-v", f"{run_dir / 'eval.sh'}:/eval.sh:ro",
                 "--entrypoint", "bash", img, "/eval.sh"],
                stdout=fh, stderr=subprocess.STDOUT, timeout=timeout,
            ).returncode  # fmt: skip
        except subprocess.TimeoutExpired:
            subprocess.run(["docker", "kill", name], capture_output=True)
            code = None
    status: dict = {"base": task.base_commit, "docker_exit": code, "traced": False}
    official, found = get_logs_eval(spec, str(log))
    traces = sorted((run_dir / "cbout").glob("trace-*.jsonl"))
    if found and traces:
        merged = run_dir / "trace.jsonl"
        with merged.open("w") as out:
            for i, part in enumerate(traces):
                lines = part.read_text().splitlines(keepends=True)
                out.writelines(lines if i == 0 else lines[1:])  # one header
        stacks: dict[str, list] = {}
        for part in traces:  # the legacy tracer keeps them when it runs settrace
            if failures_path(part).exists():
                stacks.update(json.loads(failures_path(part).read_text()))
        failures_path(merged).write_text(json.dumps(stacks))
        merged_layers = merge_layers(traces, merged)
        workloads = {
            w for line in merged.read_text().splitlines()[1:] for w in json.loads(line)["workloads"]
        }
        outcomes: dict[str, str] = {}
        for test, result in official.items():
            for w in match_tests(test, workloads):
                if result in _FAILED or outcomes.get(w) == "failed":
                    outcomes[w] = "failed"
                else:
                    outcomes.setdefault(w, "passed")
        outcomes_path(merged).write_text(json.dumps(outcomes))
        build.index(ws)
        report = build.ingest(ws, merged)
        f2p = set().union(*(match_tests(t, workloads) for t in task.fail_to_pass))
        failing = sorted(w for w in f2p if outcomes.get(w) == "failed")
        nodes, node_stacks = _nodes_per_test(ws, merged)
        repro = {
            "exit": code,
            "tests": {w: {"outcome": "failed", "nodes": sorted(nodes.get(w, ())),
                          "stack": node_stacks.get(w, [])}
                      for w in failing},
        }  # fmt: skip
        (ws / STATE_DIR / REPRO).write_text(json.dumps(repro))
        status.update(
            traced=True,
            traces=report.traces,
            edges=report.edges,
            dynamic_only=len(report.dynamic_only),
            official_tests=len(official),
            f2p=len(task.fail_to_pass),
            f2p_matched=len(f2p),
            f2p_failing=len(failing),
            layers=merged_layers,
            stacks=sum(bool(node_stacks.get(w)) for w in failing),
        )
        for part in traces:
            for path in (part, failures_path(part), *(layer_path(part, x) for x in merged_layers)):
                path.unlink(missing_ok=True)
        merged.unlink()
    status["seconds"] = round(time.monotonic() - started, 1)
    (ws / STATE_DIR / "bench-status.json").write_text(json.dumps(status, indent=2))
    return status
