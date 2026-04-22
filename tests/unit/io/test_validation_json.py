import json
import os
from pathlib import Path
from typing import Any

import pytest

from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.validation import ValidationReport
from cryoopt.io.validation_integrity import seal_validation_report
from cryoopt.io.validation_json import (
    MAX_VALIDATION_REPORT_BYTES,
    ValidationJsonError,
    load_validation_report,
    read_validation_bytes,
    validation_report_json,
    write_validation_report,
)


def test_validation_report_round_trip_preserves_integrity(
    reference_bytes: bytes,
) -> None:
    report = validate_project_bytes(reference_bytes)

    encoded = validation_report_json(report)

    assert load_validation_report(encoded) == report


def test_validation_reader_rejects_duplicate_keys_and_corruption(
    reference_bytes: bytes,
) -> None:
    report = validate_project_bytes(reference_bytes)
    encoded = validation_report_json(report)
    duplicate = encoded.replace(
        b'"report_id": "',
        b'"report_id":"duplicate","report_id":"',
        1,
    )
    with pytest.raises(ValidationJsonError) as duplicate_error:
        load_validation_report(duplicate)
    assert duplicate_error.value.code == "VALIDATION_JSON_INVALID"

    payload = json.loads(encoded)
    payload["source_name"] = "changed.json"
    with pytest.raises(ValidationJsonError) as corrupted:
        load_validation_report(json.dumps(payload).encode())
    assert corrupted.value.code == "VALIDATION_ARTIFACT_HASH_MISMATCH"


@pytest.mark.parametrize(
    ("changes", "expected_code"),
    (
        (
            {"project_id": "contradictory-project"},
            "VALIDATION_PROJECT_IDENTITY_MISMATCH",
        ),
        (
            {"project_schema_version": 2},
            "VALIDATION_PROJECT_IDENTITY_MISMATCH",
        ),
        (
            {"input_fingerprint": "sha256:" + "f" * 64},
            "VALIDATION_INPUT_FINGERPRINT_MISMATCH",
        ),
        (
            {"fingerprint_policy": "sha256-unsupported-project-v1"},
            "VALIDATION_FINGERPRINT_POLICY_MISMATCH",
        ),
    ),
)
def test_validation_reader_rejects_resealed_identity_contradictions(
    reference_bytes: bytes,
    changes: dict[str, Any],
    expected_code: str,
) -> None:
    report = validate_project_bytes(reference_bytes)
    contradictory = seal_validation_report(report.model_copy(update=changes))

    with pytest.raises(ValidationJsonError) as raised:
        load_validation_report(_untrusted_json(contradictory))

    assert raised.value.code == expected_code


def test_validation_reader_applies_the_size_limit(tmp_path: Path) -> None:
    path = tmp_path / "report.json"
    path.write_bytes(b" " * (MAX_VALIDATION_REPORT_BYTES + 1))

    with pytest.raises(ValidationJsonError) as raised:
        read_validation_bytes(path)
    assert raised.value.code == "VALIDATION_FILE_TOO_LARGE"


def test_atomic_writer_preserves_destination_on_replace_failure(
    tmp_path: Path,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = validate_project_bytes(reference_bytes)
    destination = tmp_path / "report.json"
    destination.write_bytes(b"original")

    def fail_replace(source: str, target: Path) -> None:
        del source, target
        raise OSError("synthetic failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="synthetic failure"):
        write_validation_report(destination, report)

    assert destination.read_bytes() == b"original"
    assert tuple(tmp_path.glob(".report.json.*")) == ()


def _untrusted_json(report: ValidationReport) -> bytes:
    return json.dumps(report.model_dump(mode="json", exclude_none=True)).encode()
