"""Describe a completed private stage for explicit source-app startup."""

import argparse
import re
from pathlib import Path
from typing import cast

from cryoopt.gui.cocoa_manifest import QT_VERSION, QTBASE_REVISION
from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES, load_runtime_manifest
from cryoopt.gui.qt_runtime_records import read_json
from tools.desktop.build_inventory import bundle_inventory, file_hash, write_json

_FRAMEWORK = re.compile(r"PySide6/Qt/lib/(Qt[A-Za-z0-9]+)\.framework/Versions/A/\1")
_BINDING = re.compile(r"PySide6/(Qt[A-Za-z0-9]+)\.abi3\.so")


def _read(path: Path) -> dict[str, object]:
    return _object(read_json(path, 8 * 1024 * 1024))


def _object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Expected a staging record object")
    return cast(dict[str, object], value)


def _staged_inputs(root: Path) -> tuple[dict[str, object], list[dict[str, object]]]:
    stage = _read(root / "stage.json")
    for name, expected in (
        ("schema_version", 1),
        ("status", "staged_not_runtime_verified"),
        ("platform", "darwin"),
        ("architecture", "arm64"),
        ("required_qt_version", QT_VERSION),
        ("python_path", "python"),
    ):
        if type(stage.get(name)) is not type(expected) or stage[name] != expected:
            raise ValueError(f"Unexpected staged runtime {name}")
    for key, filename in (
        ("input_record", "stage-inputs.json"),
        ("inventory", "stage-files.json"),
    ):
        path = root / filename
        if path.resolve(strict=True) != path or stage.get(key) != {
            "path": filename,
            "sha256": file_hash(path),
        }:
            raise ValueError(f"Staging {key} differs from its completion record")
    inputs = _read(root / "stage-inputs.json")
    if type(inputs.get("schema_version")) is not int or inputs["schema_version"] != 1:
        raise ValueError("Unsupported staging input schema")
    if inputs.get("source_revision") != QTBASE_REVISION:
        raise ValueError("Unexpected staging Qt source revision")
    chain = inputs.get("patches")
    if not isinstance(chain, list) or len(chain) != len(PATCH_NAMES):
        raise ValueError("Incomplete staging patch chain")
    patches: list[dict[str, object]] = []
    for item, name in zip(chain, PATCH_NAMES, strict=True):
        record = _object(item)
        if record.get("name") != name:
            raise ValueError("Incorrect staging patch order")
        patches.append({"name": name, "sha256": record.get("sha256")})
    return stage, patches


def _providers(files: dict[str, object]) -> dict[str, dict[str, object]]:
    groups: dict[str, dict[str, object]] = {
        "frameworks": {},
        "bindings": {},
        "plugins": {},
    }
    for relative, value in files.items():
        item = _object(value)
        record = {"path": f"python/{relative}", "sha256": item.get("sha256")}
        if match := _FRAMEWORK.fullmatch(relative):
            groups["frameworks"][match[1]] = record
        elif match := _BINDING.fullmatch(relative):
            groups["bindings"][f"PySide6.{match[1]}"] = record
        elif relative == "shiboken6/Shiboken.abi3.so":
            groups["bindings"]["shiboken6.Shiboken"] = record
    for name in ("cocoa", "offscreen"):
        relative = f"PySide6/Qt/plugins/platforms/libq{name}.dylib"
        item = _object(files.get(relative))
        groups["plugins"][name] = {
            "path": f"python/{relative}",
            "sha256": item.get("sha256"),
        }
    return groups


def emit_source_manifest(stage_root: Path) -> Path:
    root = stage_root.resolve(strict=True)
    result, inventory_path = root / "qt-runtime.json", root / "qt-runtime-files.json"
    pending = root / "qt-runtime.pending.json"
    if any(
        path.exists() or path.is_symlink() for path in (result, inventory_path, pending)
    ):
        raise ValueError("Runtime startup records already exist; preserve them")
    stage, patches = _staged_inputs(root)
    recorded = _read(root / "stage-files.json")
    actual = bundle_inventory(root / "python")
    if recorded != actual:
        raise ValueError("Private runtime differs from its completed staging inventory")
    files = _object(actual["files"])
    providers = _providers(files)
    overlays = [
        _object(providers["frameworks"][name])
        for name in ("QtCore", "QtGui", "QtWidgets")
    ] + [_object(value) for value in providers["plugins"].values()]
    if stage.get("providers") != {item["path"]: item["sha256"] for item in overlays}:
        raise ValueError("Staging native provider identities differ from the inventory")
    write_json(
        inventory_path,
        {
            "bytes": actual["bytes"],
            "files": {f"python/{k}": v for k, v in files.items()},
        },
    )
    write_json(
        pending,
        {
            "schema_version": 1,
            "layout": "source",
            "platform": "darwin",
            "architecture": "arm64",
            "qt_version": QT_VERSION,
            "pyside_version": QT_VERSION,
            "source_revision": QTBASE_REVISION,
            "patches": patches,
            "python_root": "python",
            "inventory": {
                "path": inventory_path.name,
                "sha256": file_hash(inventory_path),
            },
            **providers,
        },
    )
    # A record is usable only if the same parser used at startup accepts it.
    load_runtime_manifest(pending)
    if bundle_inventory(root / "python") != recorded:
        raise ValueError("Private runtime changed while recording startup inputs")
    write_json(result, read_json(pending, 128 * 1024))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    arguments = parser.parse_args()
    print(emit_source_manifest(arguments.stage))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
