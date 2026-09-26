"""Downstream evaluation: does Claude Code fix bugs better with code-behaved?

Each run gets a fresh copy of a task's base commit with the fix's test files
laid over it (so the bug's tests fail), and runs ``claude -p`` in it: fix the
bug, keep the tests. Two conditions, identical but for the tool:

- ``baseline``: Claude Code with file tools and the project's interpreter;
- ``tool``: the same plus the code-behaved MCP server, and one line of
  guidance (the skill): when a test fails, call ``suspects`` first.

Afterwards the fix's test files are laid over again (an edited test does not
count) and the fix's test files are run: resolved means they all pass. Cost,
tokens, turns, duration and tool calls come from Claude Code's stream-json.
"""

from __future__ import annotations

import filecmp
import json
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..store import STATE_DIR
from .failing import read_repro
from .mine import changed_files, is_test_path, workspace
from .tasks import Task

CONDITIONS = ("baseline", "tool")
GUIDANCE = (
    "When a test fails, call the code-behaved `suspects` tool with the failing test ids "
    "(and the bug report as description) before exploring the code, then read the top suspects."
)
_NOISE = re.compile(r"\s*(\[CLAUDE\]|\(#\d+\)|closes #\d+)", re.IGNORECASE)
_CONVENTIONAL = re.compile(r"^\w+(\(([^)]*)\))?!?:\s*")


def report_text(task: Task) -> str:
    """The bug report the agent gets: the fix's subject, as an issue title."""
    subject = _NOISE.sub("", task.subject).strip()
    m = _CONVENTIONAL.match(subject)
    area = m.group(2) if m and m.group(2) else None
    title = _CONVENTIONAL.sub("", subject)
    return f"{title} (area: {area})" if area else title


def failing_tests(ws: Path) -> list[str]:
    repro = read_repro(ws) or {}
    return sorted(t for t, r in repro.get("tests", {}).items() if r["outcome"] == "failed")


def select(
    tasks: list[Task], workdir: Path, n: int, seed: int = 0, max_gold: int = 3
) -> list[Task]:
    """``n`` tasks a failing test reproduces, with a small fix (<= max_gold units)."""
    eligible = [
        t
        for t in tasks
        if len(t.gold) <= max_gold and failing_tests(workspace(workdir, t.repo, t.base_commit))
    ]
    return random.Random(seed).sample(eligible, min(n, len(eligible)))


def _overlay_fix_tests(task: Task, repo_dir: Path) -> list[str]:
    paths = [
        c.new_path
        for c in changed_files(Path(task.repo_path), task.base_commit, task.fix_commit)
        if c.new_path and is_test_path(c.new_path)
    ]
    for path in paths:
        data = subprocess.run(
            ["git", "-C", task.repo_path, "show", f"{task.fix_commit}:{path}"],
            capture_output=True,
            check=True,
        ).stdout
        (repo_dir / path).parent.mkdir(parents=True, exist_ok=True)
        (repo_dir / path).write_bytes(data)
    return paths


def _prompt(task: Task, tests: list[str], python: str) -> str:
    listed = "\n".join(f"  - {t}" for t in tests)
    return (
        f"A bug has been reported in this repository:\n\n    {report_text(task)}\n\n"
        f"These tests reproduce it and currently fail:\n{listed}\n\n"
        "Fix the bug in the source code so that they pass, without modifying any test. "
        f"Run tests with: {python} -m pytest <test ids> -q -p no:cacheprovider\n"
        "When they pass, stop and state the fix in one sentence."
    )


