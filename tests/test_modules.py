from pathlib import Path

from code_behaved.parser.modules import (
    iter_python_files,
    module_name,
    module_names,
    package_roots,
)


def test_module_name(toyrepo: Path):
    assert module_name(toyrepo / "toypkg" / "api.py") == "toypkg.api"
    assert module_name(toyrepo / "toypkg" / "__init__.py") == "toypkg"
    assert module_name(toyrepo / "tests" / "test_misc.py") == "test_misc"


def test_iter_python_files_skips_environments(tmp_path: Path):
    for rel in [
        "pkg/__init__.py",
        "pkg/core.py",
        ".venv/lib/x.py",
        "env/lib/y.py",
        "node_modules/z.py",
        "pkg/__pycache__/c.py",
        ".code-behaved/runtime/r.py",
    ]:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("")
    (tmp_path / "env" / "pyvenv.cfg").write_text("")  # a venv without a dot name
    found = {p.relative_to(tmp_path).as_posix() for p in iter_python_files(tmp_path)}
    assert found == {"pkg/__init__.py", "pkg/core.py"}


def test_module_names_disambiguates_loose_files(tmp_path: Path):
    a, b = tmp_path / "unit" / "test_x.py", tmp_path / "e2e" / "test_x.py"
    for f in (a, b):
        f.parent.mkdir()
        f.write_text("")
    assert module_names(tmp_path, [a, b]) == {a: "unit.test_x", b: "e2e.test_x"}


def test_package_roots(toyrepo: Path, tmp_path: Path):
    assert package_roots(toyrepo) == [toyrepo]
    src = tmp_path / "srclayout" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "__init__.py").write_text("")
    assert package_roots(tmp_path / "srclayout") == [src.parent]
