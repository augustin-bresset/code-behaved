"""Where the project's Python files are and which module each one is.

STDLIB ONLY: the tracer uses ``is_excluded_dir`` inside the traced interpreter,
so static and runtime agree on what belongs to the project.
"""

from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

_EXCLUDED_DIR_NAMES = frozenset(
    {"site-packages", "dist-packages", "node_modules", "__pycache__", "build", "dist", "venv"}
)


def is_excluded_dir(name: str) -> bool:
    """Hidden directories (.venv, .git, .code-behaved...) and install/build trees."""
    return name.startswith(".") or name in _EXCLUDED_DIR_NAMES


def is_test_file(path: Path) -> bool:
    return path.name.startswith("test_") or path.name.endswith("_test.py")


def iter_python_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if not is_excluded_dir(d) and not (Path(dirpath, d, "pyvenv.cfg")).exists()
        )
        for name in sorted(filenames):
            if name.endswith(".py"):
                yield Path(dirpath, name)


@lru_cache(maxsize=4096)
def _is_package(directory: Path) -> bool:
    return (directory / "__init__.py").is_file()


def module_name(path: Path) -> str:
    """Dotted name as imported: walk up while the directory is a package."""
    parts = [] if path.stem == "__init__" else [path.stem]
    directory = path.parent
    while _is_package(directory):
        parts.append(directory.name)
        directory = directory.parent
    return ".".join(reversed(parts))


def module_names(root: Path, files: list[Path]) -> dict[Path, str]:
    """Module name per file, disambiguated when two loose files share one.

    ``tests/a/test_x.py`` and ``tests/b/test_x.py`` without ``__init__.py`` both
    import as ``test_x``; those fall back to their dotted path from the root.
    """
    names = {f: module_name(f) for f in files}
    by_name: dict[str, list[Path]] = defaultdict(list)
    for f, name in names.items():
        by_name[name].append(f)
    for clashing in by_name.values():
        if len(clashing) > 1:
            for f in clashing:
                rel = f.relative_to(root).with_suffix("")
                parts = rel.parts[:-1] if rel.name == "__init__" else rel.parts
                names[f] = ".".join(parts)
    return names


def package_roots(root: Path) -> list[Path]:
    """Directories holding top-level packages: what must be on sys.path to
    import the project from source rather than from an installed copy."""
    roots = set()
    for f in iter_python_files(root):
        if f.name == "__init__.py" and not _is_package(f.parent.parent):
            roots.add(f.parent.parent)
    return sorted(roots, key=lambda p: (len(p.parts), str(p)))
