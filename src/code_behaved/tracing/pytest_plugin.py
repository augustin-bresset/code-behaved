"""pytest plugin: one workload per test (setup + call + teardown).

Load with ``-p code_behaved.tracing.pytest_plugin``; it stays inert unless
``CODE_BEHAVED_ROOT`` is set. ``CODE_BEHAVED_OUT`` names the trace file
(default ``<root>/.code-behaved/trace.jsonl``). Test outcomes go next to it,
in ``<trace>.outcomes.json`` (a separate file keeps the trace in the cgr format).
``CODE_BEHAVED_LAYERS`` (comma-separated, see ``layers.py``) adds layers;
``CODE_BEHAVED_CONTEXT_DEPTH`` sets the functions per calling context.

STDLIB ONLY (besides pytest itself).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from .layers import CONTEXT_DEPTH
from .monitor import Collector
from .records import failures_path, outcomes_path

_collector: Collector | None = None
_outcomes: dict[str, str] = {}
_failures: dict[str, list[list]] = {}


def pytest_configure(config: pytest.Config) -> None:
    global _collector
    root = os.environ.get("CODE_BEHAVED_ROOT")
    if not root or _collector is not None:
        return
    layers = tuple(x for x in os.environ.get("CODE_BEHAVED_LAYERS", "").split(",") if x)
    depth = int(os.environ.get("CODE_BEHAVED_CONTEXT_DEPTH") or CONTEXT_DEPTH)
    _collector = Collector(Path(root), layers, depth)
    _collector.start()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item | None):
    if _collector is None:
        yield
        return
    _collector.set_workload(item.nodeid)
    try:
        yield
    finally:
        _collector.set_workload(None)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    """Keep the call stack of the first exception a test raises (its traceback)."""
    excinfo = call.excinfo
    if (
        _collector is not None
        and excinfo is not None
        and not excinfo.errisinstance(pytest.skip.Exception)
        and item.nodeid not in _failures
    ):
        frames, tb = [], excinfo.tb
        while tb is not None:
            code = tb.tb_frame.f_code
            frames.append([code.co_filename, code.co_qualname, tb.tb_lineno])
            tb = tb.tb_next
        _failures[item.nodeid] = frames
    yield


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    """failed if any phase failed, else skipped if skipped, else passed."""
    if _collector is None:
        return
    if report.failed:
        _outcomes[report.nodeid] = "failed"
    elif report.skipped:
        _outcomes.setdefault(report.nodeid, "skipped")
    elif report.when == "call":
        _outcomes.setdefault(report.nodeid, "passed")


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if _collector is None:
        return
    _collector.stop()
    default = _collector.repo_root / ".code-behaved" / "trace.jsonl"
    out = Path(os.environ.get("CODE_BEHAVED_OUT") or default)
    out.parent.mkdir(parents=True, exist_ok=True)
    _collector.write(out)
    outcomes_path(out).write_text(json.dumps(_outcomes, indent=0, sort_keys=True))
    failures_path(out).write_text(json.dumps(_failures))


def pytest_unconfigure(config: pytest.Config) -> None:
    global _collector
    if _collector is not None:
        _collector.stop()
        _collector = None