def run_one(
    task: Task,
    condition: str,
    rep: int,
    workdir: Path,
    out_dir: Path,
    *,
    python: str,
    model: str,
    budget: float,
    timeout: int,
) -> dict:
    """One agent run; returns its result row (cached in the run directory)."""
    run_dir = out_dir / task.id.replace("@", "_") / f"{condition}-{rep}"
    done = run_dir / "result.json"
    if done.exists():
        return json.loads(done.read_text())
    if run_dir.exists():
        shutil.rmtree(run_dir)
    ws = workspace(workdir, task.repo, task.base_commit)
    repo_dir = run_dir / "repo"
    ignore = shutil.ignore_patterns(
        "__pycache__", "pycache", *(() if condition == "tool" else (STATE_DIR,))
    )
    shutil.copytree(ws, repo_dir, symlinks=True, ignore=ignore)
    test_files = _overlay_fix_tests(task, repo_dir)
    tests = failing_tests(ws)

    tools = ["Read", "Edit", "Write", "Glob", "Grep", f"Bash({python}:*)"]
    mcp_config = {"mcpServers": {}}
    extra: list[str] = []
    if condition == "tool":
        server = Path(sys.executable).with_name("code-behaved")
        mcp_config["mcpServers"]["code-behaved"] = {
            "type": "stdio",
            "command": str(server),
            "args": ["mcp", "--repo", str(repo_dir), "--python", python],
        }
        tools += [
            f"mcp__code-behaved__{t}" for t in ("suspects", "callers", "callees", "tests_for")
        ]
        extra = ["--append-system-prompt", GUIDANCE]
    (run_dir / "mcp.json").write_text(json.dumps(mcp_config))
    cmd = [
        "claude", "-p", _prompt(task, tests, python),
        "--output-format", "stream-json", "--verbose",
        "--model", model,
        "--max-budget-usd", str(budget),
        "--permission-mode", "acceptEdits",
        "--allowedTools", *tools,
        "--mcp-config", str(run_dir / "mcp.json"), "--strict-mcp-config",
        "--setting-sources", "project",
        "--no-session-persistence",
        *extra,
    ]  # fmt: skip
    # An independent session: nothing inherited from a Claude Code running us.
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    started = time.monotonic()
    timed_out = False
    with (run_dir / "transcript.jsonl").open("w") as fh:
        try:
            subprocess.run(
                cmd, cwd=repo_dir, env=env, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout
            )
        except subprocess.TimeoutExpired:
            timed_out = True
    wall = time.monotonic() - started

    row = {"task": task.id, "repo": task.repo, "condition": condition, "rep": rep}
    row.update(_transcript_stats(run_dir / "transcript.jsonl"))
    if row["refused"]:  # the API refused to work: not a result, retry later
        shutil.rmtree(repo_dir)
        return {**row, "aborted": True}
    row["timed_out"] = timed_out
    row["wall_s"] = round(wall, 1)
    row["changed"] = _changed_sources(ws, repo_dir)
    row["touched_gold_file"] = bool(set(row["changed"]) & set(task.gold_files))
    _overlay_fix_tests(task, repo_dir)  # an edited test does not count
    check = subprocess.run(
        [python, "-m", "pytest", *test_files, "-q", "-p", "no:cacheprovider"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        timeout=900,
    )
    row["resolved"] = check.returncode == 0
    (run_dir / "check.log").write_text(check.stdout[-20000:])
    _save_patch(ws, repo_dir, row["changed"], run_dir / "fix.patch")
    shutil.rmtree(repo_dir)  # the patch and the transcript are what we keep
    done.write_text(json.dumps(row, indent=2))
    return row


def _transcript_stats(path: Path) -> dict:
    tools: dict[str, int] = {}
    stats: dict = {
        "tools": tools,
        "cost_usd": None,
        "turns": None,
        "error": None,
        "refused": False,  # usage limit or API error before any work
        "resets_at": None,
    }
    for line in path.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "rate_limit_event":
            info = event.get("rate_limit_info", {})
            if info.get("status") == "rejected":
                stats["refused"] = True
                stats["resets_at"] = info.get("resetsAt")
        elif event.get("type") == "assistant":
            for item in event.get("message", {}).get("content", []):
                if item.get("type") == "tool_use":
                    tools[item["name"]] = tools.get(item["name"], 0) + 1
        elif event.get("type") == "result":
            usage = event.get("usage", {})
            stats.update(
                cost_usd=event.get("total_cost_usd"),
                turns=event.get("num_turns"),
                duration_s=round(event.get("duration_ms", 0) / 1000, 1),
                input_tokens=usage.get("input_tokens", 0),
                output_tokens=usage.get("output_tokens", 0),
                cache_read_tokens=usage.get("cache_read_input_tokens", 0),
                cache_write_tokens=usage.get("cache_creation_input_tokens", 0),
                error=event.get("subtype") if event.get("is_error") else None,
            )
            if event.get("terminal_reason") == "api_error" and not tools:
                stats["refused"] = True
    stats["tool_calls"] = sum(tools.values())
    stats["mcp_calls"] = sum(n for name, n in tools.items() if name.startswith("mcp__"))
    return stats


def _changed_sources(base: Path, copy: Path) -> list[str]:
    changed = []
    for path in copy.rglob("*.py"):
        rel = path.relative_to(copy).as_posix()
        if rel.startswith(STATE_DIR) or "__pycache__" in rel or is_test_path(rel):
            continue
        original = base / rel
        if not original.exists() or not filecmp.cmp(original, path, shallow=False):
            changed.append(rel)
    return sorted(changed)


def _save_patch(base: Path, copy: Path, changed: list[str], out: Path) -> None:
    diffs = []
    for rel in changed:
        original = base / rel
        result = subprocess.run(
            ["diff", "-u", str(original) if original.exists() else "/dev/null", str(copy / rel)],
            capture_output=True,
            text=True,
        )
        diffs.append(result.stdout)
    out.write_text("".join(diffs))


def localization(transcript: Path, repo_dir: Path, gold_files: list[str]) -> dict:
    """How long the agent took to reach the code the real fix changed: tool
    calls (and tokens processed) before it first read, then first edited, a
    gold file. None when it never did."""
    gold = {str(repo_dir / f) for f in gold_files}
    calls = tokens = 0
    first: dict[str, tuple[int, int] | None] = {"read": None, "edit": None}
    for line in transcript.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") != "assistant":
            continue
        message = event.get("message", {})
        usage = message.get("usage") or {}
        tokens += sum(
            usage.get(k) or 0
            for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                      "cache_creation_input_tokens")
        )  # fmt: skip
        for item in message.get("content", []):
            if item.get("type") != "tool_use":
                continue
            calls += 1
            path = str((item.get("input") or {}).get("file_path", ""))
            if path in gold:
                if first["read"] is None and item["name"] in ("Read", "Edit", "Write"):
                    first["read"] = (calls, tokens)
                if first["edit"] is None and item["name"] in ("Edit", "Write"):
                    first["edit"] = (calls, tokens)
    return {
        "calls_to_gold_read": first["read"] and first["read"][0],
        "tokens_to_gold_read": first["read"] and first["read"][1],
        "calls_to_gold_edit": first["edit"] and first["edit"][0],
        "tokens_to_gold_edit": first["edit"] and first["edit"][1],
    }


