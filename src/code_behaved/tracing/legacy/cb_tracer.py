"""Call tracer for old interpreters (Python 3.5 to 3.11), run inside a test
environment such as a SWE-bench image. Self-contained on purpose: it is mounted
into the environment and imported by sitecustomize, before anything else.

Unlike the sys.monitoring collector it cannot disable out-of-project code, so
it is slower, but it works on any Python 3. Tests are found by watching calls:
the first ``test*`` function of a test file that starts while no test runs
opens a workload, its return closes it. This works for pytest, unittest
(django's runtests) and sympy's bin/test alike, without hooking the runner.

Environment: CB_TRACE_ROOT (the repository), CB_TRACE_OUT (a directory; one
trace per process, in the cgr JSONL v1 format, workloads named
``path::Class::test`` or ``path::test``), CB_TRACE_LAYERS (optional,
comma-separated: lines, exceptions, values, context, order; one sidecar each,
``trace-<pid>.<layer>.json``, as the sys.monitoring collector writes them) and
CB_TRACE_CONTEXT_DEPTH (functions per calling context, 3 by default).
Calls alone need only sys.setprofile; lines, exceptions and values need
sys.settrace, which also records the traceback of each failing test
(``trace-<pid>.failures.json``). Written for Python 3.5 syntax.
"""

import atexit
import json
import os
import sys
import threading

_EXCLUDED = {"site-packages", "dist-packages", "node_modules", "__pycache__", "build", "dist"}
LAYERS = ("lines", "exceptions", "values", "context", "order")
_TRACED = {"lines", "exceptions", "values"}  # layers that need sys.settrace
ROOT, CONTEXT_DEPTH, ORDER_LIMIT = 0, 3, 10000
RAISED, HANDLED, UNWOUND = 0, 1, 2
_SIZED = (str, bytes, bytearray, list, tuple, dict, set, frozenset)


def summarize(value):
    """Same as code_behaved.tracing.layers.summarize."""
    if value is None:
        return "None"
    kind = type(value)
    if kind is bool:
        return "bool:true" if value else "bool:false"
    if kind is int or kind is float:
        if value != value:
            return "float:nan"
        return kind.__name__ + (":neg" if value < 0 else ":zero" if value == 0 else ":pos")
    if kind in _SIZED:
        n = len(value)
        size = "empty" if n == 0 else "one" if n == 1 else "few" if n < 10 else "many"
        return kind.__name__ + ":" + size
    return "type:" + getattr(kind, "__qualname__", kind.__name__)


def _qualname(code):
    return getattr(code, "co_qualname", code.co_name)


