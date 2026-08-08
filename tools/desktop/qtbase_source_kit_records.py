"""Small, Qt-free records for collecting existing reconstruction inputs."""

import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES
from tools.desktop.build_inventory import file_hash

ARCHIVE_NAME = "qtbase-everywhere-src-6.11.2.tar.xz"
ARCHIVE_SHA256 = (
    "sha256:5b2e00eccaf5a4d8c14134ffa0ea8dfd0a35ae1ffc7f8d87fa4305a1ed23cf22"
)
STAGE_RECORDS = (
    "stage-inputs.json",
    "stage.json",
    "stage-files.json",
    "qt-runtime.json",
    "qt-runtime-files.json",
)


@dataclass(frozen=True)
class SourceKitInputs:
    archive: Path
    source: Path
    upstream_build: Path
    cocoa_build: Path
    stage: Path
    patch_project: Path

    def paths(self) -> tuple[Path, ...]:
        return (
            self.archive,
            self.source,
            self.upstream_build,
            self.cocoa_build,
            self.stage,
            self.patch_project,
        )


@dataclass(frozen=True)
class FileSnapshot:
    path: Path
    size: int
    sha256: str

    def record(self) -> dict[str, object]:
        return {"source": str(self.path), "bytes": self.size, "sha256": self.sha256}


def regular_input(path: Path) -> Path:
    if path.resolve(strict=True) != path or not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"Source-kit input must be a canonical regular file: {path}")
    return path


def snapshot(path: Path) -> FileSnapshot:
    regular_input(path)
    before = path.stat()
    digest = file_hash(path)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (
        after.st_size,
        after.st_mtime_ns,
        after.st_ino,
    ):
        raise ValueError(f"Source-kit input changed while hashing: {path}")
    return FileSnapshot(path, after.st_size, digest)


def prepare_paths(
    inputs: SourceKitInputs, destination: Path
) -> tuple[SourceKitInputs, Path]:
    if destination.is_symlink() or destination.exists():
        raise ValueError("Source-kit destination already exists; preserve it")
    output = destination.resolve()
    paths = tuple(path.resolve(strict=True) for path in inputs.paths())
    normalized = SourceKitInputs(*paths)
    if any(not path.is_dir() for path in paths[1:]):
        raise ValueError("Source-kit input trees must be existing directories")
    for position, path in enumerate((*paths, output)):
        for previous in (*paths, output)[:position]:
            if path.is_relative_to(previous) or previous.is_relative_to(path):
                raise ValueError("Source-kit input/output paths must not overlap")
    return normalized, output


def _git(project: Path, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(project), *arguments],
        check=True,
        capture_output=True,
        text=True,
        timeout=15,
    ).stdout


def tracked_project(project: Path) -> tuple[list[Path], dict[str, object]]:
    names = _git(project, "ls-files", "-z", "--", ".").split("\0")
    names = [name for name in names if name]
    required = {*PATCH_NAMES, "CMakeLists.txt", "REBUILD_KIT.md"}
    if not required.issubset(names) or len(names) != len(set(names)):
        raise ValueError("Source-kit patch project is incomplete or not tracked")
    files: list[Path] = []
    for name in sorted(names):
        path = project / name
        if (
            Path(name).is_absolute()
            or ".." in Path(name).parts
            or not path.resolve(strict=True).is_relative_to(project)
        ):
            raise ValueError("Tracked source-kit file escapes the patch project")
        snapshot(path)
        files.append(path)
    return files, {
        "repository_revision": _git(project, "rev-parse", "HEAD").strip(),
        "tracked_status_porcelain": _git(
            project,
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=no",
            "--",
            ".",
        ).split("\0")[:-1],
    }
