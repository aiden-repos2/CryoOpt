import json
from pathlib import Path

import pytest
from tests.reproducibility_support import report_fixture

import cryoopt.io.reproducibility_json as reproducibility_io
from cryoopt.io.reproducibility_json import (
    ReproducibilityJsonError,
    load_reproducibility_report,
    read_reproducibility_bytes,
    report_checksum,
    reproducibility_report_json,
    write_reproducibility_report,
)
from cryoopt.io.run_fingerprints import document_checksum

ZERO_HASH = f"sha256:{'0' * 64}"


def test_report_round_trips_in_compact_and_pretty_forms(tmp_path: Path) -> None:
    report = report_fixture()
    compact = reproducibility_report_json(report, indent=None)
    pretty = reproducibility_report_json(report)
    path = tmp_path / "reproducibility.json"

    assert compact == reproducibility_report_json(report, indent=None)
    assert compact.endswith(b"\n")
    assert load_reproducibility_report(compact) == report
    assert load_reproducibility_report(pretty) == report

    write_reproducibility_report(path, report)
    assert load_reproducibility_report(read_reproducibility_bytes(path)) == report
    assert report_checksum(report) == report.checksum


def test_loading_rejects_document_tampering_and_unknown_fields() -> None:
    report = report_fixture()
    payload = json.loads(reproducibility_report_json(report))
    payload["report_id"] = "tampered-report"

    with pytest.raises(ReproducibilityJsonError) as tampered:
        load_reproducibility_report(json.dumps(payload).encode())
    assert tampered.value.code == "REPRODUCIBILITY_ARTIFACT_HASH_MISMATCH"

    payload = json.loads(reproducibility_report_json(report))
    payload["unknown"] = True
    with pytest.raises(ReproducibilityJsonError) as unknown:
        load_reproducibility_report(json.dumps(payload).encode())
    assert unknown.value.code == "REPRODUCIBILITY_SCHEMA_INVALID"


@pytest.mark.parametrize("fabrication", ["error", "limit"])
def test_loading_rejects_resealed_fabricated_observation_evidence(
    fabrication: str,
) -> None:
    payload = json.loads(reproducibility_report_json(report_fixture()))
    observation = payload["observations"][0]
    if fabrication == "error":
        payload["candidate"]["result_fingerprint"] = f"sha256:{'f' * 64}"
        payload["status"] = "within_tolerance"
        observation["absolute_error_decimal"] = "1E-30"
        observation["tolerance_limit_decimal"] = "1E-20"
        observation["status"] = "within_tolerance"
    else:
        observation["tolerance_limit_decimal"] = "0"
    payload["artifact_hash"] = document_checksum(payload)

    with pytest.raises(ReproducibilityJsonError) as raised:
        load_reproducibility_report(json.dumps(payload).encode())
    assert raised.value.code == "REPRODUCIBILITY_SCHEMA_INVALID"


@pytest.mark.parametrize(
    "data",
    [
        b'{"report_id":"first","report_id":"second"}',
        b'{"value":NaN}',
        b"\xff",
        b"[]",
    ],
)
def test_loading_rejects_non_strict_json(data: bytes) -> None:
    with pytest.raises(ReproducibilityJsonError) as raised:
        load_reproducibility_report(data)
    assert raised.value.code == "REPRODUCIBILITY_JSON_INVALID"


def test_input_and_output_are_size_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "oversized.json"
    path.write_bytes(b"123456789")
    monkeypatch.setattr(reproducibility_io, "MAX_RUN_BYTES", 8)

    with pytest.raises(ReproducibilityJsonError) as read_error:
        read_reproducibility_bytes(path)
    assert read_error.value.code == "REPRODUCIBILITY_FILE_TOO_LARGE"

    with pytest.raises(ReproducibilityJsonError) as load_error:
        load_reproducibility_report(b"123456789")
    assert load_error.value.code == "REPRODUCIBILITY_FILE_TOO_LARGE"

    with pytest.raises(ReproducibilityJsonError) as write_error:
        reproducibility_report_json(report_fixture())
    assert write_error.value.code == "REPRODUCIBILITY_FILE_TOO_LARGE"


def test_serialization_rejects_an_unsealed_report() -> None:
    unsealed = report_fixture().model_copy(update={"artifact_hash": ZERO_HASH})

    with pytest.raises(ReproducibilityJsonError) as raised:
        reproducibility_report_json(unsealed)
    assert raised.value.code == "REPRODUCIBILITY_ARTIFACT_HASH_MISMATCH"
