"""Associate the five rebuilt inputs with the selected relocated runtime."""

from pathlib import Path

from cryoopt.gui.qt_runtime_manifest import PATCH_NAMES, load_runtime_manifest
from cryoopt.gui.qt_runtime_records import read_inventory
from tools.desktop.qtbase_source_kit_records import (
    FileSnapshot,
    SourceKitInputs,
    snapshot,
)
from tools.desktop.runtime_manifest import _object, _read, _staged_inputs


def raw_providers(inputs: SourceKitInputs) -> dict[str, Path]:
    return {
        **{
            f"PySide6/Qt/lib/{name}.framework/Versions/A/{name}": inputs.upstream_build
            / f"lib/{name}.framework/Versions/A/{name}"
            for name in ("QtCore", "QtGui", "QtWidgets")
        },
        "PySide6/Qt/plugins/platforms/libqcocoa.dylib": inputs.cocoa_build
        / "plugins/platforms/libqcocoa.dylib",
        "PySide6/Qt/plugins/platforms/libqoffscreen.dylib": inputs.upstream_build
        / "plugins/platforms/libqoffscreen.dylib",
    }


def verify_stage(
    inputs: SourceKitInputs,
) -> tuple[list[dict[str, object]], list[FileSnapshot], list[dict[str, object]]]:
    root = inputs.stage
    stage, patches = _staged_inputs(root)
    manifest = load_runtime_manifest(root / "qt-runtime.json")
    if (
        manifest.layout != "source"
        or manifest.inventory.path != root / "qt-runtime-files.json"
    ):
        raise ValueError("Source-kit requires final source-layout startup records")
    chain = [{"name": name, "sha256": digest} for name, digest in manifest.patches]
    if chain != patches:
        raise ValueError("Source-kit startup and staging patch chains differ")
    recorded_inputs = _read(root / "stage-inputs.json")
    original_chain = recorded_inputs["patches"]
    assert isinstance(original_chain, list)  # _staged_inputs validated its structure.
    for name, expected, original in zip(
        PATCH_NAMES, patches, original_chain, strict=True
    ):
        patch = snapshot(inputs.patch_project / name)
        if expected["sha256"] != patch.sha256 or _object(original).get("source") != str(
            patch.path
        ):
            raise ValueError(
                f"Source-kit patch differs from the selected stage: {name}"
            )
    inventory = _read(root / "stage-files.json")
    startup_files = read_inventory(manifest.inventory, root / "qt-runtime.json")
    stage_files = _object(inventory.get("files"))
    prefixed_files = {f"python/{name}": value for name, value in stage_files.items()}
    startup_bytes = _read(manifest.inventory.path).get("bytes")
    if prefixed_files != startup_files or inventory.get("bytes") != startup_bytes:
        raise ValueError("Source-kit stage and startup inventories differ")
    overlays = _object(_object(recorded_inputs.get("runtime_inputs")).get("overlays"))
    providers = raw_providers(inputs)
    relocated = stage.get("relocation")
    if not isinstance(relocated, list) or len(relocated) != len(providers):
        raise ValueError("Source-kit requires five relocation records")
    relocation = {_object(item).get("path"): _object(item) for item in relocated}
    paths = {f"python/{name}" for name in providers}
    if set(relocation) != paths or set(_object(stage.get("providers"))) != paths:
        raise ValueError("Source-kit relocation/provider paths differ")
    associations: list[dict[str, object]] = []
    observed: list[FileSnapshot] = []
    for relative, raw in providers.items():
        original, selected = snapshot(raw), snapshot(root / "python" / relative)
        path = f"python/{relative}"
        overlay = {"source": str(raw), "sha256": original.sha256}
        if overlays.get(relative) != overlay:
            raise ValueError(
                f"Source-kit raw provider differs from overlay: {relative}"
            )
        record = relocation[path]
        if (
            record.get("input_sha256") != original.sha256
            or record.get("output_sha256") != selected.sha256
            or _object(stage["providers"])[path] != selected.sha256
            or stage_files.get(relative)
            != {"sha256": selected.sha256, "bytes": selected.size}
        ):
            raise ValueError(
                f"Source-kit provider relocation chain differs: {relative}"
            )
        observed.extend((original, selected))
        associations.append(
            {
                "stage_path": path,
                "raw": original.record(),
                "staged": selected.record(),
                "relocation": record,
            }
        )
    return associations, observed, patches
