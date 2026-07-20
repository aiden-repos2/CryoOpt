"""Relocate and locally sign only the five copied, private Qt providers."""

import hashlib
import stat
import subprocess
from pathlib import Path, PurePosixPath

from tools.desktop.qt_macho import MachOLibraries, parse_libraries

_FRAMEWORKS = ("QtCore", "QtGui", "QtWidgets")
_FRAMEWORK_RPATH = "@loader_path/../../../"
_PLUGIN_RPATH = "@loader_path/../../lib"


def _hash(path: Path) -> str:
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def _run(command: list[str], commands: list[list[str]]) -> str:
    commands.append(command)
    return subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=30
    ).stdout


def _inspect(path: Path, commands: list[list[str]]) -> MachOLibraries:
    return parse_libraries(
        _run(["/usr/bin/otool", "-arch", "arm64", "-l", str(path)], commands)
    )


def _canonical(value: str) -> bool:
    path = PurePosixPath(value)
    return (
        bool(value)
        and "\\" not in value
        and ".." not in path.parts
        and path.as_posix() == value
        and not any(ord(char) < 32 for char in value)
    )


def _check_dependency(value: str, libraries: Path) -> None:
    if value.startswith(("/usr/lib/", "/System/Library/")) and _canonical(value):
        # macOS system libraries may exist only in the dyld shared cache.
        return
    if not value.startswith("@rpath/"):
        raise ValueError(f"unexpected Qt dependency: {value}")
    relative = value.removeprefix("@rpath/")
    if not _canonical(relative) or PurePosixPath(relative).is_absolute():
        raise ValueError(f"invalid relative Qt dependency: {value}")
    target = libraries / relative
    if not target.is_file() or not target.resolve().is_relative_to(libraries):
        raise ValueError(
            f"Qt dependency is absent or escapes staged libraries: {value}"
        )


def _check_image(image: MachOLibraries, name: str | None, libraries: Path) -> None:
    expected = None if name is None else f"@rpath/{name}.framework/Versions/A/{name}"
    if image.install_name != expected:
        raise ValueError(f"unexpected Qt install name: {image.install_name}")
    if image.install_name is not None:
        _check_dependency(image.install_name, libraries)
    if not image.dependencies:
        raise ValueError("Qt provider has no recorded dependencies")
    for dependency in image.dependencies:
        _check_dependency(dependency, libraries)


def _provider_paths(root: Path) -> dict[Path, str | None]:
    qt = root / "python/PySide6/Qt"
    paths: dict[Path, str | None] = {
        qt / f"lib/{name}.framework/Versions/A/{name}": name for name in _FRAMEWORKS
    }
    for plugin in ("libqcocoa.dylib", "libqoffscreen.dylib"):
        paths[qt / "plugins/platforms" / plugin] = None
    return paths


def _check_file(path: Path, root: Path) -> None:
    if not path.is_absolute() or not path.is_relative_to(root):
        raise ValueError(f"provider is outside the private staging root: {path}")
    if not path.is_file() or path.resolve(strict=True) != path:
        raise ValueError(f"provider cannot use symbolic links: {path}")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"provider must be a private regular file: {path}")


def relocate_providers(
    stage_root: Path, providers: tuple[Path, ...]
) -> list[dict[str, object]]:
    root = stage_root.resolve(strict=True)
    expected = _provider_paths(root)
    if len(providers) != len(expected) or set(providers) != set(expected):
        raise ValueError("relocation requires exactly the five staged Qt providers")
    libraries = root / "python/PySide6/Qt/lib"
    if libraries.resolve(strict=True) != libraries:
        raise ValueError("staged Qt library directory cannot use symbolic links")
    prepared: list[tuple[Path, MachOLibraries, str, list[list[str]]]] = []
    # Check the complete set before the first modification; failures remain diagnostic.
    for path, name in expected.items():
        _check_file(path, root)
        commands: list[list[str]] = []
        before = _hash(path)
        image = _inspect(path, commands)
        _check_image(image, name, libraries)
        prepared.append((path, image, before, commands))
    records: list[dict[str, object]] = []
    for path, image, before, commands in prepared:
        _check_file(path, root)
        if _hash(path) != before:
            raise ValueError(f"Qt provider changed after inspection: {path}")
        desired = _FRAMEWORK_RPATH if expected[path] else _PLUGIN_RPATH
        if image.rpaths != (desired,):
            for old in image.rpaths:
                _run(
                    ["/usr/bin/install_name_tool", "-delete_rpath", old, str(path)],
                    commands,
                )
            _run(
                ["/usr/bin/install_name_tool", "-add_rpath", desired, str(path)],
                commands,
            )
        _run(["/usr/bin/codesign", "--force", "--sign", "-", str(path)], commands)
        _run(["/usr/bin/codesign", "--verify", str(path)], commands)
        _check_file(path, root)
        after = _inspect(path, commands)
        _check_image(after, expected[path], libraries)
        if after.rpaths != (desired,) or after.dependencies != image.dependencies:
            raise ValueError(
                f"Qt relocation changed or retained unexpected paths: {path}"
            )
        records.append(
            {
                "path": path.relative_to(root).as_posix(),
                "input_sha256": before,
                "output_sha256": _hash(path),
                "rpaths_before": list(image.rpaths),
                "rpaths_after": list(after.rpaths),
                "install_name": after.install_name,
                "dependencies": list(after.dependencies),
                "commands": commands,
            }
        )
    return records
