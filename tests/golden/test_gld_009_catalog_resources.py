from copy import deepcopy

import pytest
from tests.golden.gld_009_support import (
    CATALOG,
    CATALOG_HASH,
    PROJECT,
    RECORD_PATH,
    blocked_bytes,
    capacity_records,
    registry,
)

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.catalogs import CatalogResolutionError, resolve_project_catalogs
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import RecordReference
from cryoopt.contracts.diagnostics import Severity
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import ReviewDecision
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.io.catalog_json import catalog_content_hash, load_catalog_json
from cryoopt.version import FINGERPRINT_POLICY


def test_gld_009_catalog_payload_has_the_declared_canonical_hash() -> None:
    document = load_catalog_json(CATALOG.read_bytes())
    records = document["records"]

    assert catalog_content_hash(document) == CATALOG_HASH
    assert isinstance(records, list)
    assert tuple(item["record_type"] for item in records if isinstance(item, dict)) == (
        "capacity",
        "capacity",
    )


def test_gld_009_missing_registry_is_a_typed_resource_error() -> None:
    source = PROJECT.read_bytes()

    report = validate_project_bytes(source)

    assert report.validation_schema_version == 1
    assert report.source_name == "project.json"
    assert report.status is ValidationStatus.RESOURCE_ERROR
    assert report.project_id == "gld-009-catalog-applicability"
    assert report.project_schema_version == 1
    assert report.source_checksum is not None
    assert report.source_project_snapshot is None
    assert report.input_fingerprint is None
    assert report.fingerprint_policy is None
    assert report.highest_severity is Severity.ERROR
    assert len(report.diagnostics) == 1
    diagnostic = report.diagnostics[0]
    assert diagnostic.code == "CATALOG_RESOLUTION_UNAVAILABLE"
    assert diagnostic.severity is Severity.ERROR
    assert diagnostic.path == "/catalog_manifests"
    assert diagnostic.object_id is None
    assert diagnostic.context == {}
    assert PROJECT.read_bytes() == source


def test_gld_009_quarantined_record_blocks_without_fallback() -> None:
    catalog_registry = registry()
    original_snapshots = catalog_registry.snapshots
    blocked = blocked_bytes()
    blocked_copy = bytes(blocked)

    report = validate_project_bytes(blocked, catalog_registry=catalog_registry)

    assert report.status is ValidationStatus.RESOURCE_ERROR
    assert report.project_id == "gld-009-catalog-applicability"
    assert report.source_project_snapshot is None
    assert report.input_fingerprint is None
    assert report.fingerprint_policy is None
    assert report.highest_severity is Severity.ERROR
    assert len(report.diagnostics) == 1
    diagnostic = report.diagnostics[0]
    assert diagnostic.code == "CAT_RECORD_QUARANTINED"
    assert diagnostic.severity is Severity.ERROR
    assert diagnostic.path == RECORD_PATH
    assert diagnostic.object_id is None
    assert dict(diagnostic.context) == {
        "catalog_id": "gld-009-capacity-catalog",
        "record_id": "gld-009-quarantined-capacity",
        "record_version": "1.0.0",
        "path": RECORD_PATH,
    }

    project = SystemProject.model_validate_json(blocked, strict=True)
    with pytest.raises(CatalogResolutionError) as raised:
        resolve_project_catalogs(project, catalog_registry)
    assert raised.value.code == "CAT_RECORD_QUARANTINED"
    assert dict(raised.value.context) == {
        "catalog_id": "gld-009-capacity-catalog",
        "record_id": "gld-009-quarantined-capacity",
        "record_version": "1.0.0",
        "path": RECORD_PATH,
    }
    assert blocked == blocked_copy
    assert catalog_registry.snapshots == original_snapshots
    assert tuple(
        entry.review_decision for entry in catalog_registry.snapshots[0].records
    ) == (ReviewDecision.APPROVED, ReviewDecision.QUARANTINED)


def test_gld_009_approved_catalog_resolves_with_stable_trace() -> None:
    source = PROJECT.read_bytes()
    catalog_registry = registry()
    original_snapshots = catalog_registry.snapshots
    project = SystemProject.model_validate_json(source, strict=True)
    original_project = deepcopy(project)

    report = validate_project_bytes(source, catalog_registry=catalog_registry)
    resolution = resolve_project_catalogs(project, catalog_registry)

    assert report.status is ValidationStatus.VALID
    assert report.highest_severity is None
    assert report.diagnostics == ()
    assert report.source_project_snapshot == project
    assert report.input_fingerprint is not None
    assert report.fingerprint_policy == FINGERPRINT_POLICY
    assert resolution.source_project is project
    assert resolution.source_project == original_project
    assert tuple(item.path for item in resolution.trace) == (
        RECORD_PATH,
        "/scenarios/configuration-mismatch/system/nodes/stage-4k/capacity/record",
    )
    assert all(
        item.catalog_id == "gld-009-capacity-catalog"
        and item.catalog_version == "1.0.0"
        and item.catalog_content_hash == CATALOG_HASH
        and item.record_id == "gld-009-approved-capacity"
        and item.record_version == "1.0.0"
        and item.record_type == "capacity"
        for item in resolution.trace
    )
    source_records = capacity_records(project)
    calculation_records = capacity_records(resolution.calculation_project)
    assert all(isinstance(item, RecordReference) for item in source_records)
    assert all(isinstance(item, InlineCapacityRecord) for item in calculation_records)
    assert project == original_project
    assert catalog_registry.snapshots == original_snapshots
