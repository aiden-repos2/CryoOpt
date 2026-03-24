import json
from pathlib import Path

from cryoopt.application.project_preparation import (
    PreparedProject,
    prepare_project_file,
)
from cryoopt.application.validate_project import (
    validate_project_bytes,
    validate_project_file,
)
from cryoopt.contracts.catalog import RecordReference
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.io.project_json import canonical_project_json
from cryoopt.validation_limits import MAX_PROJECT_BYTES

ROOT = Path(__file__).parents[2]
GLD_009 = ROOT / "examples/golden/gld_009/project.json"


def test_reference_project_round_trip_preserves_fingerprint(
    reference_bytes: bytes,
) -> None:
    first = validate_project_bytes(reference_bytes)
    assert first.status is ValidationStatus.VALID
    assert first.source_project_snapshot is not None

    serialized = canonical_project_json(first.source_project_snapshot)
    second = validate_project_bytes(serialized)

    assert second.status is ValidationStatus.VALID
    assert second.input_fingerprint == first.input_fingerprint
    SystemProject.model_validate_json(serialized)


def test_invalid_unit_returns_structured_diagnostic(reference_bytes: bytes) -> None:
    project = json.loads(reference_bytes)
    project["scenarios"][0]["system"]["thermal_paths"][0]["length"]["unit"] = "W"

    report = validate_project_bytes(json.dumps(project).encode())

    assert report.status is ValidationStatus.INVALID
    assert report.diagnostics
    assert report.source_project_snapshot is None


def test_equal_temperature_path_is_rejected(reference_bytes: bytes) -> None:
    project = json.loads(reference_bytes)
    project["scenarios"][0]["system"]["nodes"][1]["capacity"] = None
    project["scenarios"][0]["system"]["nodes"][1]["temperature"] = {
        "value": 300.0,
        "unit": "K",
    }

    report = validate_project_bytes(json.dumps(project).encode())

    assert report.status is ValidationStatus.INVALID
    assert "equal temperature" in report.diagnostics[0].message


def test_oversized_bytes_fail_before_document_hashing() -> None:
    report = validate_project_bytes(b" " * (MAX_PROJECT_BYTES + 1))

    assert report.status is ValidationStatus.INVALID
    assert report.source_checksum is None
    assert report.diagnostics[0].code == "PROJECT_JSON_INVALID"


def test_json_values_follow_schema_types_strictly(reference_bytes: bytes) -> None:
    quantity_string = json.loads(reference_bytes)
    quantity_string["scenarios"][0]["system"]["thermal_paths"][0]["length"]["value"] = (
        "1.0"
    )
    count_string = json.loads(reference_bytes)
    count_string["scenarios"][0]["system"]["thermal_paths"][0]["count"] = "1"
    reserve_string = json.loads(reference_bytes)
    reserve_string["scenarios"][0]["analysis_settings"]["reserve_threshold"] = "0.15"
    boolean_count = json.loads(reference_bytes)
    boolean_count["scenarios"][0]["system"]["thermal_paths"][0]["count"] = True

    for project in (
        quantity_string,
        count_string,
        reserve_string,
        boolean_count,
    ):
        report = validate_project_bytes(json.dumps(project).encode())
        assert report.status is ValidationStatus.INVALID
        assert report.diagnostics[0].code == "PROJECT_SCHEMA_INVALID"


def test_runtime_does_not_trim_schema_constrained_strings(
    reference_bytes: bytes,
) -> None:
    project = json.loads(reference_bytes)
    project["project_id"] = " first-slice "

    report = validate_project_bytes(json.dumps(project).encode())

    assert report.status is ValidationStatus.INVALID
    assert report.source_project_snapshot is None
    assert report.diagnostics[0].code == "PROJECT_SCHEMA_INVALID"


def test_file_validation_loads_confined_catalogs_automatically() -> None:
    report = validate_project_file(GLD_009)

    assert report.status is ValidationStatus.VALID
    assert report.project_id == "gld-009-catalog-applicability"


def test_preparation_retains_source_resolution_and_normalized_views() -> None:
    prepared = prepare_project_file(GLD_009)

    assert isinstance(prepared, PreparedProject)
    source_record = prepared.source_project.scenarios[0].system.nodes[1].capacity
    calculation_record = (
        prepared.calculation_project.scenarios[0].system.nodes[1].capacity
    )
    assert source_record is not None
    assert calculation_record is not None
    assert isinstance(source_record.record, RecordReference)
    assert not isinstance(calculation_record.record, RecordReference)
    assert prepared.catalog_trace
    assert prepared.normalized_inputs.project_id == prepared.source_project.project_id
    assert (
        prepared.project_fingerprint == validate_project_file(GLD_009).input_fingerprint
    )
