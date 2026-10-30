"""Copy exact trial inputs without caches, user projects or repository history."""

import shutil
from pathlib import Path


def source_files(source: Path) -> dict[str, bytes]:
    names = (
        "pyproject.toml",
        "README.md",
        "LICENSE",
        "MANIFEST.in",
        "SOURCE_REVISION.txt",
    )
    paths = [source / name for name in names if (source / name).is_file()]
    for directory in (source / "src/cryoopt", source / "tools", source / "schemas"):
        paths.extend(directory.rglob("*"))
    if any(path.is_symlink() for path in paths):
        raise ValueError("Source trial copies cannot follow symbolic links")
    return {
        path.relative_to(source).as_posix(): path.read_bytes()
        for path in sorted(paths)
        if path.is_file()
        and "__pycache__" not in path.parts
        and path.suffix not in {".pyc", ".pyo"}
    }


def copy_source(source: Path, destination: Path) -> dict[str, bytes]:
    before = source_files(source)
    destination.mkdir(parents=True, exist_ok=False)
    for name in before:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    if before != source_files(destination) or before != source_files(source):
        raise ValueError("Source changed while creating the trial copy")
    return before
