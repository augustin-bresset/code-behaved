"""Run a repository's test suite under the tracer, in the repository's own
interpreter, without installing anything there.

``<repo>/.code-behaved/runtime/code_behaved`` is a symlink to this package and
goes first on ``PYTHONPATH`` so only ``code_behaved`` (not our venv) leaks in.
The repository's package roots follow, so the project is imported from source
even when its venv holds an installed copy (installed code is out of scope).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from ..parser.modules import package_roots
from ..store import STATE_DIR


def default_python(repo: Path) -> str:
    for candidate in (repo / ".venv" / "bin" / "python", repo / "venv" / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def run_pytest(
    repo: Path,
    out: Path,
    python: str | None = None,
    args: tuple[str, ...] = (),
    log: Path | None = None,
    layers: tuple[str, ...] = (),
) -> int:
    """Run pytest under the tracer (with the optional ``layers``); its output
    goes to ``log`` when given."""
    repo = repo.resolve()
    state = repo / STATE_DIR
    runtime = state / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    (state / ".gitignore").write_text("*\n")
    link = runtime / "code_behaved"
    package = Path(__file__).resolve().parents[1]
    if link.is_symlink() and link.resolve() != package:
        link.unlink()
    if not link.exists():
        link.symlink_to(package, target_is_directory=True)

    env = dict(os.environ)
    paths = [str(runtime), *(str(p) for p in package_roots(repo))]
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(paths)
    env["CODE_BEHAVED_ROOT"] = str(repo)
    env["CODE_BEHAVED_OUT"] = str(out)
    env["CODE_BEHAVED_LAYERS"] = ",".join(layers)
    # Bytecode of our own: a copied repository's __pycache__ holds code objects
    # compiled at the old path, which pytest's assertion rewriter reuses as is,
    # so the tests would look out of scope. This also keeps the repo clean.
    env["PYTHONPYCACHEPREFIX"] = str(state / "pycache")
    out.unlink(missing_ok=True)
    cmd = [
        python or default_python(repo),
        "-m",
        "pytest",
        "-p",
        "code_behaved.tracing.pytest_plugin",
    ]
    if log is None:
        return subprocess.call([*cmd, *args], cwd=repo, env=env)
    with log.open("w") as fh:
        return subprocess.call(
            [*cmd, *args], cwd=repo, env=env, stdout=fh, stderr=subprocess.STDOUT
        )
