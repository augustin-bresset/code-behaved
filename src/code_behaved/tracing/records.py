"""Trace interchange format, compatible with code-graph-rag's JSONL v1.

Line 1 is a header record; every following line aggregates one caller/callee
pair. code-behaved adds an optional ``workload_counts`` key (calls per test)
that cgr ignores; traces written by ``pytest --cgr-trace`` lack it and are read
with one call per listed workload.

STDLIB ONLY: written from inside the traced interpreter.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

FORMAT_VERSION = 1


class TraceFormatError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class FramePoint:
    path: str
    qualname: str
    line: int


@dataclass(frozen=True, slots=True)
class TraceHeader:
    repo_root: str
    tracer: str = "code-behaved"
    language: str = "python"
    version: int = FORMAT_VERSION
    sampled: bool = False


@dataclass(slots=True)
class CallRecord:
    caller: FramePoint
    callee: FramePoint
    count: int
    workloads: tuple[str, ...] = ()
    receiver_types: tuple[str, ...] = ()
    workload_counts: dict[str, int] | None = field(default=None)

    def per_workload(self) -> dict[str, int]:
        if self.workload_counts is not None:
            return self.workload_counts
        return dict.fromkeys(self.workloads, 1)


def outcomes_path(trace: Path) -> Path:
    """Test outcomes of a traced run (nodeid -> passed/failed/skipped), kept
    beside the trace so the trace itself stays in the cgr format."""
    return trace.with_suffix(".outcomes.json")


def failures_path(trace: Path) -> Path:
    """Call stacks of the failing tests (nodeid -> [[path, qualname, line], ...],
    outermost frame first), as a bug report's traceback would show them."""
    return trace.with_suffix(".failures.json")


def write_trace(path: Path, header: TraceHeader, records: Iterable[CallRecord]) -> int:
    n = 0
    with path.open("w", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "kind": "header",
                    "version": header.version,
                    "language": header.language,
                    "repo_root": header.repo_root,
                    "tracer": header.tracer,
                    "sampled": header.sampled,
                }
            )
            + "\n"
        )
        for r in records:
            row = {
                "kind": "call",
                "caller": _frame_json(r.caller),
                "callee": _frame_json(r.callee),
                "count": r.count,
                "workloads": list(r.workloads),
                "receiver_types": list(r.receiver_types),
            }
            if r.workload_counts is not None:
                row["workload_counts"] = r.workload_counts
            fh.write(json.dumps(row) + "\n")
            n += 1
    return n


def read_trace(path: Path) -> tuple[TraceHeader, Iterator[CallRecord]]:
    fh = path.open(encoding="utf-8")
    first = fh.readline()
    try:
        raw = json.loads(first)
    except json.JSONDecodeError as e:
        fh.close()
        raise TraceFormatError(f"{path}: first line is not a JSON header") from e
    if not isinstance(raw, dict) or raw.get("kind") != "header":
        fh.close()
        raise TraceFormatError(f"{path}: missing header record")
    if raw.get("version") != FORMAT_VERSION:
        fh.close()
        raise TraceFormatError(f"{path}: unsupported trace version {raw.get('version')!r}")
    if raw.get("language", "python") != "python":
        fh.close()
        raise TraceFormatError(f"{path}: only python traces are supported")
    header = TraceHeader(
        repo_root=str(raw.get("repo_root", "")),
        tracer=str(raw.get("tracer", "")),
        sampled=bool(raw.get("sampled", False)),
    )
    return header, _records(path, fh)


def _records(path: Path, fh) -> Iterator[CallRecord]:
    with fh:
        for line_no, line in enumerate(fh, start=2):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
                if raw.get("kind", "call") != "call":
                    continue
                counts = raw.get("workload_counts")
                yield CallRecord(
                    caller=_frame(raw["caller"]),
                    callee=_frame(raw["callee"]),
                    count=int(raw["count"]),
                    workloads=tuple(raw.get("workloads", ())),
                    receiver_types=tuple(raw.get("receiver_types", ())),
                    workload_counts={str(k): int(v) for k, v in counts.items()}
                    if isinstance(counts, dict)
                    else None,
                )
            except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError) as e:
                raise TraceFormatError(f"{path}:{line_no}: malformed call record") from e


def _frame_json(p: FramePoint) -> dict[str, str | int]:
    return {"path": p.path, "qualname": p.qualname, "line": p.line}


def _frame(raw: dict) -> FramePoint:
    return FramePoint(path=str(raw["path"]), qualname=str(raw["qualname"]), line=int(raw["line"]))