class _Tracer(object):
    def __init__(self, root, out, layers=()):
        self.root = os.path.abspath(root).rstrip("/")
        self.prefix = self.root + "/"
        self.out = out
        self.scope = {}
        self.codes = {}
        self.pairs = {}  # (caller id, callee id) -> [count, {workload: count}]
        self.test = None
        self.test_frame = None
        unknown = set(layers) - set(LAYERS)
        if unknown:
            raise ValueError("unknown trace layers %s" % sorted(unknown))
        self.layers = set(layers)
        self.traced = bool(self.layers & _TRACED)
        self.code_index = {}  # id(code) -> index in code_list (the sidecars' table)
        self.code_list = []
        self.lines = {}  # test -> {code: set(lines)}
        self.arcs = {}  # test -> {code: set((line, line))}
        self.last_line = {}  # id(frame) -> last line (for arcs)
        self.exceptions = {}  # test -> {code: {type: [raised, handled, unwound]}}
        self.values = {}  # test -> {code: {shape: count}}
        self.pending = {}  # id(frame) -> (exception type, stack) until handled or unwound
        self.failures = {}  # test -> stack of the exception that ended it
        self.context_depth = int(os.environ.get("CB_TRACE_CONTEXT_DEPTH") or CONTEXT_DEPTH)
        self.paths = [()]
        self.contexts = [(ROOT, -1)]
        self.context_ids = {(): ROOT}
        self.frame_context = {}  # id(frame) -> (code, context)
        self.context_counts = {}  # test -> {context: count}
        self.runs = {}  # test -> [[code, times in a row], ...]
        self.total = {}  # test -> functions started

    def in_scope(self, filename):
        hit = self.scope.get(filename)
        if hit is None:
            hit = filename.startswith(self.prefix) and not any(
                part.startswith(".") or part in _EXCLUDED
                for part in filename[len(self.prefix) :].split("/")[:-1]
            )
            self.scope[filename] = hit
        return hit

    def in_function(self, code):
        return code.co_name[0] != "<" and code.co_flags & 0x1 and self.in_scope(code.co_filename)

    def is_test(self, code):
        if not code.co_name.startswith("test"):
            return False
        path = code.co_filename
        base = os.path.basename(path)
        return base.startswith("test") or base.endswith("_test.py") or "/tests/" in path

    def workload(self, frame):
        code = frame.f_code
        rel = code.co_filename[len(self.prefix) :]
        owner = frame.f_locals.get("self")
        if owner is not None and not isinstance(owner, type):
            return "%s::%s::%s" % (rel, type(owner).__name__, code.co_name)
        return "%s::%s" % (rel, code.co_name)

    def index(self, code):
        i = self.code_index.get(id(code))
        if i is None:
            i = self.code_index[id(code)] = len(self.code_list)
            self.code_list.append(code)
        return i

    # ------------------------------------------------------------ events

    def on_call(self, frame):
        """A frame starts; returns True when it is a project function."""
        code = frame.f_code
        if not self.in_scope(code.co_filename):
            return False
        if self.test is None and self.is_test(code):
            self.test = self.workload(frame)
            self.test_frame = frame
        name = code.co_name
        if name[0] == "<" or not code.co_flags & 0x1:  # synthetic, module or class body
            return False
        caller = frame.f_back
        while caller is not None:
            c = caller.f_code
            if self.in_scope(c.co_filename) and (c.co_name[0] != "<" or c.co_name == "<module>"):
                break
            caller = caller.f_back
        if "context" in self.layers:
            self.enter_context(frame, code, caller)
        if "order" in self.layers and self.test is not None:
            self.add_run(self.index(code))
        if caller is None:
            return True
        key = (id(caller.f_code), id(code))
        pair = self.pairs.get(key)
        if pair is None:
            self.codes[key[0]] = caller.f_code
            self.codes[key[1]] = code
            pair = self.pairs[key] = [0, {}]
        pair[0] += 1
        if self.test is not None:
            pair[1][self.test] = pair[1].get(self.test, 0) + 1
        return True

    def on_return(self, frame, value):
        fid = id(frame)
        self.frame_context.pop(fid, None)
        self.last_line.pop(fid, None)
        pending = self.pending.pop(fid, None)
        if self.test is not None and self.in_function(frame.f_code):
            ci = self.index(frame.f_code)
            if pending is not None:
                if "exceptions" in self.layers:
                    self.count_exception(ci, pending[0], UNWOUND)
            elif "values" in self.layers:
                shapes = self.values.setdefault(self.test, {}).setdefault(ci, {})
                shape = summarize(value)
                shapes[shape] = shapes.get(shape, 0) + 1
        if frame is self.test_frame:  # the test ends, with its own return
            if pending is not None and pending[1]:
                self.failures.setdefault(self.test, pending[1])
            self.test = self.test_frame = None

    def on_line(self, frame, line):
        fid = id(frame)
        pending = self.pending.pop(fid, None)
        if pending is not None:  # the exception was caught here
            if "exceptions" in self.layers and self.test is not None:
                self.count_exception(self.index(frame.f_code), pending[0], HANDLED)
            if "lines" not in self.layers and hasattr(frame, "f_trace_lines"):
                frame.f_trace_lines = False
        if "lines" not in self.layers or self.test is None:
            return
        ci = self.index(frame.f_code)
        self.lines.setdefault(self.test, {}).setdefault(ci, set()).add(line)
        previous = self.last_line.get(fid)
        if previous is not None and line != previous + 1:
            self.arcs.setdefault(self.test, {}).setdefault(ci, set()).add((previous, line))
        self.last_line[fid] = line

    def on_exception(self, frame, arg):
        """The exception appeared in this frame (raised here or by a call)."""
        name = getattr(arg[0], "__qualname__", arg[0].__name__)
        stack = []
        if frame is self.test_frame:
            tb = arg[2]
            while tb is not None:
                code = tb.tb_frame.f_code
                stack.append([code.co_filename, _qualname(code), tb.tb_lineno])
                tb = tb.tb_next
        self.pending[id(frame)] = (name, stack)
        if hasattr(frame, "f_trace_lines"):
            frame.f_trace_lines = True  # the next line, if any, means it was caught
        if "exceptions" in self.layers and self.test is not None:
            self.count_exception(self.index(frame.f_code), name, RAISED)

    def count_exception(self, ci, name, how):
        counts = self.exceptions.setdefault(self.test, {}).setdefault(ci, {})
        counts.setdefault(name, [0, 0, 0])[how] += 1

    def enter_context(self, frame, code, caller):
        """Same call strings as code_behaved.tracing.layers.Context."""
        ci = self.index(code)
        parent = ()
        if caller is not None:
            entry = self.frame_context.get(id(caller))
            if entry is not None and entry[0] is caller.f_code:
                parent = self.paths[entry[1]]
            else:
                parent = (self.index(caller.f_code),)
        if parent and parent[-1] == ci:
            path = parent
        else:
            path = (parent + (ci,))[-self.context_depth :]
        ctx = self.intern(path)
        self.frame_context[id(frame)] = (code, ctx)
        if self.test is not None:
            counts = self.context_counts.setdefault(self.test, {})
            counts[ctx] = counts.get(ctx, 0) + 1

    def intern(self, path):
        ctx = self.context_ids.get(path)
        if ctx is None:
            parent = self.intern(path[:-1])
            ctx = self.context_ids[path] = len(self.paths)
            self.paths.append(path)
            self.contexts.append((parent, path[-1]))
        return ctx

    def add_run(self, ci):
        self.total[self.test] = self.total.get(self.test, 0) + 1
        runs = self.runs.setdefault(self.test, [])
        if runs and runs[-1][0] == ci:
            runs[-1][1] += 1
        elif len(runs) < ORDER_LIMIT:
            runs.append([ci, 1])

    # ------------------------------------------------------------ hooks

    def profile(self, frame, event, arg):
        """sys.setprofile hook: calls (and contexts, order) only."""
        if event == "call":
            self.on_call(frame)
        elif event == "return":
            self.frame_context.pop(id(frame), None)
            if frame is self.test_frame:
                self.test = self.test_frame = None

    def trace(self, frame, event, arg):
        """sys.settrace hook: calls, then a local tracer for project functions."""
        if event != "call":
            return None
        if not self.on_call(frame) and frame is not self.test_frame:
            return None
        if "lines" not in self.layers and hasattr(frame, "f_trace_lines"):
            frame.f_trace_lines = False
        return self.local

    def local(self, frame, event, arg):
        if event == "line":
            self.on_line(frame, frame.f_lineno)
        elif event == "return":
            self.on_return(frame, arg)
        elif event == "exception":
            self.on_exception(frame, arg)
        return self.local

    def start(self):
        if self.traced:
            sys.settrace(self.trace)
            threading.settrace(self.trace)
        else:
            sys.setprofile(self.profile)
            threading.setprofile(self.profile)
        atexit.register(self.write)

    # ------------------------------------------------------------ output

    def point(self, code):
        return {"path": code.co_filename, "qualname": _qualname(code), "line": code.co_firstlineno}

    def write(self):
        sys.setprofile(None)
        sys.settrace(None)
        if not os.path.isdir(self.out):
            os.makedirs(self.out)
        path = os.path.join(self.out, "trace-%d.jsonl" % os.getpid())
        with open(path, "w") as fh:
            header = {
                "kind": "header",
                "version": 1,
                "language": "python",
                "repo_root": self.root,
                "tracer": "code-behaved-legacy",
                "sampled": False,
            }
            fh.write(json.dumps(header) + "\n")
            for (caller, callee), (count, per) in self.pairs.items():
                row = {
                    "kind": "call",
                    "caller": self.point(self.codes[caller]),
                    "callee": self.point(self.codes[callee]),
                    "count": count,
                    "workloads": sorted(per),
                    "receiver_types": [],
                    "workload_counts": per,
                }
                fh.write(json.dumps(row) + "\n")
        stem = path[: -len(".jsonl")]
        if self.traced:
            with open(stem + ".failures.json", "w") as fh:
                json.dump(self.failures, fh)
        for layer, data in self.dumps().items():
            data["codes"] = [
                [c.co_filename, _qualname(c), c.co_firstlineno] for c in self.code_list
            ]
            with open(stem + "." + layer + ".json", "w") as fh:
                json.dump(data, fh)

    def dumps(self):
        out = {}
        if "lines" in self.layers:
            out["lines"] = {
                "lines": _sorted(self.lines),
                "arcs": _sorted(self.arcs),
            }
        if "exceptions" in self.layers:
            out["exceptions"] = {"exceptions": self.exceptions}
        if "values" in self.layers:
            out["values"] = {"values": self.values}
        if "context" in self.layers:
            out["context"] = {
                "contexts": [list(c) for c in self.contexts],
                "counts": self.context_counts,
            }
        if "order" in self.layers:
            out["order"] = {
                "sequences": {
                    test: {
                        "runs": runs,
                        "total": self.total[test],
                        "truncated": sum(n for _, n in runs) < self.total[test],
                    }
                    for test, runs in self.runs.items()
                }
            }
        return out


def _sorted(per_test):
    return {
        test: {ci: sorted(list(x) if isinstance(x, tuple) else x for x in items)
               for ci, items in codes.items()}
        for test, codes in per_test.items()
    }  # fmt: skip


def install():
    root, out = os.environ.get("CB_TRACE_ROOT"), os.environ.get("CB_TRACE_OUT")
    layers = [x for x in os.environ.get("CB_TRACE_LAYERS", "").split(",") if x]
    if root and out:
        _Tracer(root, out, layers).start()
