"""Qt-free checks for the complete selected package tree and import origins."""

import importlib.metadata as metadata
import importlib.util
import sys
from pathlib import Path

from packaging.utils import canonicalize_name

from cryoopt.gui.qt_runtime_records import (
    QtRuntimeError,
    RuntimeManifest,
    read_inventory,
)
from tools.desktop.build_inventory import bundle_inventory
from tools.desktop.qt_runtime_staging import _metadata_directories


def verify_runtime_tree(
    manifest: RuntimeManifest, path: Path
) -> dict[str, dict[str, object]]:
    expected = read_inventory(manifest.inventory, path)
    prefix = manifest.python_root.relative_to(manifest.root).as_posix() + "/"
    if any(not name.startswith(prefix) for name in expected):
        raise QtRuntimeError("Source inventory must describe only its Python tree")
    root = manifest.python_root
    if root.is_symlink() or not root.is_dir():
        raise QtRuntimeError("Build runtime requires a real Python tree")
    for item in root.rglob("*"):
        if item.is_symlink():
            if item.readlink().is_absolute() or not item.resolve(
                strict=True
            ).is_relative_to(root):
                raise QtRuntimeError(
                    "Build runtime links must stay relative and confined"
                )
        elif not item.is_file() and not item.is_dir():
            raise QtRuntimeError("Build runtime contains a special filesystem entry")
    actual = bundle_inventory(root)
    if actual["files"] != {
        name.removeprefix(prefix): record for name, record in expected.items()
    }:
        raise QtRuntimeError("Build runtime differs from its complete inventory")
    return expected


def runtime_metadata(root: Path) -> dict[str, Path]:
    return {
        canonicalize_name(metadata.PathDistribution(path).metadata["Name"]): path
        for path in _metadata_directories(root)
    }


def reject_imported_bindings() -> None:
    if any(
        name.split(".", 1)[0] in {"PySide6", "shiboken6"} for name in tuple(sys.modules)
    ):
        raise QtRuntimeError("Select the build runtime before importing Qt bindings")


def selected_origins(root: Path) -> dict[str, object]:
    packages: dict[str, str] = {}
    for name in ("PySide6", "shiboken6"):
        expected = root / name
        spec = importlib.util.find_spec(name)
        if (
            spec is None
            or spec.origin is None
            or Path(spec.origin).resolve(strict=True) != expected / "__init__.py"
            or spec.submodule_search_locations is None
            or tuple(Path(item).resolve() for item in spec.submodule_search_locations)
            != (expected,)
        ):
            raise QtRuntimeError(f"Build import resolution shadows selected {name}")
        packages[name] = str(expected)
    distributions: dict[str, object] = {}
    for name, directory in runtime_metadata(root).items():
        distribution = metadata.distribution(name)
        files = tuple(distribution.files or ())
        origins = [
            Path(str(distribution.locate_file(item))).resolve(strict=True)
            for item in files
            if item.name == "METADATA" and len(item.parts) == 2
        ]
        if origins != [directory / "METADATA"]:
            raise QtRuntimeError(f"Build metadata resolution shadows selected {name}")
        distributions[name] = {
            "path": str(directory),
            "version": distribution.version,
        }
    reject_imported_bindings()
    return {
        "python_root": str(root),
        "packages": packages,
        "distributions": distributions,
    }
