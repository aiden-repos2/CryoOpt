"""Strict startup manifest for a private matched Qt runtime; never imports Qt."""

import re
from pathlib import Path

from cryoopt.gui.cocoa_manifest import QT_VERSION, QTBASE_REVISION
from cryoopt.gui.qt_runtime_records import (
    QtRuntimeError,
    RuntimeFile,
    RuntimeManifest,
    decode_json,
    digest_string,
    file_record,
    object_fields,
    read_bounded,
    read_inventory,
    runtime_file_sha256,
)

__all__ = [
    "PATCH_NAMES",
    "QtRuntimeError",
    "RuntimeFile",
    "RuntimeManifest",
    "load_runtime_manifest",
    "runtime_file_sha256",
]

PATCH_NAMES = (
    "qt-6.11.2-cocoa-borrowed-id.patch",
    "qt-6.11.2-tree-read-mapping.patch",
    "qt-6.11.2-tree-cache-identity.patch",
    "qt-6.11.2-tree-selection-actions.patch",
    "qt-6.11.2-tree-selection-events.patch",
    "qt-6.11.2-cocoa-tree-parent.patch",
    "qt-6.11.2-table-cache-lifetime.patch",
)
MANIFEST_LIMIT = 128 * 1024
_MODULE = re.compile(r"Qt[A-Za-z0-9]{1,94}")
_DIRECT = {"QtCore", "QtGui", "QtWidgets", "QtWebEngineCore", "QtWebEngineWidgets"}
_KEYS = {
    "schema_version",
    "layout",
    "platform",
    "architecture",
    "qt_version",
    "pyside_version",
    "source_revision",
    "patches",
    "python_root",
    "inventory",
    "frameworks",
    "bindings",
    "plugins",
}


def _patches(value: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, list) or len(value) != len(PATCH_NAMES):
        raise QtRuntimeError("Runtime requires the complete ordered patch records")
    patches: list[tuple[str, str]] = []
    for expected, item in zip(PATCH_NAMES, value, strict=True):
        record = object_fields(item, {"name", "sha256"}, "Runtime patch")
        if record["name"] != expected:
            raise QtRuntimeError("Runtime patches are missing or out of order")
        patches.append((expected, digest_string(record["sha256"])))
    return tuple(patches)


def _provider_path(name: str, group: str, python: str) -> str:
    if group == "frameworks" and _MODULE.fullmatch(name):
        return f"{python}/PySide6/Qt/lib/{name}.framework/Versions/A/{name}"
    if group == "bindings":
        if name == "shiboken6.Shiboken":
            return f"{python}/shiboken6/Shiboken.abi3.so"
        if name.startswith("PySide6.") and _MODULE.fullmatch(name[8:]):
            return f"{python}/PySide6/{name[8:]}.abi3.so"
    if group == "plugins" and name in {"cocoa", "offscreen"}:
        return f"{python}/PySide6/Qt/plugins/platforms/libq{name}.dylib"
    raise QtRuntimeError(f"Invalid runtime {group} provider name: {name}")


def _providers(
    value: object,
    group: str,
    root: Path,
    python: str,
    inventory: dict[str, dict[str, object]],
) -> tuple[tuple[str, RuntimeFile], ...]:
    required = {
        "frameworks": _DIRECT | {"QtDBus"},
        "bindings": {f"PySide6.{name}" for name in _DIRECT} | {"shiboken6.Shiboken"},
        "plugins": {"cocoa", "offscreen"},
    }[group]
    if not isinstance(value, dict) or not required.issubset(value):
        raise QtRuntimeError(f"Runtime {group} are missing required providers")
    result: list[tuple[str, RuntimeFile]] = []
    for name, item in sorted(value.items()):
        expected = _provider_path(name, group, python)
        record = object_fields(item, {"path", "sha256"}, "Runtime provider")
        if record["path"] != expected:
            raise QtRuntimeError(f"Unexpected package-relative provider path: {name}")
        provider = file_record(root, item)
        indexed = inventory.get(expected)
        if (
            indexed is None
            or set(indexed) != {"sha256", "bytes"}
            or indexed["sha256"] != provider.sha256
            or indexed["bytes"] != provider.path.stat().st_size
        ):
            raise QtRuntimeError(f"Runtime provider differs from its inventory: {name}")
        if runtime_file_sha256(provider.path) != provider.sha256:
            raise QtRuntimeError(f"Runtime provider SHA-256 mismatch: {name}")
        result.append((name, provider))
    return tuple(result)


def load_runtime_manifest(path: Path) -> RuntimeManifest:
    try:
        path = path.resolve(strict=True)
        record = object_fields(
            decode_json(read_bounded(path, MANIFEST_LIMIT)), _KEYS, "Runtime manifest"
        )
        if type(record["schema_version"]) is not int or record["schema_version"] != 1:
            raise QtRuntimeError("Unsupported runtime manifest schema_version")
        for key, expected in (
            ("platform", "darwin"),
            ("architecture", "arm64"),
            ("qt_version", QT_VERSION),
            ("pyside_version", QT_VERSION),
            ("source_revision", QTBASE_REVISION),
        ):
            if record[key] != expected:
                raise QtRuntimeError(f"Runtime manifest requires {key}={expected}")
        layout = record["layout"]
        if not isinstance(layout, str) or layout not in {"source", "frozen"}:
            raise QtRuntimeError("Invalid runtime layout")
        python = "python" if layout == "source" else "Frameworks"
        if record["python_root"] != python:
            raise QtRuntimeError("Runtime python_root does not match its layout")
        root = path.parent
        if layout == "frozen":
            if root.name != "Resources":
                raise QtRuntimeError("Frozen runtime records must be in Resources")
            root = root.parent
        inventory_file = file_record(root, record["inventory"])
        if layout == "frozen" and not inventory_file.path.is_relative_to(path.parent):
            raise QtRuntimeError("Frozen runtime inventory must be in Resources")
        if inventory_file.path == path:
            raise QtRuntimeError("Runtime inventory cannot be its startup manifest")
        inventory = read_inventory(inventory_file, path, root=root)
        return RuntimeManifest(
            root,
            layout,
            root / python,
            inventory_file,
            _patches(record["patches"]),
            *(
                _providers(record[group], group, root, python, inventory)
                for group in ("frameworks", "bindings", "plugins")
            ),
        )
    except (OSError, RuntimeError) as error:
        raise QtRuntimeError(
            f"Cannot read confined runtime manifest/providers: {path}"
        ) from error
