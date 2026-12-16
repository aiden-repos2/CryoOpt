"""Associate and copy source-attribution notices before matched-bundle signing."""

import json
from dataclasses import dataclass
from pathlib import Path

from cryoopt.gui.cocoa_manifest import QT_VERSION
from cryoopt.gui.qt_runtime_records import decode_json
from tools.desktop.build_inventory import write_json
from tools.desktop.matched_build import MatchedBuildInput
from tools.desktop.qtbase_bundle_snapshot import (
    ASSOCIATION_LIMIT,
    INVENTORY_LIMIT,
    FileSet,
    canonical,
    digest,
    inventory_files,
    read_payload,
    snapshot,
)
from tools.desktop.qtbase_notices import collect_qtbase_notices, portable_inventory

_TARGET = "Contents/Resources/cryoopt-notices/qtbase"


@dataclass(frozen=True)
class QtBaseSupplement:
    root: Path
    files: FileSet
    record_path: Path
    record_sha256: str


def _fresh(path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"QtBase notice output already exists: {path}")


def _runtime_association(context: MatchedBuildInput) -> dict[str, object]:
    records: dict[str, object] = {}
    for name, path, expected in (
        (
            "original_manifest",
            context.original_manifest_path,
            context.original_manifest_sha256,
        ),
        ("build_manifest", context.manifest_path, context.original_manifest_sha256),
        (
            "runtime_inventory",
            context.manifest.inventory.path,
            context.manifest.inventory.sha256,
        ),
    ):
        canonical(path)
        limit = 8 * 1024 * 1024 if name == "runtime_inventory" else ASSOCIATION_LIMIT
        if digest(read_payload(path, limit)) != expected:
            raise ValueError(
                "Selected Qt runtime record changed before notice association"
            )
        records[name] = {"path": str(path), "sha256": expected}
    return records


def prepare_qtbase_notices(
    source: Path | None, output: Path, context: MatchedBuildInput
) -> QtBaseSupplement | None:
    canonical(output, directory=True)
    record_path = output / "qtbase-notices.json"
    root = output / "qtbase-notices"
    _fresh(record_path)
    _fresh(root)
    if source is None:
        write_json(
            record_path,
            {"schema_version": 1, "status": "not_supplied", "source": None},
        )
        return None
    runtime = _runtime_association(context)
    inventory = collect_qtbase_notices(source, root)
    if inventory.get("version") != QT_VERSION:
        raise ValueError(
            "QtBase notice source version differs from selected Qt runtime"
        )
    if (
        inventory.get("scope") != "qtbase_source_attribution_superset"
        or inventory.get("status") not in {"collected", "partial"}
        or type(inventory.get("schema_version")) is not int
        or inventory["schema_version"] != 1
    ):
        raise ValueError("Invalid QtBase notice collection record")
    payload = read_payload(root / "inventory.json", INVENTORY_LIMIT)
    if decode_json(payload) != inventory:
        raise ValueError("QtBase notice returned and written inventories differ")
    files = (
        *inventory_files(inventory),
        ("inventory.json", digest(payload), len(payload)),
    )
    snapshot(root, files)
    if _runtime_association(context) != runtime:
        raise ValueError("Selected Qt runtime changed during notice collection")
    association = {
        "schema_version": 1,
        "status": "supplied",
        "scope": "source_attribution_packaging_association",
        "source": inventory["source_root"],
        "qt_version": QT_VERSION,
        "collection_status": inventory["status"],
        "inventory": {"path": "inventory.json", "sha256": digest(payload)},
        "runtime": runtime,
        "limitations": [
            "Version and packaging selection association only, "
            "not compiled-source lineage.",
            "Collection status does not establish redistribution compliance.",
            "Complete source archive, rebuild inputs and other Qt module coverage "
            "are separate.",
        ],
    }
    write_json(root / "association.json", association)
    association_bytes = read_payload(root / "association.json", ASSOCIATION_LIMIT)
    files += (("association.json", digest(association_bytes), len(association_bytes)),)
    snapshot(root, files)
    with record_path.open("xb") as stream:
        stream.write(association_bytes)
    return QtBaseSupplement(root, files, record_path, digest(association_bytes))


def _prepared(supplement: QtBaseSupplement) -> dict[str, bytes]:
    if digest(read_payload(supplement.record_path, ASSOCIATION_LIMIT)) != (
        supplement.record_sha256
    ):
        raise ValueError("QtBase notice association record changed")
    payloads = snapshot(supplement.root, supplement.files)
    inventory = portable_inventory(payloads["inventory.json"])
    payloads["inventory.json"] = (
        json.dumps(inventory, indent=2, sort_keys=True) + "\n"
    ).encode()
    record = json.loads(payloads["association.json"])
    record.pop("source")
    for item in record["runtime"].values():
        item.pop("path")
    record["inventory"]["sha256"] = digest(payloads["inventory.json"])
    payloads["association.json"] = (
        json.dumps(record, indent=2, sort_keys=True) + "\n"
    ).encode()
    return payloads


def _target(bundle: Path) -> Path:
    target = bundle / _TARGET
    canonical(bundle, directory=True)
    canonical(target.parent, directory=True)
    return target


def add_qtbase_notices(bundle: Path, supplement: QtBaseSupplement | None) -> None:
    if supplement is None:
        return
    target = _target(bundle)
    _fresh(target)
    payloads = _prepared(supplement)
    target.mkdir()
    for name, payload in payloads.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(payload)
    verify_qtbase_notices(bundle, supplement)


def verify_qtbase_notices(bundle: Path, supplement: QtBaseSupplement | None) -> None:
    if supplement is not None:
        files = tuple(
            (name, digest(data), len(data))
            for name, data in _prepared(supplement).items()
        )
        snapshot(_target(bundle), files)
