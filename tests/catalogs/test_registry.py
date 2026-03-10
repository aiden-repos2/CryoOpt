from dataclasses import FrozenInstanceError
from typing import Any

import pytest

from cryoopt.catalogs import (
    CatalogRecordEntry,
    CatalogRegistry,
    CatalogResolutionError,
    CatalogSnapshot,
)
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.capacity import CapacityBasis, InlineCapacityRecord
from cryoopt.contracts.catalog import (
    CatalogManifestReference,
    LicensingStatus,
    RecordReference,
    SourceKind,
)
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.provenance import EvidenceStatus, ReviewDecision
from cryoopt.contracts.thermal_paths import InlineRadiationRecord


def _q(value: float, unit: str) -> dict[str, float | str]:
    return {"value": value, "unit": unit}


def _identity(record_id: str) -> dict[str, object]:
    return {
        "record_id": record_id,
        "record_version": "1.0.0",
        "origin_note": "Synthetic catalog registry test record.",
        "source_conditions": ("synthetic test condition",),
    }


def _material(record_id: str = "material") -> InlineMaterialRecord:
    return InlineMaterialRecord.model_validate(
        {
            **_identity(record_id),
            "subject": "Synthetic material",
            "conductivity_model": {
                "model_kind": "constant",
                "conductivity": _q(0.1, "W/(m*K)"),
                "temperature_domain": {
                    "minimum": _q(1.0, "K"),
                    "maximum": _q(300.0, "K"),
                },
            },
        }
    )


def _capacity() -> InlineCapacityRecord:
    return InlineCapacityRecord.model_validate(
        {
            **_identity("capacity"),
            "capacity_basis": CapacityBasis.TOTAL_HEAT_LIFT,
            "baseline_configuration_id": "synthetic-baseline",
            "held_constant_conditions": ("synthetic configuration",),
            "capacity_model": {
                "model_kind": "constant",
                "capacity": _q(1.0, "W"),
                "temperature_domain": {
                    "minimum": _q(1.0, "K"),
                    "maximum": _q(5.0, "K"),
                },
            },
        }
    )


def _radiation() -> InlineRadiationRecord:
    return InlineRadiationRecord.model_validate(
        {
            **_identity("radiation"),
            "subject": "Synthetic enclosure",
            "temperature_domain": {
                "minimum": _q(1.0, "K"),
                "maximum": _q(300.0, "K"),
            },
            "geometry_description": "Two synthetic diffuse-gray surfaces.",
        }
    )


def _cable() -> InlineCableRecord:
    return InlineCableRecord.model_validate(
        {
            **_identity("cable"),
            "subject": "Synthetic cable",
            "constituents": (
                {
                    "constituent_id": "conductor",
                    "cross_section": _q(0.01, "mm^2"),
                    "material": _material("cable-material").model_dump(),
                },
            ),
        }
    )


def _manifest(**updates: Any) -> CatalogManifestReference:
    values: dict[str, object] = {
        "catalog_id": "test-catalog",
        "catalog_version": "1.0.0",
        "content_hash": "sha256:" + "1" * 64,
        "source_kind": SourceKind.BUNDLED,
        "expected_evidence_status": EvidenceStatus.VERIFIED,
        "expected_licensing_status": LicensingStatus.APPROVED,
    }
    values.update(updates)
    return CatalogManifestReference.model_validate(values)


def _snapshot(
    *records: InlineMaterialRecord
    | InlineCapacityRecord
    | InlineRadiationRecord
    | InlineCableRecord,
) -> CatalogSnapshot:
    return CatalogSnapshot(
        manifest=_manifest(),
        records=tuple(
            CatalogRecordEntry(record, ReviewDecision.APPROVED)
            for record in records
        ),
    )


def _reference(record_id: str, version: str = "1.0.0") -> RecordReference:
    return RecordReference(
        catalog_id="test-catalog",
        record_id=record_id,
        record_version=version,
    )


def test_registry_resolves_each_supported_record_type_exactly() -> None:
    material = _material()
    capacity = _capacity()
    radiation = _radiation()
    cable = _cable()
    registry = CatalogRegistry().register(
        _snapshot(material, capacity, radiation, cable)
    )

    assert registry.verify_manifest(_manifest()).manifest == _manifest()
    assert registry.resolve(
        _manifest(), _reference("material"), InlineMaterialRecord
    ) is material
    assert registry.resolve(
        _manifest(), _reference("capacity"), InlineCapacityRecord
    ) is capacity
    assert registry.resolve(
        _manifest(), _reference("radiation"), InlineRadiationRecord
    ) is radiation
    assert registry.resolve(
        _manifest(), _reference("cable"), InlineCableRecord
    ) is cable


