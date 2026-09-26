"""Agent A/B on SWE-bench: Claude Code edits a copy of the base commit on the
host, while the tests run in the instance's official image.

A run gets a sandbox: a container of the instance's image, with the test
patch applied, kept in sync with the agent's copy. The agent runs tests with
``./cb_run_tests [tests]`` (copies what it changed into the container, runs
the repository's test command there); in the ``tool`` condition the
code-behaved MCP server's ``suspects`` traces the failing tests in that same
container. The verdict is SWE-bench's own: the changed source files go into a
fresh container, the official evaluation script runs, and the run is resolved
when every FAIL_TO_PASS and PASS_TO_PASS test passes.

Usage from the agent's copy: ``python -m code_behaved.bench.swebench_agent
run-tests STATE [tests...]`` (what ``cb_run_tests`` calls).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ..store import STATE_DIR
from ..suspects import Execution
from ..tracing.records import outcomes_path
from . import agent
from .mine import is_test_path, workspace
from .swebench import LEGACY, _swebench, image, match_tests
from .tasks import Task

_DJANGO = re.compile(r"^(\w+) \(([\w.]+)\)$")


def _test_command(instance: dict) -> tuple[str, list[str]]:
    """The repository's test command, and the test files the patch touches."""
    from swebench.harness.constants import MAP_REPO_VERSION_TO_SPECS
    from swebench.harness.test_spec.python import get_test_directives

    cmd = MAP_REPO_VERSION_TO_SPECS[instance["repo"]][instance["version"]]["test_cmd"]
    cmd = cmd[-1] if isinstance(cmd, list) else cmd
    return cmd, get_test_directives(instance)


def native(test: str, repo: str) -> str:
    """An official test name as an argument of the repository's test command."""
    if repo == "django/django" and (m := _DJANGO.match(test)):
        method, dotted = m.groups()
        return f"{dotted}.{method}"
    return test


class Sandbox:
    """A container of the instance's image, test patch applied, fed with the
    files the agent changes in its copy."""

    def __init__(self, state: dict) -> None:
        self.state = state
        self.name = state["container"]
        self.copy = Path(state["copy"])
        self.pristine = Path(state["pristine"])
        self.synced: dict[str, int] = state.setdefault("synced", {})

    @classmethod
    def create(cls, task: Task, instance: dict, copy: Path, pristine: Path, name: str) -> Sandbox:
        img = image(task.id)
        if subprocess.run(["docker", "image", "inspect", img], capture_output=True).returncode:
            subprocess.run(["docker", "pull", "-q", img], check=True, capture_output=True)
        out = copy.parent / "cbout"
        out.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["docker", "run", "-d", "--name", name, "-v", f"{LEGACY}:/cb:ro",
             "-v", f"{out}:/cbout", "--entrypoint", "sleep", img, "infinity"],
            check=True, capture_output=True,
        )  # fmt: skip
        _own_output(name)  # what an interrupted earlier run left there
        subprocess.run(
            ["docker", "exec", "-i", name, "bash", "-c", "cd /testbed && git apply -"],
            input=task.test_patch.encode(), check=True, capture_output=True,
        )  # fmt: skip
        cmd, directives = _test_command(instance)
        state = {
            "container": name,
            "copy": str(copy),
            "pristine": str(pristine),
            "repo": instance["repo"],
            "test_cmd": cmd,
            "directives": directives,
            "out": str(out),
            "instance_id": task.id,
        }
        return cls(state)

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.state))

    @classmethod
    def load(cls, path: Path) -> Sandbox:
        return cls(json.loads(path.read_text()))

    def sync(self) -> list[str]:
        """Copy every file changed in the copy since the last sync."""
        copied = []
        for root, dirs, files in os.walk(self.copy):
            dirs[:] = [d for d in dirs if d not in (STATE_DIR, "__pycache__", ".git")]
            for name in files:
                path = Path(root, name)
                rel = path.relative_to(self.copy).as_posix()
                if rel == "cb_run_tests":
                    continue
                mtime = path.stat().st_mtime_ns
                if self.synced.get(rel) == mtime:
                    continue
                if rel not in self.synced:  # first sync: only what differs from the base
                    original = self.pristine / rel
                    same = original.exists() and original.read_bytes() == path.read_bytes()
                    self.synced[rel] = mtime
                    if same or is_test_path(rel):  # tests come from the test patch
                        continue
                self.synced[rel] = mtime
                subprocess.run(
                    ["docker", "cp", str(path), f"{self.name}:/testbed/{rel}"],
                    check=True, capture_output=True,
                )  # fmt: skip
                copied.append(rel)
        return copied

    def run(self, tests: list[str], *, traced: str | None = None, timeout: int = 1800):
        """Run the test command (on ``tests``, or on the patch's test files)."""
        args = [native(t, self.state["repo"]) for t in tests] or self.state["directives"]
        env = (
            f"CB_TRACE_ROOT=/testbed CB_TRACE_OUT=/cbout/{traced} "
            "PYTHONPATH=/cb${PYTHONPATH:+:$PYTHONPATH} "
            if traced
            else ""
        )
        script = (
            "source /opt/miniconda3/bin/activate testbed && cd /testbed && "
            f"{env}{self.state['test_cmd']} {' '.join(map(_quote, args))}"
        )
        try:
            done = subprocess.run(
                ["docker", "exec", self.name, "bash", "-c", script],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=timeout,
            )  # fmt: skip
            return done.returncode, done.stdout
        except subprocess.TimeoutExpired:
            return None, f"tests timed out after {timeout}s"
        finally:
            if traced:
                _own_output(self.name)

    def remove(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)


