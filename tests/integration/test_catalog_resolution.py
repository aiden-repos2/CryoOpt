import json
from copy import deepcopy
from pathlib import Path

from pydantic import BaseModel
from tests.unit._typed_fixture import variant_document

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.validate_project import (
    validate_project_bytes,
    validate_project_file,
)
from cryoopt.catalogs import (
    CatalogRecord,
    CatalogRecordEntry,
    CatalogRegistry,
    CatalogSnapshot,
    resolve_project_catalogs,
)
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import (
    CatalogManifestReference,
    LicensingStatus,
    SourceKind,
)
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceStatus, ReviewDecision
from cryoopt.contracts.record_references import record_references
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.thermal_paths import InlineRadiationRecord
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.run_json import analysis_run_json, load_analysis_run
from cryoopt.normalization.project import normalize_project


def _from_json[ModelT: BaseModel](model: type[ModelT], document: object) -> ModelT:
    return model.model_validate_json(json.dumps(document), strict=True)


def _reference(record: CatalogRecord) -> dict[str, str]:
    return {
        "source_kind": "catalog",
        "catalog_id": "test-catalog",
        "record_id": record.record_id,
        "record_version": record.record_version,
    }


def _catalog_case(
    reference_bytes: bytes,
    *,
    quarantined_record_id: str | None = None,
) -> tuple[bytes, CatalogRegistry]:
    document = variant_document(reference_bytes)
    system = document["scenarios"][0]["system"]

    material_document = deepcopy(system["thermal_paths"][0]["material"])
    capacity_document = deepcopy(system["nodes"][1]["capacity"]["record"])
    radiation_document = deepcopy(system["thermal_paths"][1]["evidence"])
    cable_document = deepcopy(system["cable_assemblies"][0]["construction"])
    for field_name in (
        "attenuation_rate",
        "attenuation_reference_frequency",
        "attenuation_reference_temperature",
        "attenuation_conditions",
    ):
        cable_document.pop(field_name, None)

    material = _from_json(InlineMaterialRecord, material_document)
    capacity = _from_json(InlineCapacityRecord, capacity_document)
    radiation = _from_json(InlineRadiationRecord, radiation_document)
    cable_document["constituents"][0]["material"] = _reference(material)
    cable = _from_json(InlineCableRecord, cable_document)
    records: tuple[CatalogRecord, ...] = (
        material,
        capacity,
        radiation,
        cable,
    )

    manifest = CatalogManifestReference(
        catalog_id="test-catalog",
        catalog_version="1.0.0",
        content_hash="sha256:" + "a" * 64,
        source_kind=SourceKind.BUNDLED,
        expected_evidence_status=EvidenceStatus.VERIFIED,
        expected_licensing_status=LicensingStatus.APPROVED,
    )
    document["catalog_manifests"] = [manifest.model_dump(mode="json")]
    system["nodes"][1]["capacity"]["record"] = _reference(capacity)
    system["thermal_paths"][0]["material"] = _reference(material)
    system["thermal_paths"][1]["evidence"] = _reference(radiation)
    system["cable_assemblies"][0]["construction"] = _reference(cable)

    entries = tuple(
        CatalogRecordEntry(
            record,
            (
                ReviewDecision.QUARANTINED
                if record.record_id == quarantined_record_id
                else ReviewDecision.APPROVED
            ),
        )
        for record in records
    )
    registry = CatalogRegistry((CatalogSnapshot(manifest, entries),))
    encoded = json.dumps(document, sort_keys=True).encode()
    return encoded, registry


def test_project_resolution_expands_all_record_types_and_traces_paths(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    project = SystemProject.model_validate_json(data, strict=True)

    result = resolve_project_catalogs(project, registry)

    assert result.source_project is project
    assert len(tuple(record_references(result.source_project))) == 4
    assert tuple(record_references(result.calculation_project)) == ()
    assert result.calculation_project.catalog_manifests == project.catalog_manifests
    assert len(result.trace) == 5
    assert result.trace == tuple(sorted(result.trace))
    assert {item.record_type for item in result.trace} == {
        "material",
        "capacity",
        "radiation",
        "cable",
    }
    assert any("/constituents/" in item.path for item in result.trace)


def test_validation_uses_calculation_view_but_retains_original_snapshot(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    project = SystemProject.model_validate_json(data, strict=True)
    first = validate_project_bytes(data, catalog_registry=registry)
    second = validate_project_bytes(data, catalog_registry=registry)

    assert first.status is ValidationStatus.VALID
    assert first.input_fingerprint == second.input_fingerprint
    assert first.input_fingerprint == input_fingerprint(normalize_project(project))
    assert first.source_project_snapshot == project
    assert first.source_project_snapshot is not None
    assert len(tuple(record_references(first.source_project_snapshot))) == 4


def test_catalog_project_without_registry_remains_a_resource_error(
    reference_bytes: bytes,
) -> None:
    data, _ = _catalog_case(reference_bytes)

    report = validate_project_bytes(data)

    assert report.status is ValidationStatus.RESOURCE_ERROR
    assert report.diagnostics[0].code == "CATALOG_RESOLUTION_UNAVAILABLE"
    assert report.source_project_snapshot is None


def test_catalog_run_round_trip_verifies_nested_record_hashes(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(reference_bytes)

    run = analyze_project_bytes(data, catalog_registry=registry)

    assert isinstance(run, AnalysisRun)
    assert len(run.catalog_snapshot) == 4
    assert load_analysis_run(analysis_run_json(run, indent=None)) == run


def test_catalog_resolution_error_becomes_typed_resource_diagnostic(
    reference_bytes: bytes,
) -> None:
    data, registry = _catalog_case(
        reference_bytes,
        quarantined_record_id="synthetic-support-k",
    )

    report = validate_project_bytes(data, catalog_registry=registry)

    assert report.status is ValidationStatus.RESOURCE_ERROR
    assert report.diagnostics[0].code == "CAT_RECORD_QUARANTINED"
    assert report.diagnostics[0].context["record_id"] == "synthetic-support-k"
    assert report.diagnostics[0].path.endswith("/material")


def test_file_validation_accepts_the_same_registry_injection(
    reference_bytes: bytes,
    tmp_path: Path,
) -> None:
    data, registry = _catalog_case(reference_bytes)
    project_path = tmp_path / "catalog-project.json"
    project_path.write_bytes(data)

    report = validate_project_file(project_path, catalog_registry=registry)

    assert report.status is ValidationStatus.VALID
    assert report.source_name == "catalog-project.json"
