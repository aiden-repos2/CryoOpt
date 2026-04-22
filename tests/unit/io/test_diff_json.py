import json
import os
from pathlib import Path
from typing import Any, cast

import pytest
from tests.unit.io.diff_support import HASHES, diff_fixture

import cryoopt.io.diff_json as diff_json_module
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
    read_diff_bytes,
    scenario_diff_json,
    write_scenario_diff,
)


def _payload() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        json.loads(scenario_diff_json(diff_fixture())),
    )


def _change_engine_package(payload: dict[str, Any]) -> None:
    payload["engine"]["package_version"] = "9.9.9"
    for outcome in payload["scenario_outcomes"]:
        outcome["basis"]["engine"]["package_version"] = "9.9.9"


def _change_physical_constants(payload: dict[str, Any]) -> None:
    for outcome in payload["scenario_outcomes"]:
        outcome["basis"]["physical_constants_version"] = "CODATA-2022"


def test_pretty_and_compact_diff_json_round_trip() -> None:
    diff = diff_fixture()

    pretty = scenario_diff_json(diff)
    compact = scenario_diff_json(diff, indent=None)

    assert load_scenario_diff(pretty) == diff
    assert load_scenario_diff(compact) == diff
    assert len(compact) < len(pretty)
    assert compact.endswith(b"\n")


def test_atomic_diff_writer_round_trips(tmp_path: Path) -> None:
    diff = diff_fixture()
    destination = tmp_path / "nested" / "diff.json"

    write_scenario_diff(destination, diff)

    assert load_scenario_diff(read_diff_bytes(destination)) == diff


def test_atomic_writer_cleans_up_after_replace_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "diff.json"

    def fail_replace(source: str, target: Path) -> None:
        del source, target
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        write_scenario_diff(destination, diff_fixture())

    assert not destination.exists()
    assert tuple(tmp_path.iterdir()) == ()


@pytest.mark.parametrize(
    ("mutate", "code"),
    (
        (
            lambda payload: payload.update(comparison_id="diff-tampered"),
            "COMPARISON_ARTIFACT_HASH_MISMATCH",
        ),
        (
            lambda payload: payload["diagnostics"][0].update(message="tampered"),
            "COMPARISON_ARTIFACT_HASH_MISMATCH",
        ),
        (
            _change_engine_package,
            "COMPARISON_FINGERPRINT_MISMATCH",
        ),
        (
            lambda payload: payload["scenario_outcomes"][1].update(
                result_fingerprint=HASHES[15]
            ),
            "COMPARISON_FINGERPRINT_MISMATCH",
        ),
        (
            _change_physical_constants,
            "COMPARISON_FINGERPRINT_MISMATCH",
        ),
        (
            lambda payload: payload.update(comparison_fingerprint=HASHES[15]),
            "COMPARISON_FINGERPRINT_MISMATCH",
        ),
        (
            lambda payload: payload.update(artifact_hash=HASHES[15]),
            "COMPARISON_ARTIFACT_HASH_MISMATCH",
        ),
    ),
)
def test_integrity_corruption_is_identified_precisely(mutate: Any, code: str) -> None:
    payload = _payload()
    mutate(payload)

    with pytest.raises(DiffJsonError) as raised:
        load_scenario_diff(json.dumps(payload).encode())

    assert raised.value.code == code


def test_cross_field_contradiction_fails_schema_admissibility() -> None:
    payload = _payload()
    payload["comparison_status"] = "incomplete"

    with pytest.raises(DiffJsonError) as raised:
        load_scenario_diff(json.dumps(payload).encode())

    assert raised.value.code == "COMPARISON_SCHEMA_INVALID"


@pytest.mark.parametrize(
    "invalid",
    (
        b'{"comparison_schema_version":1,"comparison_schema_version":1}',
        b'{"unexpected":NaN}',
        b"[]",
        b"\xff",
    ),
)
def test_strict_reader_rejects_duplicate_nonfinite_nonobject_and_non_utf8(
    invalid: bytes,
) -> None:
    with pytest.raises(DiffJsonError) as raised:
        load_scenario_diff(invalid)

    assert raised.value.code == "COMPARISON_JSON_INVALID"


def test_reader_and_loader_enforce_diff_size_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(diff_json_module, "MAX_DIFF_BYTES", 8)
    data = b"123456789"
    path = tmp_path / "oversized.json"
    path.write_bytes(data)

    operations = (
        lambda: read_diff_bytes(path),
        lambda: load_scenario_diff(data),
    )
    for operation in operations:
        with pytest.raises(DiffJsonError) as raised:
            operation()
        assert raised.value.code == "COMPARISON_FILE_TOO_LARGE"


def test_writer_refuses_an_unsealed_diff() -> None:
    diff = diff_fixture().model_copy(update={"artifact_hash": HASHES[0]})

    with pytest.raises(DiffJsonError) as raised:
        scenario_diff_json(diff)

    assert raised.value.code == "COMPARISON_ARTIFACT_HASH_MISMATCH"