def test_registration_is_immutable_and_rejects_duplicate_keys() -> None:
    snapshot = _snapshot(_material())
    empty = CatalogRegistry()
    registered = empty.register(snapshot)

    assert empty.snapshots == ()
    assert registered.snapshots == (snapshot,)
    with pytest.raises(FrozenInstanceError):
        registered.snapshots = ()  # type: ignore[misc]
    with pytest.raises(CatalogResolutionError) as exc_info:
        registered.register(snapshot)
    assert exc_info.value.code == "CAT_DUPLICATE_SNAPSHOT"

    duplicate = CatalogRecordEntry(_material(), ReviewDecision.APPROVED)
    with pytest.raises(CatalogResolutionError) as exc_info:
        CatalogSnapshot(_manifest(), (duplicate, duplicate))
    assert exc_info.value.code == "CAT_DUPLICATE_RECORD"


@pytest.mark.parametrize(
    ("updates", "field_name"),
    [
        ({"content_hash": "sha256:" + "2" * 64}, "content_hash"),
        ({"expected_evidence_status": EvidenceStatus.UNREVIEWED},
         "expected_evidence_status"),
        ({"expected_licensing_status": LicensingStatus.METADATA_ONLY},
         "expected_licensing_status"),
    ],
)
def test_manifest_verification_rejects_changed_pins(
    updates: dict[str, object], field_name: str
) -> None:
    registry = CatalogRegistry((_snapshot(_material()),))

    with pytest.raises(CatalogResolutionError) as exc_info:
        registry.verify_manifest(_manifest(**updates))

    assert exc_info.value.code == "CAT_MANIFEST_MISMATCH"
    assert field_name in exc_info.value.context["mismatched_fields"]


def test_missing_catalog_and_catalog_version_have_distinct_errors() -> None:
    registry = CatalogRegistry((_snapshot(_material()),))

    with pytest.raises(CatalogResolutionError) as missing:
        registry.verify_manifest(_manifest(catalog_id="missing"))
    assert missing.value.code == "CAT_CATALOG_MISSING"

    with pytest.raises(CatalogResolutionError) as mismatched:
        registry.verify_manifest(_manifest(catalog_version="2.0.0"))
    assert mismatched.value.code == "CAT_CATALOG_VERSION_MISMATCH"
    assert mismatched.value.context["available_versions"] == ("1.0.0",)


def test_record_resolution_rejects_missing_version_and_type_mismatches() -> None:
    registry = CatalogRegistry((_snapshot(_material()),))

    with pytest.raises(CatalogResolutionError) as missing:
        registry.resolve(_manifest(), _reference("missing"), InlineMaterialRecord)
    assert missing.value.code == "CAT_RECORD_MISSING"

    with pytest.raises(CatalogResolutionError) as version:
        registry.resolve(
            _manifest(), _reference("material", "2.0.0"), InlineMaterialRecord
        )
    assert version.value.code == "CAT_RECORD_VERSION_MISMATCH"

    with pytest.raises(CatalogResolutionError) as record_type:
        registry.resolve(_manifest(), _reference("material"), InlineCableRecord)
    assert record_type.value.code == "CAT_RECORD_TYPE_MISMATCH"
    assert record_type.value.context["actual_type"] == "InlineMaterialRecord"


def test_quarantined_record_fails_closed_with_stable_context() -> None:
    record = _material()
    snapshot = CatalogSnapshot(
        _manifest(),
        (CatalogRecordEntry(record, ReviewDecision.QUARANTINED),),
    )

    with pytest.raises(CatalogResolutionError) as exc_info:
        CatalogRegistry((snapshot,)).resolve(
            _manifest(), _reference("material"), InlineMaterialRecord
        )

    assert exc_info.value.code == "CAT_RECORD_QUARANTINED"
    assert exc_info.value.context == {
        "catalog_id": "test-catalog",
        "record_id": "material",
        "record_version": "1.0.0",
    }