def _own_output(container: str) -> None:
    """Traces are written by the container's root: hand them to the user, who
    reads and removes them."""
    subprocess.run(
        ["docker", "exec", container, "chown", "-R", f"{os.getuid()}:{os.getgid()}", "/cbout"],
        capture_output=True,
    )  # fmt: skip


def _quote(arg: str) -> str:
    return "'" + arg.replace("'", "'\\''") + "'"


def container_runner(state_path: Path):
    """A suspects runner tracing the tests in the sandbox's container."""

    def run(repo: Path, tests: list[str]) -> Execution:
        box = Sandbox.load(state_path)
        box.sync()
        box.save(state_path)
        tag = f"suspects-{time.monotonic_ns()}"
        code, output = box.run(tests, traced=tag)
        out = Path(box.state["out"]) / tag
        log = out.with_suffix(".log")
        log.write_text(output)
        parts = sorted(out.glob("trace-*.jsonl"))
        if not parts:
            return Execution(None, {}, {}, code, log)
        merged = out.with_suffix(".jsonl")
        with merged.open("w") as fh:
            for i, part in enumerate(parts):
                lines = part.read_text().splitlines(keepends=True)
                fh.writelines(lines if i == 0 else lines[1:])
        shutil.rmtree(out, ignore_errors=True)
        workloads = {
            w for line in merged.read_text().splitlines()[1:] for w in json.loads(line)["workloads"]
        }
        make_test_spec, _ = _swebench()
        from swebench.harness.log_parsers import MAP_REPO_TO_PARSER

        rows = fetch_dataset_for_ids([box.state["instance_id"]], Path(box.state["workdir"]))
        statuses = MAP_REPO_TO_PARSER[box.state["repo"]](output, make_test_spec(rows[0]))
        outcomes: dict[str, str] = {}
        for test, status in statuses.items():
            for w in match_tests(test, workloads):
                if status in ("FAILED", "ERROR") or outcomes.get(w) == "failed":
                    outcomes[w] = "failed"
                else:
                    outcomes.setdefault(w, "passed")
        outcomes_path(merged).write_text(json.dumps(outcomes))
        return Execution(merged, outcomes, {}, code, log)

    return run


def fetch_dataset_for_ids(ids: list[str], workdir: Path) -> list[dict]:
    wanted = set(ids)
    for cached in sorted((workdir / "swebench").glob("*.json")):
        rows = [r for r in json.loads(cached.read_text()) if r["instance_id"] in wanted]
        if len(rows) == len(wanted):
            return rows
    raise FileNotFoundError(f"instances {sorted(wanted)} not in any imported dataset")


