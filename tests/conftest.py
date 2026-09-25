import shutil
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
