import json
from typing import Any

import pytest
from pydantic import ValidationError
from tests.unit._typed_fixture import variant_document

from cryoopt.contracts.catalog import LicensingStatus
from cryoopt.contracts.catalog_snapshot_validation import validate_catalog_snapshot
from cryoopt.contracts.project import Scenario, SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.run import CatalogSnapshotEntry
from cryoopt.immutable import FrozenDict, FrozenList


def _reference(catalog_id: str, record_id: str) -> dict[str, str]:
    return {
        "source_kind": "catalog",
        "catalog_id": catalog_id,
        "record_id": record_id,
        "record_version": "1.0.0",
    }


def _entry(
    catalog_id: str, record: dict[str, Any], *, legacy: bool = False
) -> CatalogSnapshotEntry:
    return CatalogSnapshotEntry(
        catalog_id=catalog_id,
        catalog_version="1.0.0",
        manifest_hash="sha256:" + "a" * 64,
        record_id=record["record_id"],
        record_version=record["record_version"],
        record_hash="sha256:" + "b" * 64,
        evidence_status=EvidenceStatus.UNREVIEWED,
        licensing_status=LicensingStatus.USER_SUPPLIED,
        record_snapshot=None if legacy else record,
    )


def _case(
    reference_bytes: bytes,
) -> tuple[dict[str, Any], tuple[CatalogSnapshotEntry, ...]]:
    document = variant_document(reference_bytes)
    assembly = document["scenarios"][0]["system"]["cable_assemblies"][0]
    cable = assembly["construction"]
    material = cable["constituents"][0]["material"]
    cable["constituents"][0]["material"] = _reference(
        "materials", material["record_id"]
    )
    assembly["construction"] = _reference("cables", cable["record_id"])
    entries = (_entry("cables", cable), _entry("materials", material))
    document["catalog_manifests"] = [
        {
            "catalog_id": entry.catalog_id,
            "catalog_version": entry.catalog_version,
            "content_hash": entry.manifest_hash,
            "source_kind": "bundled",
            "expected_evidence_status": entry.evidence_status.value,
            "expected_licensing_status": entry.licensing_status.value,
        }
        for entry in entries
    ]
    return document, entries


def test_project_defers_hidden_catalog_dependencies_until_resolution(
    reference_bytes: bytes,
) -> None:
    document, entries = _case(reference_bytes)

    project = SystemProject.model_validate_json(json.dumps(document), strict=True)

    validate_catalog_snapshot(project.scenarios[0], entries)
    assert len(project.catalog_manifests) == 2


def test_run_snapshot_requires_transitively_consumed_records(
    reference_bytes: bytes,
) -> None:
    document, entries = _case(reference_bytes)
    scenario = Scenario.model_validate_json(json.dumps(document["scenarios"][0]))

    with pytest.raises(ValueError, match="pin every consumed record"):
        validate_catalog_snapshot(scenario, entries[:1])


def test_run_snapshot_rejects_unconsumed_records(reference_bytes: bytes) -> None:
    document, entries = _case(reference_bytes)
    scenario = Scenario.model_validate_json(json.dumps(document["scenarios"][0]))
    extra = entries[1].model_copy(update={"catalog_id": "unused-materials"})

    with pytest.raises(ValueError, match="unconsumed records"):
        validate_catalog_snapshot(scenario, (*entries, extra))


def test_catalog_snapshot_checks_original_record_identity(
    reference_bytes: bytes,
) -> None:
    _, entries = _case(reference_bytes)
    payload = entries[0].model_dump()
    payload["record_id"] = "wrong-record"

    with pytest.raises(ValidationError, match="match its pinned identity"):
        CatalogSnapshotEntry.model_validate(payload)


def test_snapshot_edit_retains_frozen_nested_data_and_strict_json_types(
    reference_bytes: bytes,
) -> None:
    _, entries = _case(reference_bytes)
    snapshot = entries[0].record_snapshot
    assert snapshot is not None
    changed: dict[str, Any] = dict(snapshot)
    changed["subject"] = "Updated subject"

    copied = entries[0].model_copy(update={"record_snapshot": changed})

    assert copied.record_snapshot is not None
    assert copied.record_snapshot["subject"] == "Updated subject"
    assert snapshot["subject"] != "Updated subject"
    constituents = copied.record_snapshot["constituents"]
    assert isinstance(constituents, FrozenList)
    constituent = constituents[0]
    assert isinstance(constituent, FrozenDict)
    with pytest.raises(TypeError, match="cannot be mutated"):
        constituent["constituent_id"] = "changed"
    changed["source_conditions"] = ("ordinary tuples are not JSON arrays",)
    with pytest.raises(ValidationError):
        entries[0].model_copy(update={"record_snapshot": changed})


def test_legacy_snapshot_field_remains_optional_and_omitted(
    reference_bytes: bytes,
) -> None:
    document, entries = _case(reference_bytes)
    scenario = Scenario.model_validate_json(json.dumps(document["scenarios"][0]))
    legacy = tuple(
        entry.model_copy(update={"record_snapshot": None}) for entry in entries
    )

    validate_catalog_snapshot(scenario, legacy)

    assert "record_snapshot" not in legacy[0].model_dump(mode="json", exclude_none=True)