def grade(task: Task, instance: dict, copy: Path, pristine: Path, name: str) -> dict:
    """SWE-bench's verdict on the agent's changes: the changed source files in
    a fresh container, the official evaluation script, the official report."""
    from swebench.harness.grading import get_eval_tests_report, get_logs_eval, get_resolution_status

    make_test_spec, _ = _swebench()
    spec = make_test_spec(instance)
    changed = agent._changed_sources(pristine, copy)
    fresh = ["docker", "run", "-d", "--name", name, "--entrypoint", "sleep", image(task.id)]
    subprocess.run([*fresh, "infinity"], check=True, capture_output=True)
    try:
        for rel in changed:
            subprocess.run(["docker", "cp", str(copy / rel), f"{name}:/testbed/{rel}"], check=True)
        script = copy.parent / "eval.sh"
        script.write_text(spec.eval_script)
        subprocess.run(["docker", "cp", str(script), f"{name}:/eval.sh"], check=True)
        log = copy.parent / "grade.log"
        with log.open("w") as fh:  # one stream: set -x markers go to stderr, results to stdout
            subprocess.run(
                ["docker", "exec", name, "bash", "/eval.sh"],
                stdout=fh, stderr=subprocess.STDOUT, timeout=3600,
            )  # fmt: skip
        statuses, found = get_logs_eval(spec, str(log))
        if not found:
            return {"resolved": False, "grade": "no test output"}
        report = get_eval_tests_report(
            statuses, {"FAIL_TO_PASS": task.fail_to_pass, "PASS_TO_PASS": task.pass_to_pass}
        )
        status = get_resolution_status(report)
        return {"resolved": status == "RESOLVED_FULL", "grade": status}
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)


def regrade(task: Task, instance: dict, run_dir: Path, pristine: Path) -> dict:
    """Grade a finished run again from its saved patch: the changed files are
    rebuilt from the base commit and graded in a fresh container."""
    rebuilt = run_dir / "regrade" / "repo"
    shutil.rmtree(rebuilt.parent, ignore_errors=True)
    rebuilt.mkdir(parents=True)
    for rel, section in _patch_sections((run_dir / "fix.patch").read_text()):
        target = rebuilt / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if (pristine / rel).exists():
            shutil.copy2(pristine / rel, target)
        else:
            target.touch()
        subprocess.run(["patch", "-s", str(target)], input=section.encode(), check=True)
    name = f"cb-regrade-{task.id.replace('__', '-')}-{run_dir.name}"
    try:
        return grade(task, instance, rebuilt, pristine, name)
    finally:
        shutil.rmtree(rebuilt.parent, ignore_errors=True)


def _patch_sections(patch: str) -> list[tuple[str, str]]:
    """(path in the copy, section) of each file in a `diff -u` concatenation."""
    sections: list[tuple[str, str]] = []
    lines = patch.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.startswith("--- ")]
    for k, start in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(lines)
        header = lines[start + 1][4:].split("\t")[0].strip()
        rel = header.split("/repo/", 1)[1]
        sections.append((rel, "".join(lines[start:end])))
    return sections


def _prompt(task: Task) -> str:
    listed = "\n".join(f"  - {t}" for t in task.fail_to_pass)
    return (
        "Resolve this GitHub issue in the repository (current directory):\n\n"
        f"<issue>\n{task.issue}\n</issue>\n\n"
        f"These tests reproduce it and currently fail:\n{listed}\n\n"
        "Fix the source code so that they pass, without modifying any test. The project's "
        "environment is in a container: run tests with `./cb_run_tests [tests...]` (without "
        "arguments it runs the test files above; arguments go to the project's test command, "
        "e.g. the test names listed above). When they pass, stop and state the fix in one sentence."
    )


