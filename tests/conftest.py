import shutil
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "toyrepo"


@pytest.fixture
def toyrepo(tmp_path: Path) -> Path:
    repo = tmp_path / "toyrepo"
    shutil.copytree(FIXTURE, repo)
    return repo
