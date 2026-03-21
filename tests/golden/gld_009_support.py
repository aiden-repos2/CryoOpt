import json
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.catalogs import (
    CatalogRecordEntry,
    CatalogRegistry,
    CatalogSnapshot,
)
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import CatalogManifestReference
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import ReviewDecision

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "examples/golden/gld_009/project.json"
CATALOG = ROOT / "examples/golden/gld_009/catalog.json"
CATALOG_HASH = f"sha256:{'9' * 64}"
RECORD_PATH = (
    "/scenarios/applicable-control/system/nodes/stage-4k/capacity/record"
)


def close(value: float) -> object:
    return pytest.approx(value, rel=1.0e-12, abs=1.0e-15)


def document() -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(PROJECT.read_bytes()))


def registry() -> CatalogRegistry:
    payload = cast(dict[str, Any], json.loads(CATALOG.read_bytes()))
    manifest = CatalogManifestReference.model_validate_json(
        json.dumps(payload["manifest"]), strict=True
    )
    record_documents = cast(list[dict[str, Any]], payload["records"])
    records = tuple(
        CatalogRecordEntry(
            InlineCapacityRecord.model_validate_json(
                json.dumps(item["record"]), strict=True
            ),
            ReviewDecision(cast(str, item["review_decision"])),
        )
        for item in record_documents
    )
    return CatalogRegistry((CatalogSnapshot(manifest, records),))


def blocked_bytes() -> bytes:
    payload = document()
    scenarios = cast(list[dict[str, Any]], payload["scenarios"])
    system = cast(dict[str, Any], scenarios[0]["system"])
    nodes = cast(list[dict[str, Any]], system["nodes"])
    capacity = cast(dict[str, Any], nodes[1]["capacity"])
    record = cast(dict[str, Any], capacity["record"])
    record["record_id"] = "gld-009-quarantined-capacity"
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def capacity_records(project: SystemProject) -> tuple[object, ...]:
    return tuple(
        node.capacity.record
        for scenario in project.scenarios
        for node in scenario.system.nodes
        if node.capacity is not None
    )