def with_localization(rows: list[dict], tasks: list[Task], out_dir: Path) -> list[dict]:
    """Rows extended with localization() from their saved transcripts."""
    gold = {t.id: t.gold_files for t in tasks}
    for row in rows:
        run_dir = out_dir / row["task"].replace("@", "_") / f"{row['condition']}-{row['rep']}"
        row.update(localization(run_dir / "transcript.jsonl", run_dir / "repo", gold[row["task"]]))
    return rows


# ---------------------------------------------------------------- campaign


def run_all(
    tasks: list[Task],
    workdir: Path,
    out_dir: Path,
    *,
    python: str,
    conditions: tuple[str, ...] = CONDITIONS,
    reps: int = 1,
    model: str = "sonnet",
    budget: float = 2.0,
    timeout: int = 1200,
    jobs: int = 2,
    echo=print,
    run: Callable[[Task, str, int], dict] | None = None,
) -> list[dict]:
    """Every (task, condition, repetition), ``jobs`` agents at a time; ``run``
    replaces run_one (SWE-bench runs its tests in containers)."""
    runs = [(t, c, r) for t in tasks for r in range(reps) for c in conditions]
    rows: list[dict] = []
    # Set when the API refuses (usage limit): runs not started yet are
    # skipped, so a rerun of the same command resumes where this one stopped.
    stop = threading.Event()

    def one(args: tuple[Task, str, int]) -> dict:
        if stop.is_set():
            return {"skipped": True}
        task, condition, rep = args
        row = (
            run(task, condition, rep)
            if run
            else run_one(
                task, condition, rep, workdir, out_dir,
                python=python, model=model, budget=budget, timeout=timeout,
            )
        )  # fmt: skip
        if row.get("aborted") and not stop.is_set():
            stop.set()
            resets = row.get("resets_at")
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(resets)) if resets else "?"
            echo(f"refused by the API (usage limit, resets {when}): stopping; "
                 "rerun the same command to resume")  # fmt: skip
        return row

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for row in pool.map(one, runs):
            if row.get("skipped") or row.get("aborted"):
                continue
            rows.append(row)
            echo(
                f"[{len(rows)}/{len(runs)}] {row['task']} {row['condition']}#{row['rep']}: "
                f"{'resolved' if row['resolved'] else 'NOT resolved'}, "
                f"${row['cost_usd'] or 0:.2f}, {row['turns']} turns, {row['wall_s']}s, "
                f"{row['mcp_calls']} code-behaved calls"
            )
    return sorted(rows, key=lambda r: (r["task"], r["condition"], r["rep"]))


