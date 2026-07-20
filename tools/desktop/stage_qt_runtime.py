"""Prepare a private matched Qt copy; never modify installed Python providers."""

import argparse
import platform
import sys
from pathlib import Path

from cryoopt.gui.cocoa_manifest import QT_VERSION, QTBASE_REVISION
from tools.desktop.build_inventory import bundle_inventory, file_hash, write_json
from tools.desktop.qt_runtime_relocation import relocate_providers
from tools.desktop.qt_runtime_staging import (
    copy_runtime,
    prepare_runtime_copy,
    require_separate_destination,
    snapshot_runtime_inputs,
)

_PATCH_NAMES = (
    "qt-6.11.2-cocoa-borrowed-id.patch",
    "qt-6.11.2-tree-read-mapping.patch",
    "qt-6.11.2-tree-cache-identity.patch",
    "qt-6.11.2-tree-selection-actions.patch",
    "qt-6.11.2-tree-selection-events.patch",
    "qt-6.11.2-cocoa-tree-parent.patch",
)


def stage_runtime(
    site_packages: Path,
    libraries: Path,
    cocoa: Path,
    offscreen: Path,
    destination: Path,
    patches: tuple[Path, ...],
) -> Path:
    if tuple(path.name for path in patches) != _PATCH_NAMES:
        raise ValueError("Provide the complete ordered Qt repair patch chain")
    patch_records = [
        {
            "name": path.name,
            "source": str(path.resolve(strict=True)),
            "sha256": file_hash(path),
        }
        for path in patches
    ]
    spec = prepare_runtime_copy(site_packages, libraries, cocoa, offscreen)
    destination = require_separate_destination(spec, destination)
    for path in patches:
        if path.resolve().is_relative_to(destination):
            raise ValueError("Runtime output overlaps a patch input")
    inputs = snapshot_runtime_inputs(spec)
    destination.mkdir(parents=True, exist_ok=False)
    write_json(
        destination / "stage-inputs.json",
        {
            "schema_version": 1,
            "source_revision": QTBASE_REVISION,
            "patches": patch_records,
            "runtime_inputs": inputs,
        },
    )
    providers = copy_runtime(spec, destination / "python", inputs)
    relocation = relocate_providers(destination, providers)
    if snapshot_runtime_inputs(spec) != inputs:
        raise ValueError("Runtime inputs changed during relocation")
    if any(
        file_hash(Path(record["source"])) != record["sha256"]
        for record in patch_records
    ):
        raise ValueError("Repair patch inputs changed during staging")
    inventory = bundle_inventory(destination / "python")
    write_json(destination / "stage-files.json", inventory)
    result = destination / "stage.json"
    write_json(
        result,
        {
            "schema_version": 1,
            "status": "staged_not_runtime_verified",
            "platform": "darwin",
            "architecture": "arm64",
            "required_qt_version": QT_VERSION,
            "python_path": "python",
            "input_record": {
                "path": "stage-inputs.json",
                "sha256": file_hash(destination / "stage-inputs.json"),
            },
            "inventory": {
                "path": "stage-files.json",
                "sha256": file_hash(destination / "stage-files.json"),
            },
            "providers": {
                path.relative_to(destination).as_posix(): file_hash(path)
                for path in providers
            },
            "relocation": relocation,
        },
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-packages", required=True, type=Path)
    parser.add_argument("--libraries", required=True, type=Path)
    parser.add_argument("--cocoa", required=True, type=Path)
    parser.add_argument("--offscreen", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    if sys.platform != "darwin" or platform.machine() != "arm64":
        parser.error("stage this pinned runtime on native macOS ARM64")
    patches = Path(__file__).with_name("qt_patches")
    result = stage_runtime(
        arguments.site_packages,
        arguments.libraries,
        arguments.cocoa,
        arguments.offscreen,
        arguments.output,
        tuple(patches / name for name in _PATCH_NAMES),
    )
    print(f"Prepared {result}; source/frozen runtime verification is still required.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
