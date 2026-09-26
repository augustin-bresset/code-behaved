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
``path::Class::test`` or ``path::test``). Written for Python 3.5 syntax.
"""

import atexit
import json
import os
import sys
import threading

_EXCLUDED = {"site-packages", "dist-packages", "node_modules", "__pycache__", "build", "dist"}


class _Tracer(object):
    def __init__(self, root, out):
        self.root = os.path.abspath(root).rstrip("/")
        self.prefix = self.root + "/"
        self.out = out
        self.scope = {}
        self.codes = {}
        self.pairs = {}  # (caller id, callee id) -> [count, {workload: count}]
        self.test = None
        self.test_frame = None

    def in_scope(self, filename):
        hit = self.scope.get(filename)
        if hit is None:
            hit = filename.startswith(self.prefix) and not any(
                part.startswith(".") or part in _EXCLUDED
                for part in filename[len(self.prefix) :].split("/")[:-1]
            )
            self.scope[filename] = hit
        return hit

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

    def profile(self, frame, event, arg):
        if event == "return":
            if frame is self.test_frame:
                self.test = self.test_frame = None
            return
        if event != "call":
            return
        code = frame.f_code
        if not self.in_scope(code.co_filename):
            return
        if self.test is None and self.is_test(code):
            self.test = self.workload(frame)
            self.test_frame = frame
        name = code.co_name
        if name[0] == "<" or not code.co_flags & 0x1:  # synthetic, module or class body
            return
        caller = frame.f_back
        while caller is not None:
            c = caller.f_code
            if self.in_scope(c.co_filename) and (c.co_name[0] != "<" or c.co_name == "<module>"):
                break
            caller = caller.f_back
        if caller is None:
            return
        key = (id(caller.f_code), id(code))
        pair = self.pairs.get(key)
        if pair is None:
            self.codes[key[0]] = caller.f_code
            self.codes[key[1]] = code
            pair = self.pairs[key] = [0, {}]
        pair[0] += 1
        if self.test is not None:
            pair[1][self.test] = pair[1].get(self.test, 0) + 1

    def start(self):
        sys.setprofile(self.profile)
        threading.setprofile(self.profile)
        atexit.register(self.write)

    def point(self, code):
        return {
            "path": code.co_filename,
            "qualname": getattr(code, "co_qualname", code.co_name),
            "line": code.co_firstlineno,
        }

    def write(self):
        sys.setprofile(None)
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


def install():
    root, out = os.environ.get("CB_TRACE_ROOT"), os.environ.get("CB_TRACE_OUT")
    if root and out:
        _Tracer(root, out).start()
