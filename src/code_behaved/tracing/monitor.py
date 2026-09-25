"""Runtime caller -> callee collector built on ``sys.monitoring`` (PEP 669).

Only ``PY_START`` is watched. Out-of-project code objects answer ``DISABLE``
on their first start, so after warm-up the interpreter stops calling us for
them. For in-project starts the caller is the nearest in-project frame, which
sees through library code (``heapq.nsmallest(key=f)``, framework callbacks) to
the project function that caused the call.

Synthetic code objects (lambdas, generator expressions) are neither callers
nor callees: their calls are attributed to whoever ran them, which is the
behaviour we want (a registry lambda called by ``dispatch`` belongs to
``dispatch``). Module and class bodies can call but are not recorded as callees.

STDLIB ONLY: imported inside the traced interpreter.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import CodeType

from ..parser.modules import is_excluded_dir
from .records import CallRecord, FramePoint, TraceHeader, write_trace

_CO_OPTIMIZED = 0x1  # set on function code, unset on module/class bodies
_NO_WORKLOAD = -1
_TOOL_IDS = (2, 3, 4)  # PROFILER_ID first, then the ids CPython leaves unassigned
_TOOL_NAME = "code-behaved"


class Collector:
    def __init__(self, repo_root: Path) -> None:
        self.repo_root = Path(repo_root).resolve()
        self._prefix = str(self.repo_root) + os.sep
        self._scope: dict[str, bool] = {}
        self._codes: dict[int, CodeType] = {}  # keeps ids stable while we hold them
        self._pairs: dict[tuple[int, int], list] = {}  # -> [count, {workload: count}]
        self._workloads: list[str] = []
        self._workload_ids: dict[str, int] = {}
        self._current = _NO_WORKLOAD
        self._tool: int | None = None

    # ---------------------------------------------------------------- control

    def set_workload(self, name: str | None) -> None:
        if name is None:
            self._current = _NO_WORKLOAD
            return
        known = self._workload_ids.get(name)
        if known is None:
            known = self._workload_ids[name] = len(self._workloads)
            self._workloads.append(name)
        self._current = known

    def start(self) -> None:
        if sys.version_info < (3, 12):  # noqa: UP036 -- runs in the *target* interpreter
            raise RuntimeError("code-behaved tracing needs Python >= 3.12 (sys.monitoring)")
        mon = sys.monitoring
        tool = next((t for t in _TOOL_IDS if mon.get_tool(t) is None), None)
        if tool is None:
            raise RuntimeError("no free sys.monitoring tool id (profiler/debugger already active)")
        mon.use_tool_id(tool, _TOOL_NAME)
        mon.register_callback(tool, mon.events.PY_START, self._on_start)
        mon.set_events(tool, mon.events.PY_START)
        # Code objects a previous collector disabled must report again.
        mon.restart_events()
        self._tool = tool

    def stop(self) -> None:
        if self._tool is None:
            return
        mon = sys.monitoring
        mon.set_events(self._tool, 0)
        mon.register_callback(self._tool, mon.events.PY_START, None)
        mon.free_tool_id(self._tool)
        self._tool = None

    def __enter__(self) -> Collector:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    # --------------------------------------------------------------- hot path

    def _in_scope(self, filename: str) -> bool:
        hit = self._scope.get(filename)
        if hit is None:
            hit = filename.startswith(self._prefix) and not any(
                is_excluded_dir(part) for part in Path(filename[len(self._prefix) :]).parts[:-1]
            )
            self._scope[filename] = hit
        return hit

    def _on_start(self, code: CodeType, instruction_offset: int):
        if (
            code.co_name[0] == "<"
            or not code.co_flags & _CO_OPTIMIZED
            or not self._in_scope(code.co_filename)
        ):
            return sys.monitoring.DISABLE
        # Frame 0 is this callback, frame 1 the function that just started.
        frame = sys._getframe(1).f_back
        while frame is not None:
            caller = frame.f_code
            name = caller.co_name
            if self._in_scope(caller.co_filename) and (name[0] != "<" or name == "<module>"):
                break
            frame = frame.f_back
        else:
            return None
        key = (id(caller), id(code))
        pair = self._pairs.get(key)
        if pair is None:
            self._codes[key[0]] = caller
            self._codes[key[1]] = code
            pair = self._pairs[key] = [0, {}]
        pair[0] += 1
        current = self._current
        if current != _NO_WORKLOAD:
            counts = pair[1]
            counts[current] = counts.get(current, 0) + 1
        return None

    # ----------------------------------------------------------------- output

    def records(self) -> list[CallRecord]:
        out = []
        for (caller_id, callee_id), (count, per_workload) in self._pairs.items():
            named = {self._workloads[w]: n for w, n in sorted(per_workload.items())}
            out.append(
                CallRecord(
                    caller=_point(self._codes[caller_id]),
                    callee=_point(self._codes[callee_id]),
                    count=count,
                    workloads=tuple(sorted(named)),
                    workload_counts=named,
                )
            )
        return out

    def write(self, path: Path) -> int:
        return write_trace(path, TraceHeader(repo_root=str(self.repo_root)), self.records())


def _point(code: CodeType) -> FramePoint:
    return FramePoint(path=code.co_filename, qualname=code.co_qualname, line=code.co_firstlineno)