def summary(rows: list[dict]) -> str:
    """Per condition means, and tool minus baseline paired by task."""
    from .metrics import bootstrap

    def tokens(r: dict) -> int:
        keys = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
        return sum(r.get(k) or 0 for k in keys)

    lines = ["| condition | runs | resolved | cost $ | tokens | turns | wall s | tool calls |"]
    lines.append("|---|---|---|---|---|---|---|---|")
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["condition"], []).append(r)
    for condition, group in by.items():
        n = len(group)
        lines.append(
            f"| {condition} | {n} | {sum(r['resolved'] for r in group) / n:.0%} "
            f"| {sum(r['cost_usd'] or 0 for r in group) / n:.2f} "
            f"| {sum(tokens(r) for r in group) / n:,.0f} "
            f"| {sum(r['turns'] or 0 for r in group) / n:.1f} "
            f"| {sum(r['wall_s'] for r in group) / n:.0f} "
            f"| {sum(r['tool_calls'] for r in group) / n:.1f} |"
        )
    tool_runs = by.get("tool", [])
    if tool_runs:
        used = sum(r["mcp_calls"] > 0 for r in tool_runs)
        lines += ["", f"code-behaved used in {used}/{len(tool_runs)} tool runs."]
    per_task: dict[str, dict[str, list[dict]]] = {}
    for r in rows:
        per_task.setdefault(r["task"], {}).setdefault(r["condition"], []).append(r)
    paired = [v for v in per_task.values() if "tool" in v and "baseline" in v]
    if paired:
        lines += ["", f"Tool minus baseline, paired over {len(paired)} tasks (mean [95% CI]):", ""]
        metrics = {
            "resolved": lambda r: float(r["resolved"]),
            "cost $": lambda r: r["cost_usd"] or 0.0,
            "tokens": tokens,
            "turns": lambda r: r["turns"] or 0,
            "wall s": lambda r: r["wall_s"],
        }
        if all("calls_to_gold_read" in r for r in rows):
            # Runs that never reach the gold count as their full length.
            metrics["calls to gold read"] = lambda r: r["calls_to_gold_read"] or r["tool_calls"]
            metrics["calls to gold edit"] = lambda r: r["calls_to_gold_edit"] or r["tool_calls"]
            metrics["tokens to gold edit"] = lambda r: r["tokens_to_gold_edit"] or tokens(r)
        for name, get in metrics.items():
            deltas = [
                sum(map(get, v["tool"])) / len(v["tool"])
                - sum(map(get, v["baseline"])) / len(v["baseline"])
                for v in paired
            ]
            mean, low, high = bootstrap(deltas)
            lines.append(f"- {name}: {mean:+,.3f} [{low:+,.3f}, {high:+,.3f}]")
    return "\n".join(lines) + "\n"
