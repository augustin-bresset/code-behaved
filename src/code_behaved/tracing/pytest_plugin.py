"""pytest plugin: one workload per test (setup + call + teardown).

Load with ``-p code_behaved.tracing.pytest_plugin``; it stays inert unless
``CODE_BEHAVED_ROOT`` is set. ``CODE_BEHAVED_OUT`` names the trace file
(default ``<root>/.code-behaved/trace.jsonl``). Test outcomes go next to it,
in ``<trace>.outcomes.json`` (a separate file keeps the trace in the cgr format).

STDLIB ONLY (besides pytest itself).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from .monitor import Collector
from .records import outcomes_path

_collector: Collector | None = None
_outcomes: dict[str, str] = {}


def pytest_configure(config: pytest.Config) -> None:
    global _collector
    root = os.environ.get("CODE_BEHAVED_ROOT")
    if not root or _collector is not None:
        return
    _collector = Collector(Path(root))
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


def pytest_unconfigure(config: pytest.Config) -> None:
    global _collector
    if _collector is not None:
        _collector.stop()
        _collector = None
