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

Optional layers (``layers.py``) record more per test. Their local events
(lines, branches, returns) are switched on for in-project code objects only,
when those first start; a line or branch reports once per test (``DISABLE``,
then ``restart_events`` when the next test begins).

STDLIB ONLY: imported inside the traced interpreter.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import CodeType

from ..parser.modules import is_excluded_dir
from .layers import (
    CONTEXT_DEPTH,
    HANDLED,
    LAYERS,
    RAISED,
    UNWOUND,
    CodeTable,
    Context,
    Exceptions,
    Lines,
    Order,
    Values,
    write_layers,
)
from .records import CallRecord, FramePoint, TraceHeader, write_trace

_CO_OPTIMIZED = 0x1  # set on function code, unset on module/class bodies
_NO_WORKLOAD = -1
_TOOL_IDS = (2, 3, 4)  # PROFILER_ID first, then the ids CPython leaves unassigned
_TOOL_NAME = "code-behaved"


class Collector:
    def __init__(
        self,
        repo_root: Path,
        layers: tuple[str, ...] | frozenset[str] = (),
        context_depth: int = CONTEXT_DEPTH,
    ) -> None:
        unknown = set(layers) - set(LAYERS)
        if unknown:
            raise ValueError(f"unknown trace layers {sorted(unknown)} (known: {LAYERS})")
        self.repo_root = Path(repo_root).resolve()
        self._prefix = str(self.repo_root) + os.sep
        self._scope: dict[str, bool] = {}
        self._codes: dict[int, CodeType] = {}  # keeps ids stable while we hold them
        self._pairs: dict[tuple[int, int], list] = {}  # -> [count, {workload: count}]
        self._workloads: list[str] = []
        self._workload_ids: dict[str, int] = {}
        self._current = _NO_WORKLOAD
        self._tool: int | None = None
        self._table = CodeTable()
        self._lines = Lines() if "lines" in layers else None
        self._exceptions = Exceptions() if "exceptions" in layers else None
        self._values = Values() if "values" in layers else None
        self._context = Context(context_depth) if "context" in layers else None
        self._order = Order() if "order" in layers else None
        self._local = 0  # local events for in-project code, set in start()
        self._callbacks: tuple[int, ...] = ()
        self._enabled: dict[int, CodeType] = {}

    @property
    def layers(self) -> dict:
        found = {
            "lines": self._lines,
            "exceptions": self._exceptions,
            "values": self._values,
            "context": self._context,
            "order": self._order,
        }
        return {name: layer for name, layer in found.items() if layer is not None}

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
        if self._lines is not None and self._tool is not None:
            sys.monitoring.restart_events()  # lines and branches report again for this test

    def start(self) -> None:
        if sys.version_info < (3, 12):  # noqa: UP036 -- runs in the *target* interpreter
            raise RuntimeError("code-behaved tracing needs Python >= 3.12 (sys.monitoring)")
        mon = sys.monitoring
        tool = next((t for t in _TOOL_IDS if mon.get_tool(t) is None), None)
        if tool is None:
            raise RuntimeError("no free sys.monitoring tool id (profiler/debugger already active)")
        mon.use_tool_id(tool, _TOOL_NAME)
        ev = mon.events
        callbacks = {ev.PY_START: self._on_start}
        local = 0
        if self._lines is not None:
            callbacks[ev.LINE] = self._on_line
            local |= ev.LINE
            if hasattr(ev, "BRANCH_LEFT"):  # 3.14: one event per way, each disabled alone
                callbacks[ev.BRANCH_LEFT] = callbacks[ev.BRANCH_RIGHT] = self._on_branch_way
                local |= ev.BRANCH_LEFT | ev.BRANCH_RIGHT
            else:
                callbacks[ev.BRANCH] = self._on_branch
                local |= ev.BRANCH
        if self._values is not None or self._context is not None:
            callbacks[ev.PY_RETURN] = self._on_return
            local |= ev.PY_RETURN
        if self._exceptions is not None or self._context is not None:
            callbacks[ev.PY_UNWIND] = self._on_unwind
        if self._exceptions is not None:
            callbacks[ev.RAISE] = self._on_raise
            callbacks[ev.EXCEPTION_HANDLED] = self._on_handled
        for event, callback in callbacks.items():
            mon.register_callback(tool, event, callback)
        global_events = 0
        for event in callbacks:
            if not event & local:
                global_events |= event
        mon.set_events(tool, global_events)
        self._local = local
        self._callbacks = tuple(callbacks)
        # Code objects a previous collector disabled must report again.
        mon.restart_events()
        self._tool = tool

    def stop(self) -> None:
        if self._tool is None:
            return
        mon = sys.monitoring
        mon.set_events(self._tool, 0)
        for code in self._enabled.values():
            mon.set_local_events(self._tool, code, 0)
        self._enabled.clear()
        for event in self._callbacks:
            mon.register_callback(self._tool, event, None)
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

    def _in_function(self, code: CodeType) -> bool:
        return (
            code.co_name[0] != "<"
            and bool(code.co_flags & _CO_OPTIMIZED)
            and self._in_scope(code.co_filename)
        )

    def _on_start(self, code: CodeType, instruction_offset: int):
        if not self._in_function(code):
            return sys.monitoring.DISABLE
        # Frame 0 is this callback, frame 1 the function that just started.
        started = sys._getframe(1)
        frame = started.f_back
        while frame is not None:
            name = frame.f_code.co_name
            if self._in_scope(frame.f_code.co_filename) and (name[0] != "<" or name == "<module>"):
                break
            frame = frame.f_back
        if self._local and id(code) not in self._enabled:
            self._enabled[id(code)] = code
            sys.monitoring.set_local_events(self._tool, code, self._local)
        if self._context is not None:
            self._context.start(self._current, started, code, frame, self._table)
        if self._order is not None and self._current != _NO_WORKLOAD:
            self._order.start(self._current, self._table(code))
        if frame is None:
            return None
        caller = frame.f_code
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

    def _on_line(self, code: CodeType, line: int):
        if self._current == _NO_WORKLOAD:
            return None
        self._lines.line(self._current, self._table(code), line)
        return sys.monitoring.DISABLE

    def _on_branch(self, code: CodeType, offset: int, destination: int):
        if self._current == _NO_WORKLOAD:
            return None
        ways = self._lines.branch(self._current, self._table(code), offset, destination)
        return sys.monitoring.DISABLE if ways >= 2 else None

    def _on_branch_way(self, code: CodeType, offset: int, destination: int):
        if self._current == _NO_WORKLOAD:
            return None
        self._lines.branch(self._current, self._table(code), offset, destination)
        return sys.monitoring.DISABLE

    def _on_return(self, code: CodeType, offset: int, value: object):
        if self._context is not None:
            self._context.end(sys._getframe(1))
        if self._values is not None and self._current != _NO_WORKLOAD:
            self._values.add(self._current, self._table(code), value)
        return None

    def _on_unwind(self, code: CodeType, offset: int, exc: BaseException):
        if not self._in_function(code):
            return
        if self._context is not None:
            self._context.end(sys._getframe(1))
        if self._exceptions is not None and self._current != _NO_WORKLOAD:
            self._exceptions.add(self._current, self._table(code), exc, UNWOUND)

    def _on_raise(self, code: CodeType, offset: int, exc: BaseException):
        if self._current != _NO_WORKLOAD and self._in_function(code):
            self._exceptions.add(self._current, self._table(code), exc, RAISED)

    def _on_handled(self, code: CodeType, offset: int, exc: BaseException):
        if self._current != _NO_WORKLOAD and self._in_function(code):
            self._exceptions.add(self._current, self._table(code), exc, HANDLED)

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
        """The cgr trace, then one sidecar per layer."""
        n = write_trace(path, TraceHeader(repo_root=str(self.repo_root)), self.records())
        if self.layers:
            write_layers(path, self.layers, self._workloads, self._table)
        return n


def _point(code: CodeType) -> FramePoint:
    return FramePoint(path=code.co_filename, qualname=code.co_qualname, line=code.co_firstlineno)
