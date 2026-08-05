"""Inventory only the collected Qt runtime, without following directory links."""

from pathlib import Path

from cryoopt.gui.qt_runtime_records import (
    BINARY_LIMIT,
    FROZEN_MANIFEST_RELATIVE,
    INVENTORY_ENTRIES,
    QtRuntimeError,
    relative_name,
    runtime_file_sha256,
)
from tools.desktop.frozen_runtime_links import (
    check_loader_alias,
    loader_alias_target,
    runtime_path,
)


def runtime_inventory(root: Path, metadata: tuple[str, ...]) -> dict[str, object]:
    files: dict[str, object] = {}
    total = 0

    def visit(path: Path) -> None:
        nonlocal total
        name = relative_name(path.relative_to(root).as_posix())
        check_loader_alias(root, path)
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root) or not runtime_path(
            resolved.relative_to(root).as_posix(), metadata
        ):
            raise QtRuntimeError(f"Frozen runtime link leaves its runtime: {name}")
        if path.is_symlink():
            target = relative_name(path.readlink().as_posix(), link=True)
            files[name] = {"symlink": target}
        elif path.is_dir():
            for child in sorted(path.iterdir()):
                visit(child)
            return
        elif path.is_file():
            size = path.stat().st_size
            if size > BINARY_LIMIT:
                raise QtRuntimeError(f"Oversized frozen runtime file: {name}")
            files[name] = {"sha256": runtime_file_sha256(path), "bytes": size}
            total += size
        else:
            raise QtRuntimeError(f"Unsupported frozen runtime entry: {name}")
        if len(files) > INVENTORY_ENTRIES:
            raise QtRuntimeError("Frozen runtime inventory exceeds its entry limit")

    for base in ("Frameworks", "Resources"):
        directory = root / base
        if directory.resolve(strict=True) != directory or not directory.is_dir():
            raise QtRuntimeError(f"Frozen {base} must be a real directory")
        for child in directory.iterdir():
            if loader_alias_target(child.relative_to(root).as_posix()) is not None:
                visit(child)
            if (
                child.name.lower().startswith(("pyside", "shiboken"))
                and child.name.endswith(".dist-info")
                and child.name not in metadata
            ):
                raise QtRuntimeError("Frozen runtime has unexpected Qt metadata")
        for name in ("PySide6", "shiboken6", *metadata):
            path = directory / name
            if path.exists() or path.is_symlink():
                visit(path)
    for name in metadata:
        path = root / "Frameworks" / name / "METADATA"
        if not path.is_file() or not path.resolve(strict=True).is_relative_to(root):
            raise QtRuntimeError(f"Frozen distribution metadata is missing: {name}")
    return {"files": files, "bytes": total}


def bundle_runtime_inventory(bundle: Path) -> dict[str, object]:
    """Recheck the entire recorded runtime after the outer application's seal."""
    from cryoopt.gui.qt_runtime_manifest import load_runtime_manifest
    from cryoopt.gui.qt_runtime_records import read_inventory

    root = bundle.resolve(strict=True) / "Contents"
    path = root / FROZEN_MANIFEST_RELATIVE
    manifest = load_runtime_manifest(path)
    if manifest.layout != "frozen":
        raise QtRuntimeError("Expected a frozen runtime for bundle verification")
    files = read_inventory(manifest.inventory, path, root=manifest.root)
    metadata = tuple(
        sorted(
            {
                Path(name).parts[1]
                for name in files
                if len(Path(name).parts) >= 2
                and Path(name).parts[1].endswith(".dist-info")
            }
        )
    )
    if len(metadata) != 4:
        raise QtRuntimeError("Frozen runtime requires four distribution metadata trees")
    return runtime_inventory(root, metadata)
