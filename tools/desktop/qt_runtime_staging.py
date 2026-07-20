"""Copy exact PySide packages and explicit Qt replacements into a private tree."""

import importlib.metadata as metadata
import shutil
from dataclasses import dataclass
from pathlib import Path

from packaging.utils import canonicalize_name

from cryoopt.gui.cocoa_manifest import QT_LIBRARIES, QT_VERSION
from tools.desktop.build_inventory import bundle_inventory, file_hash

_DISTRIBUTIONS = {"pyside6", "pyside6-addons", "pyside6-essentials", "shiboken6"}


@dataclass(frozen=True)
class RuntimeCopy:
    packages: tuple[Path, ...]
    overlays: tuple[tuple[Path, str], ...]


def _metadata_directories(root: Path) -> tuple[Path, ...]:
    found: dict[str, Path] = {}
    for distribution in metadata.distributions(path=[str(root)]):
        name = canonicalize_name(distribution.metadata.get("Name", ""))
        if name not in _DISTRIBUTIONS:
            continue
        if name in found or distribution.version != QT_VERSION:
            raise ValueError(f"Require one exact {name} {QT_VERSION} distribution")
        candidates = [
            item
            for item in distribution.files or ()
            if len(item.parts) == 2
            and item.parts[0].endswith(".dist-info")
            and item.name == "METADATA"
        ]
        if len(candidates) != 1:
            raise ValueError(f"Cannot identify {name} distribution metadata")
        directory = Path(str(distribution.locate_file(candidates[0]))).parent
        if directory.is_symlink() or directory.resolve().parent != root:
            raise ValueError("Distribution metadata must be inside the package root")
        found[name] = directory.resolve(strict=True)
    if set(found) != _DISTRIBUTIONS:
        raise ValueError("Require all four exact PySide/shiboken distributions")
    return tuple(found[name] for name in sorted(found))


def prepare_runtime_copy(
    site_packages: Path, libraries: Path, cocoa: Path, offscreen: Path
) -> RuntimeCopy:
    root, libraries = site_packages.resolve(strict=True), libraries.resolve(strict=True)
    packages = tuple(root / name for name in ("PySide6", "shiboken6"))
    if any(path.is_symlink() or not path.is_dir() for path in packages):
        raise ValueError("Require real PySide6 and shiboken6 package directories")
    overlays: list[tuple[Path, str]] = []
    for name in QT_LIBRARIES:
        framework = f"{name}.framework"
        source = libraries / framework / "Versions/A"
        destination = f"PySide6/Qt/lib/{framework}"
        overlays.append((source / name, f"{destination}/Versions/A/{name}"))
        for resource in ("Info.plist", "PrivacyInfo.xcprivacy"):
            original = source / "Resources" / resource
            for directory in ("Resources", "Versions/A/Resources"):
                overlays.append((original, f"{destination}/{directory}/{resource}"))
        for original, _ in overlays[-5:]:
            if not original.resolve(strict=True).is_relative_to(libraries):
                raise ValueError("Replacement framework file escapes its library tree")
    for name, source in (
        ("libqcocoa.dylib", cocoa),
        ("libqoffscreen.dylib", offscreen),
    ):
        overlays.append(
            (source.resolve(strict=True), f"PySide6/Qt/plugins/platforms/{name}")
        )
    if any(not source.is_file() for source, _ in overlays):
        raise ValueError("Every replacement must be an existing regular file")
    return RuntimeCopy(packages + _metadata_directories(root), tuple(overlays))


def _tree_inventory(root: Path) -> dict[str, object]:
    for path in root.rglob("*"):
        if path.is_symlink():
            if path.readlink().is_absolute() or not path.resolve(
                strict=True
            ).is_relative_to(root):
                raise ValueError(
                    "Runtime links must stay relative and inside their package"
                )
        elif not path.is_dir() and not path.is_file():
            raise ValueError(f"Unsupported runtime filesystem entry: {path}")
    return bundle_inventory(root)


def snapshot_runtime_inputs(spec: RuntimeCopy) -> dict[str, object]:
    return {
        "packages": {
            path.name: {"source": str(path), "inventory": _tree_inventory(path)}
            for path in spec.packages
        },
        "overlays": {
            relative: {"source": str(source), "sha256": file_hash(source)}
            for source, relative in spec.overlays
        },
    }


def require_separate_destination(spec: RuntimeCopy, destination: Path) -> Path:
    if destination.is_symlink():
        raise ValueError("Runtime destination must not be a symbolic link")
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError(
            f"Preserve the existing runtime destination: {destination}"
        )
    for source in (*spec.packages, *(path for path, _ in spec.overlays)):
        source = source.resolve(strict=True)
        if destination.is_relative_to(source) or source.is_relative_to(destination):
            raise ValueError("Runtime output must not overlap an input")
    return destination


def copy_runtime(
    spec: RuntimeCopy, python_root: Path, expected: dict[str, object]
) -> tuple[Path, ...]:
    python_root = require_separate_destination(spec, python_root)
    python_root.mkdir()
    for source in spec.packages:
        shutil.copytree(source, python_root / source.name, symlinks=True)
    actual = {
        source.name: {
            "source": str(source),
            "inventory": _tree_inventory(python_root / source.name),
        }
        for source in spec.packages
    }
    if actual != expected["packages"]:
        raise ValueError("Copied runtime packages differ from the input snapshot")
    for source, relative in spec.overlays:
        target = python_root / relative
        if (
            target.resolve(strict=True) != target
            or not target.is_relative_to(python_root)
            or not target.is_file()
        ):
            raise ValueError(
                "Replacement must have an existing canonical package destination"
            )
        shutil.copy2(source, target)
        if file_hash(target) != file_hash(source):
            raise ValueError("Copied replacement differs from its input")
    if snapshot_runtime_inputs(spec) != expected:
        raise ValueError("Runtime inputs changed during staging")
    frameworks = tuple(
        python_root / f"PySide6/Qt/lib/{name}.framework/Versions/A/{name}"
        for name in QT_LIBRARIES
    )
    plugins = tuple(
        python_root / "PySide6/Qt/plugins/platforms" / name
        for name in ("libqcocoa.dylib", "libqoffscreen.dylib")
    )
    return frameworks + plugins
