"""Collect a source-attribution superset for locally rebuilt QtBase providers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import cast

from tools.desktop.qtbase_notices_inputs import (
    METADATA_LIMIT,
    QtBaseInputs,
    confined,
    metadata_paths,
    reference_path,
)
from tools.desktop.qtbase_notices_metadata import (
    ENTRY_LIMIT,
    module_version,
    parse_attributions,
)


def _reference(
    inputs: QtBaseInputs,
    path: Path,
    field: str,
    value: str,
    missing: list[dict[str, object]],
    context: dict[str, object],
) -> dict[str, object]:
    relative = inputs.add(path, field)
    record: dict[str, object] = {
        "field": field,
        "value": value,
        "source_relative_path": path.relative_to(inputs.root).as_posix(),
    }
    status = (
        "missing"
        if relative is None
        else ("collected" if inputs.items[relative].payload.strip() else "empty")
    )
    record["status"] = status
    if status != "collected":
        missing.append({**context, **record})
    return record


def _entry(
    inputs: QtBaseInputs,
    metadata: Path,
    index: int,
    entry: dict[str, object],
    missing: list[dict[str, object]],
) -> dict[str, object]:
    context: dict[str, object] = {
        "file": metadata.relative_to(inputs.root).as_posix(),
        "index": index,
    }
    references: list[dict[str, object]] = []
    for field in ("LicenseFile", "LicenseFiles", "CopyrightFile"):
        value = entry.get(field)
        values = (
            value if isinstance(value, list) else ([] if value is None else [value])
        )
        for item in values:
            text = cast(str, item)
            path = reference_path(metadata.parent, text, inputs.root)
            references.append(_reference(inputs, path, field, text, missing, context))
    result: dict[str, object] = {**context, "metadata": entry, "references": references}
    if "LicenseFile" not in entry and "LicenseFiles" not in entry:
        license_id = cast(str, entry["LicenseId"])
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+-]*", license_id):
            value = f"LICENSES/{license_id}.txt"
            result["fallback"] = _reference(
                inputs,
                inputs.root / value,
                "license_id_fallback",
                value,
                missing,
                context,
            )
        else:
            absent = {
                **context,
                "status": "unresolved",
                "license_id": license_id,
                "field": "license_id_fallback",
            }
            result["fallback"] = absent
            missing.append(absent)
    return result


def collect_qtbase_notices(source: Path, destination: Path) -> dict[str, object]:
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(
            f"QtBase notice destination already exists: {destination}"
        )
    root = source.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("QtBase source must be a directory")
    if destination.resolve().is_relative_to(root):
        raise ValueError("QtBase notice output must not modify the source tree")
    inputs = QtBaseInputs(root)
    configuration = inputs.add(
        root / ".cmake.conf", "source_configuration", METADATA_LIMIT
    )
    if configuration is None:
        raise FileNotFoundError(root / ".cmake.conf")
    version = module_version(inputs.items[configuration].payload)
    missing: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []
    licenses = root / "LICENSES"
    confined(licenses, root)
    try:
        texts = sorted(licenses.iterdir())
    except FileNotFoundError:
        texts = []
    if not texts:
        missing.append({"source_relative_path": "LICENSES", "status": "missing"})
    for path in texts:
        _reference(inputs, path, "root_license", path.name, missing, {})

    entries: list[dict[str, object]] = []
    paths = metadata_paths(root)
    if not paths:
        missing.append(
            {"source_relative_path": "qt_attribution.json", "status": "missing"}
        )
    identities: set[str] = set()
    for path in paths:
        relative = inputs.add(path, "attribution_metadata", METADATA_LIMIT)
        if relative is None:
            raise FileNotFoundError(path)
        parsed, notices = parse_attributions(inputs.items[relative].payload, relative)
        warnings.extend(notices)
        for index, entry in enumerate(parsed):
            identity = cast(str, entry["Id"])
            if identity in identities:
                raise ValueError(f"Duplicate QtBase attribution identity: {identity}")
            identities.add(identity)
            entries.append(_entry(inputs, path, index, entry, missing))
            if len(entries) > ENTRY_LIMIT:
                raise ValueError("QtBase attribution set exceeds its entry limit")

    inputs.verify()
    inventory: dict[str, object] = {
        "schema_version": 1,
        "scope": "qtbase_source_attribution_superset",
        "source_root": str(root),
        "version": version,
        "status": "partial" if missing or warnings else "collected",
        "attribution_count": len(paths),
        "entry_count": len(entries),
        "entries": entries,
        "missing": missing,
        "warnings": warnings,
        "limitations": [
            "Source-attribution superset, not a compiled-component or shipping list.",
            "Full corresponding source, build records and patches are separate.",
            "QtWebEngine/Chromium and PySide/Shiboken coverage is separate.",
            "Collection status does not establish redistribution compliance.",
        ],
    }
    destination.mkdir(parents=True, exist_ok=False)
    inventory["files"] = inputs.copy(destination)
    with (destination / "inventory.json").open("x", encoding="utf-8") as stream:
        json.dump(
            inventory,
            stream,
            indent=2,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
        )
        stream.write("\n")
    return inventory


def portable_inventory(payload: bytes) -> dict[str, object]:
    """Keep source-relative references, hashes and original attribution metadata."""
    record = json.loads(payload)
    if not isinstance(record, dict):
        raise ValueError("Expected a QtBase inventory object")
    record.pop("source_root")
    for item in record["files"].values():
        item.pop("source_path")
        item.pop("resolved_source_path")
    return record
