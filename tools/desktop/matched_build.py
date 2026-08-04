"""Make and select a verified private runtime copy for one frozen build."""

import importlib
import platform
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from cryoopt.gui.qt_runtime_manifest import (
    QtRuntimeError,
    RuntimeManifest,
    load_runtime_manifest,
)
from cryoopt.gui.qt_runtime_records import digest_string, object_fields, read_json
from tools.desktop.build_inventory import file_hash, write_json
from tools.desktop.matched_build_checks import (
    reject_imported_bindings,
    runtime_metadata,
    selected_origins,
    verify_runtime_tree,
)


@dataclass(frozen=True)
class MatchedBuildInput:
    original_manifest_path: Path
    original_manifest_sha256: str
    manifest_path: Path
    manifest: RuntimeManifest


def _require_native_host() -> None:
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise QtRuntimeError("Matched builds require native macOS ARM64")


def prepare_matched_build(path: Path, output: Path) -> MatchedBuildInput:
    _require_native_host()
    original_path = path.resolve(strict=True)
    original_hash = file_hash(original_path)
    original = load_runtime_manifest(original_path)
    if original.layout != "source":
        raise QtRuntimeError("Matched builds require a source-layout runtime")
    expected = verify_runtime_tree(original, original_path)
    runtime_metadata(original.python_root)
    destination = output / "runtime"
    if destination.is_symlink() or destination.exists():
        raise ValueError("Preserve the existing build runtime destination")
    destination = destination.resolve()
    if destination.is_relative_to(original.root) or original.root.is_relative_to(
        destination
    ):
        raise ValueError("Build runtime output must not overlap its input")
    destination.mkdir(parents=True, exist_ok=False)
    shutil.copytree(original.python_root, destination / "python", symlinks=True)
    inventory = destination / original.inventory.path.relative_to(original.root)
    inventory.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(original.inventory.path, inventory)
    copied_path = destination / "qt-runtime.json"
    shutil.copy2(original_path, copied_path)
    copied = load_runtime_manifest(copied_path)
    if verify_runtime_tree(copied, copied_path) != expected:
        raise QtRuntimeError("Build runtime copy differs from the selected input")
    if (
        file_hash(original_path) != original_hash
        or file_hash(copied_path) != original_hash
        or verify_runtime_tree(original, original_path) != expected
    ):
        raise QtRuntimeError("Selected runtime changed while copying")
    return MatchedBuildInput(original_path, original_hash, copied_path, copied)


def verify_build_input(context: MatchedBuildInput) -> dict[str, dict[str, object]]:
    _require_native_host()
    if file_hash(context.manifest_path) != context.original_manifest_sha256:
        raise QtRuntimeError("Build-copy manifest changed")
    current = load_runtime_manifest(context.manifest_path)
    if current != context.manifest or current.layout != "source":
        raise QtRuntimeError("Build runtime selection changed")
    return verify_runtime_tree(current, context.manifest_path)


def select_build_runtime(context: MatchedBuildInput) -> dict[str, object]:
    reject_imported_bindings()
    verify_build_input(context)
    original = sys.path[:]
    try:
        selected = str(context.manifest.python_root)
        sys.path[:] = [selected, *(item for item in original if item != selected)]
        importlib.invalidate_caches()
        return selected_origins(context.manifest.python_root)
    except (ImportError, OSError, ValueError, RuntimeError):
        sys.path[:] = original
        importlib.invalidate_caches()
        raise


def write_build_record(context: MatchedBuildInput, path: Path) -> None:
    verify_build_input(context)
    write_json(
        path,
        {
            "schema_version": 1,
            "original_manifest_path": str(context.original_manifest_path),
            "original_manifest_sha256": context.original_manifest_sha256,
            "manifest_path": str(context.manifest_path),
            "manifest_sha256": file_hash(context.manifest_path),
        },
    )


def load_build_record(path: Path) -> MatchedBuildInput:
    record = object_fields(
        read_json(path, 128 * 1024),
        {
            "schema_version",
            "original_manifest_path",
            "original_manifest_sha256",
            "manifest_path",
            "manifest_sha256",
        },
        "Matched build record",
    )
    if type(record["schema_version"]) is not int or record["schema_version"] != 1:
        raise QtRuntimeError("Unsupported matched build record")
    paths: list[Path] = []
    for key in ("original_manifest_path", "manifest_path"):
        value = record[key]
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise QtRuntimeError("Build record paths must be absolute")
        paths.append(Path(value))
    original, copied = paths
    digest = digest_string(record["original_manifest_sha256"])
    if digest_string(record["manifest_sha256"]) != digest:
        raise QtRuntimeError("Build record manifest identities differ")
    if copied.name != "qt-runtime.json" or copied.parent.name != "runtime":
        raise QtRuntimeError("Build record must select its build-owned runtime copy")
    if copied.resolve(strict=True) != copied:
        raise QtRuntimeError("Build record runtime path must be canonical")
    if copied.parent.parent != path.resolve(strict=True).parent:
        raise QtRuntimeError("Build record runtime is outside its build directory")
    context = MatchedBuildInput(original, digest, copied, load_runtime_manifest(copied))
    verify_build_input(context)
    return context
