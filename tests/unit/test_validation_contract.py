import json
from typing import Any, cast

import pytest
from pydantic import ValidationError

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.application.validation_reports import hash_bytes
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.immutable import FrozenDict, FrozenList
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.project_json import canonical_project_json
from cryoopt.normalization.project import normalize_project


def test_valid_report_contains_frozen_source_and_fingerprint(
    reference_bytes: bytes,
) -> None:
    report = validate_project_bytes(reference_bytes)

    assert report.status is ValidationStatus.VALID
    assert report.input_fingerprint is not None
    assert report.source_project_snapshot is not None
    with pytest.raises(ValidationError):
        report.source_project_snapshot.project_id = "changed"


def test_nested_project_mappings_cannot_invalidate_stored_hashes(
    reference_bytes: bytes,
) -> None:
    document = json.loads(reference_bytes)
    document["display_preferences"] = {"series": ["heat", "capacity"]}
    report = validate_project_bytes(json.dumps(document).encode())
    snapshot = report.source_project_snapshot
    assert snapshot is not None
    stored_identity = (report.input_fingerprint, report.checksum)
    stored_snapshot = canonical_project_json(snapshot)

    with pytest.raises(TypeError, match="frozen mapping"):
        cast(
            Any,
            snapshot.scenarios[0].analysis_settings.stage_reserve_overrides,
        )["stage-4k"] = 0.9
    with pytest.raises(TypeError, match="frozen mapping"):
        cast(Any, snapshot.model_policy.model_versions)["SM-CND-001"] = "2.0.0"
    series = snapshot.display_preferences["series"]
    assert isinstance(series, FrozenList)
    with pytest.raises(TypeError, match="frozen sequence"):
        series.append("margin")

    with pytest.raises(TypeError):
        dict.__setitem__(
            snapshot.model_policy.model_versions,
            "SM-CND-001",
            "9.9.9",
        )
    with pytest.raises(TypeError):
        list.append(series, "margin")
    with pytest.raises(TypeError, match="reinitialized"):
        FrozenDict.__init__(snapshot.model_policy.model_versions, {"changed": "1"})
    with pytest.raises(TypeError, match="reinitialized"):
        FrozenList.__init__(series, ["changed"])
    with pytest.raises(TypeError, match="frozen mapping"):
        del snapshot.model_policy.model_versions._data
    with pytest.raises(TypeError, match="frozen sequence"):
        del series._values

    assert (report.input_fingerprint, report.checksum) == stored_identity
    assert canonical_project_json(snapshot) == stored_snapshot
    assert input_fingerprint(normalize_project(snapshot)) == report.input_fingerprint
    payload = report.model_dump(
        mode="json", exclude={"artifact_hash"}, exclude_none=True
    )
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    assert hash_bytes(encoded) == report.checksum


def test_invalid_report_has_no_scientific_snapshot() -> None:
    report = validate_project_bytes(b'{"schema_version": 999}')

    assert report.status is ValidationStatus.INVALID
    assert report.source_project_snapshot is None
    assert report.input_fingerprint is None
    assert report.diagnostics[0].code == "PROJECT_SCHEMA_UNSUPPORTED"
