import subprocess
from pathlib import Path

from code_behaved.bench.history import ancestors, cochange_graph, source_units, unit_history

V1 = """\
def f():
    return 1


def g():
    return 2


class K:
    def h(self):
        return 3
"""


def edit(text: str, old: str, new: str) -> str:
    assert old in text
    return text.replace(old, new)


def test_source_units():
    assert source_units(V1.encode()) == [(1, 2, "f"), (5, 6, "g"), (9, 11, "K"), (10, 11, "K.h")]
    assert source_units(b"def (:") == []


def test_cochange_uses_only_the_past(tmp_path: Path, make_commit):
    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    text = V1
    make_commit(repo, {"m.py": text}, "feat: start")
    text = edit(edit(text, "return 1", "return 10"), "return 2", "return 20")
    make_commit(repo, {"m.py": text}, "feat: f and g together")
    text = edit(edit(text, "return 10", "return 11"), "return 20", "return 21")
    make_commit(repo, {"m.py": text}, "feat: f and g again")
    text = edit(text, "return 3", "return 30")
    make_commit(repo, {"m.py": text, "tests/test_m.py": "def test(): pass\n"}, "feat: h alone")
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    text = edit(edit(text, "return 30", "return 31"), "return 21", "return 22")
    make_commit(repo, {"m.py": text}, "fix: g and h, after the base")

    history = unit_history(repo, tmp_path / "cache.json")
    assert (tmp_path / "cache.json").exists()
    assert sorted(map(sorted, history.values())) == [
        [],  # the root commit: nothing to couple
        ["m.py::K.h"],  # the test file is not a unit
        ["m.py::K.h", "m.py::g"],
        ["m.py::f", "m.py::g"],
        ["m.py::f", "m.py::g"],
    ]
    keys = {"m.py::f": "m:f", "m.py::g": "m:g", "m.py::K.h": "m:K.h"}
    graph = cochange_graph(history, ancestors(repo, base), keys)
    assert graph["m:f"] == {"m:g": 1.0}  # twice together, never apart
    assert "m:K.h" not in graph  # g and h changed together only in the later fix
    assert unit_history(repo, tmp_path / "cache.json") == history  # cached


def test_bare_clones_are_repositories(tmp_path: Path, make_commit):
    import subprocess

    from code_behaved.bench.history import is_git_repository

    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    make_commit(repo, {"m.py": V1}, "feat: start")
    bare = tmp_path / "r.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(repo), str(bare)], check=True)
    assert is_git_repository(repo) and is_git_repository(bare)
    assert not (bare / ".git").exists()  # what the old check looked for
    assert not is_git_repository(tmp_path / "missing")


def test_history_survives_non_utf8_diffs(tmp_path: Path, make_commit):
    import subprocess

    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    make_commit(repo, {"m.py": V1}, "feat: start")
    (repo / "m.py").write_bytes(V1.replace("return 1", "return 'caf\xe9'").encode("latin-1"))
    make_commit(repo, {}, "feat: a latin-1 string")
    history = unit_history(repo, tmp_path / "cache.json")
    assert sorted(map(sorted, history.values())) == [[], ["m.py::f"]]
