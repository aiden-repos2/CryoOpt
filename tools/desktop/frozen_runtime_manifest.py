"""Emit startup records for audited, post-PyInstaller native Qt outputs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING, cast

from cryoopt.gui.cocoa_manifest import QT_VERSION, QTBASE_REVISION
from cryoopt.gui.qt_runtime_manifest import RuntimeManifest, load_runtime_manifest
from cryoopt.gui.qt_runtime_records import (
    FROZEN_MANIFEST_RELATIVE,
    QtRuntimeError,
    read_json,
    runtime_file_sha256,
)
from tools.desktop.build_inventory import write_json
from tools.desktop.frozen_runtime_audit import audit_path, read_bundle_audit
from tools.desktop.frozen_runtime_inventory import runtime_inventory

if TYPE_CHECKING:
    from tools.desktop.matched_build import MatchedBuildInput

_FRAMEWORK = re.compile(
    r"Frameworks/PySide6/Qt/lib/(Qt[A-Za-z0-9]+)\.framework/Versions/A/\1"
)
_BINDING = re.compile(r"Frameworks/PySide6/(Qt[A-Za-z0-9]+)\.abi3\.so")


def _signing_record(name: str, entries: dict[str, dict[str, object]]) -> bool:
    suffix = "/_CodeSignature/CodeResources"
    if not name.endswith(suffix):
        return False
    parent = name.removesuffix(suffix)
    if match := re.fullmatch(
        r"Frameworks/PySide6/Qt/lib/(Qt[A-Za-z0-9]+)\.framework/Versions/A", parent
    ):
        native = entries.get(f"{parent}/{match[1]}", {})
        return native.get("typecode") in {"BINARY", "EXTENSION"}
    helper = (
        "Frameworks/PySide6/Qt/lib/QtWebEngineCore.framework/Versions/A/Helpers/"
        "QtWebEngineProcess.app/Contents"
    )
    return parent == helper and entries.get(
        f"{helper}/MacOS/QtWebEngineProcess", {}
    ).get("typecode") in {"BINARY", "EXTENSION"}


def _verify_outputs(
    root: Path, entries: list[dict[str, object]], files: dict[str, dict[str, object]]
) -> list[str]:
    indexed = {str(item["destination"]): item for item in entries}
    generated: list[str] = []
    for name, output in files.items():
        item = indexed.get(name)
        if _signing_record(name, indexed) and set(output) == {"sha256", "bytes"}:
            generated.append(name)
            continue
        if item is None:
            raise QtRuntimeError(f"Frozen runtime file has no collection audit: {name}")
        if item["typecode"] == "SYMLINK":
            if output != {"symlink": item["target"]}:
                raise QtRuntimeError(
                    f"Frozen runtime link differs from its audit: {name}"
                )
        elif (
            set(output) != {"sha256", "bytes"}
            or (root / name).resolve(strict=True) != root / name
            or (item["typecode"] == "DATA" and output["sha256"] != item["sha256"])
        ):
            raise QtRuntimeError(
                f"Frozen runtime output differs from its audit: {name}"
            )
    if not indexed.keys() <= files.keys():
        raise QtRuntimeError("Frozen runtime is missing audited collection outputs")
    return generated


def _providers(
    files: dict[str, dict[str, object]],
    entries: list[dict[str, object]],
    source: RuntimeManifest,
) -> dict[str, dict[str, object]]:
    groups: dict[str, dict[str, object]] = {
        "frameworks": {},
        "bindings": {},
        "plugins": {},
    }
    origins = {str(item["destination"]): item for item in entries}
    for path, item in files.items():
        group, name = "", ""
        if match := _FRAMEWORK.fullmatch(path):
            group, name = "frameworks", match[1]
        elif match := _BINDING.fullmatch(path):
            group, name = "bindings", f"PySide6.{match[1]}"
        elif path == "Frameworks/shiboken6/Shiboken.abi3.so":
            group, name = "bindings", "shiboken6.Shiboken"
        else:
            for plugin in ("cocoa", "offscreen"):
                if (
                    path
                    == f"Frameworks/PySide6/Qt/plugins/platforms/libq{plugin}.dylib"
                ):
                    group, name = "plugins", plugin
        if not group:
            continue
        expected = dict(getattr(source, group)).get(name)
        origin = origins.get(path, {})
        if (
            expected is None
            or origin.get("source") != str(expected.path)
            or origin.get("sha256") != expected.sha256
            or origin.get("typecode") not in {"BINARY", "EXTENSION"}
            or set(item) != {"sha256", "bytes"}
        ):
            raise QtRuntimeError(
                f"Frozen provider has the wrong audited source: {name}"
            )
        groups[group][name] = {"path": path, "sha256": item["sha256"]}
    return groups


def emit_frozen_manifest(bundle: Path, context: MatchedBuildInput) -> Path:
    root = bundle.resolve(strict=True) / "Contents"
    if root.resolve(strict=True) != root or not root.is_dir():
        raise QtRuntimeError("Frozen Contents must be a real directory")
    records = root / Path(FROZEN_MANIFEST_RELATIVE).parent
    names = (
        "qt-runtime.json",
        "qt-runtime-files.json",
        "qt-runtime.pending.json",
        "qt-runtime-build.json",
    )
    if any((root / name).exists() or (root / name).is_symlink() for name in names):
        raise QtRuntimeError("Root-level runtime records require a fresh bundle")
    if any(
        (records / name).exists() or (records / name).is_symlink() for name in names
    ):
        raise QtRuntimeError("Frozen runtime records already exist; preserve them")
    entries, metadata = read_bundle_audit(context)
    audit_hash = runtime_file_sha256(audit_path(context, final=True))
    inventory = runtime_inventory(root, metadata)
    files = cast(dict[str, dict[str, object]], inventory["files"])
    generated = _verify_outputs(root, entries, files)
    providers = _providers(files, entries, context.manifest)
    inventory_path, pending = records / names[1], records / names[2]
    write_json(inventory_path, inventory)
    write_json(
        pending,
        {
            "schema_version": 1,
            "layout": "frozen",
            "platform": "darwin",
            "architecture": "arm64",
            "qt_version": QT_VERSION,
            "pyside_version": QT_VERSION,
            "source_revision": QTBASE_REVISION,
            "patches": [
                {"name": name, "sha256": digest}
                for name, digest in context.manifest.patches
            ],
            "python_root": "Frameworks",
            "inventory": {
                "path": inventory_path.relative_to(root).as_posix(),
                "sha256": runtime_file_sha256(inventory_path),
            },
            **providers,
        },
    )
    load_runtime_manifest(pending)
    if (
        runtime_inventory(root, metadata) != inventory
        or read_bundle_audit(context) != (entries, metadata)
        or runtime_file_sha256(audit_path(context, final=True)) != audit_hash
    ):
        raise QtRuntimeError("Frozen runtime changed while recording startup inputs")
    write_json(
        records / names[3],
        {
            "schema_version": 1,
            "status": "collected_not_runtime_verified",
            "original_manifest": {
                "path": str(context.original_manifest_path),
                "sha256": context.original_manifest_sha256,
            },
            "build_manifest": {
                "path": str(context.manifest_path),
                "sha256": runtime_file_sha256(context.manifest_path),
            },
            "collection_audit": {
                "path": str(audit_path(context, final=True)),
                "sha256": audit_hash,
            },
            "collected_inputs": entries,
            "generated_signing_metadata": generated,
            "output_inventory": {
                "path": inventory_path.relative_to(root).as_posix(),
                "sha256": runtime_file_sha256(inventory_path),
            },
        },
    )
    result = root / FROZEN_MANIFEST_RELATIVE
    write_json(result, read_json(pending, 128 * 1024))
    load_runtime_manifest(result)
    return result
