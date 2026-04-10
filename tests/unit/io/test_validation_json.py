import json
import os
from pathlib import Path

import pytest

from cryoopt.application.validate_project import validate_project_bytes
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