def run_one(task: Task, condition: str, rep: int, workdir: Path, out_dir: Path, *,
            model: str, budget: float, timeout: int) -> dict:  # fmt: skip
    """One agent run on a SWE-bench task; its result row (cached)."""
    run_dir = out_dir / task.id / f"{condition}-{rep}"
    done = run_dir / "result.json"
    if done.exists():
        return json.loads(done.read_text())
    if run_dir.exists():  # an interrupted run: root's traces go when its container starts
        shutil.rmtree(run_dir, ignore_errors=True)
    ws = workspace(workdir, task.repo, task.base_commit)
    copy = run_dir / "repo"
    ignore = shutil.ignore_patterns(
        "__pycache__", "pycache", "swebench", *(() if condition == "tool" else (STATE_DIR,))
    )
    shutil.copytree(ws, copy, symlinks=True, ignore=ignore)
    subprocess.run(["git", "apply", "-"], cwd=copy, input=task.test_patch.encode(), check=True)
    [instance] = fetch_dataset_for_ids([task.id], workdir)
    box = Sandbox.create(
        task, instance, copy, ws, f"cb-agent-{task.id.replace('__', '-')}-{condition}-{rep}"
    )
    box.state["workdir"] = str(workdir)
    state = run_dir / "sandbox.json"
    box.sync()
    box.save(state)
    helper = copy / "cb_run_tests"
    helper.write_text(
        f"#!/bin/sh\nexec {sys.executable} -m code_behaved.bench.swebench_agent run-tests "
        f'{state} "$@"\n'
    )
    helper.chmod(0o755)
    tools = ["Read", "Edit", "Write", "Glob", "Grep", "Bash(./cb_run_tests:*)"]
    mcp_config: dict = {"mcpServers": {}}
    extra: list[str] = []
    if condition == "tool":
        server = Path(sys.executable).with_name("code-behaved")
        mcp_config["mcpServers"]["code-behaved"] = {
            "type": "stdio",
            "command": str(server),
            "args": ["mcp", "--repo", str(copy), "--sandbox", str(state)],
        }
        tools += [
            f"mcp__code-behaved__{t}" for t in ("suspects", "callers", "callees", "tests_for")
        ]
        extra = ["--append-system-prompt", agent.GUIDANCE]
    (run_dir / "mcp.json").write_text(json.dumps(mcp_config))
    cmd = [
        "claude", "-p", _prompt(task),
        "--output-format", "stream-json", "--verbose",
        "--model", model, "--max-budget-usd", str(budget),
        "--permission-mode", "acceptEdits", "--allowedTools", *tools,
        "--mcp-config", str(run_dir / "mcp.json"), "--strict-mcp-config",
        "--setting-sources", "project", "--no-session-persistence", *extra,
    ]  # fmt: skip
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    started = time.monotonic()
    timed_out = False
    try:
        with (run_dir / "transcript.jsonl").open("w") as fh:
            try:
                subprocess.run(
                    cmd, cwd=copy, env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout
                )
            except subprocess.TimeoutExpired:
                timed_out = True
        row = {"task": task.id, "repo": task.repo, "condition": condition, "rep": rep}
        row.update(agent._transcript_stats(run_dir / "transcript.jsonl"))
        if row["refused"]:
            return {**row, "aborted": True}
        row["timed_out"] = timed_out
        row["wall_s"] = round(time.monotonic() - started, 1)
        row["changed"] = agent._changed_sources(ws, copy)
        row["touched_gold_file"] = bool(set(row["changed"]) & set(task.gold_files))
        row.update(grade(task, instance, copy, ws, f"{box.name}-grade"))
        agent._save_patch(ws, copy, row["changed"], run_dir / "fix.patch")
        done.write_text(json.dumps(row, indent=2))
        return row
    finally:
        box.remove()
        shutil.rmtree(copy, ignore_errors=True)


def _run_tests_main(argv: list[str]) -> int:
    state = Path(argv[0])
    box = Sandbox.load(state)
    copied = box.sync()
    box.save(state)
    if copied:
        print(f"synced into the test environment: {', '.join(copied)}")
    code, output = box.run(argv[1:])
    lines = output.splitlines()
    print("\n".join(lines[-300:]))
    return 0 if code == 0 else 1


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "run-tests":
        raise SystemExit(_run_tests_main(sys.argv[2:]))
    raise SystemExit(
        "usage: python -m code_behaved.bench.swebench_agent run-tests STATE [tests...]"
    )
