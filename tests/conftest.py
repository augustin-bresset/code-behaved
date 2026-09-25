import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from code_behaved.graph import build
from code_behaved.store import Store
from code_behaved.tracing.runner import run_pytest

FIXTURE = Path(__file__).parent / "fixtures" / "toyrepo"
QUIET = ("-q", "-p", "no:cacheprovider")


@pytest.fixture
def toyrepo(tmp_path: Path) -> Path:
    repo = tmp_path / "toyrepo"
    shutil.copytree(FIXTURE, repo)
    return repo


@pytest.fixture(scope="session")
def traced_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """toyrepo indexed, traced with its own test suite and ingested (read-only for tests)."""
    repo = tmp_path_factory.mktemp("traced") / "toyrepo"
    shutil.copytree(FIXTURE, repo)
    build.index(repo)
    out = repo / ".code-behaved" / "trace.jsonl"
    assert run_pytest(repo, out, sys.executable, QUIET) == 0
    build.ingest(repo, out)
    return repo


@pytest.fixture
def store(traced_repo: Path):
    s = Store.open(traced_repo)
    yield s
    s.close()


# A small git history with one fix, for the benchmark.

CORE_V1 = """\
def parse(text):
    return text.split(",")


def total(text):
    return sum(int(x) for x in parse(text))


class Store:
    LIMIT = 10

    def add(self, x):
        return x
"""

CORE_V2 = CORE_V1.replace(
    'return text.split(",")', 'return [p.strip() for p in text.split(",")]'
).replace("LIMIT = 10", "LIMIT = 20")

TESTS_V1 = """\
from pkg.core import total


def test_total():
    assert total("1,2") == 3
"""

TESTS_V2 = (
    TESTS_V1
    + """

class TestSpaces:
    def test_total_spaces(self):
        from pkg.core import parse

        assert parse("1, 2") == ["1", "2"]  # fails before the fix
"""
)


def commit(repo: Path, files: dict[str, str], message: str) -> None:
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    run = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*run, "add", "-A"], check=True, capture_output=True)
    subprocess.run([*run, "commit", "-q", "-m", message], check=True, capture_output=True)


@pytest.fixture
def make_commit():
    return commit


@pytest.fixture
def history(tmp_path: Path) -> Path:
    repo = tmp_path / "proj"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    commit(
        repo,
        {"pkg/__init__.py": "", "pkg/core.py": CORE_V1, "tests/test_core.py": TESTS_V1},
        "feat: parse and total",
    )
    commit(
        repo,
        {"pkg/core.py": CORE_V2, "tests/test_core.py": TESTS_V2},
        "fix(core): parse keeps spaces, so total() fails on '1, 2'\n\n"
        "`parse` now strips each item; Store.LIMIT goes to 20.",
    )
    commit(repo, {"README.md": "hi\n"}, "fix: typo in the readme")
    return repo
