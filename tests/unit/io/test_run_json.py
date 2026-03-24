import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.io.run_json import (
    RunJsonError,
    analysis_run_json,
    load_analysis_run,
    read_run_bytes,
    write_analysis_run,
)


def _context() -> RunContext:
    return RunContext(
        run_id="run-persistence",
        created_at_utc=datetime(2026, 8, 4, 12, 0, tzinfo=UTC),
        environment=RunEnvironment(
            python_version="3.12.0",
            platform="test",
            dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
        ),
    )


def _run(reference_bytes: bytes) -> AnalysisRun:
    result = analyze_project_bytes(reference_bytes, context=_context())
    assert isinstance(result, AnalysisRun)
    return result


def _payload(run: AnalysisRun) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(analysis_run_json(run)))


def test_pretty_and_compact_run_json_round_trip(reference_bytes: bytes) -> None:
    run = _run(reference_bytes)

    pretty = analysis_run_json(run)
    compact = analysis_run_json(run, indent=None)

    assert load_analysis_run(pretty) == run
    assert load_analysis_run(compact) == run
    assert len(compact) < len(pretty)
    assert compact.endswith(b"\n")


def test_atomic_run_writer_round_trips(reference_bytes: bytes, tmp_path: Path) -> None:
    run = _run(reference_bytes)
    destination = tmp_path / "nested" / "run.json"

    write_analysis_run(destination, run)

    assert load_analysis_run(read_run_bytes(destination)) == run


@pytest.mark.parametrize(
    ("mutate", "code"),
    (
        (
            lambda payload: payload.update(run_id="run-tampered"),
            "RUN_ARTIFACT_HASH_MISMATCH",
        ),
        (
            lambda payload: payload["engine"].update(package_version="9.9.9"),
            "RUN_RESULT_FINGERPRINT_MISMATCH",
        ),
        (
            lambda payload: payload["input"][
                "normalized_project_snapshot"
            ].update(tampered=True),
            "RUN_PROJECT_FINGERPRINT_MISMATCH",
        ),
        (
            lambda payload: payload["input"]["normalized_snapshot"].update(
                tampered=True
            ),
            "RUN_INPUT_FINGERPRINT_MISMATCH",
        ),
    ),
)
def test_integrity_corruption_is_identified_precisely(
    reference_bytes: bytes,
    mutate: Any,
    code: str,
) -> None:
    payload = _payload(_run(reference_bytes))
    mutate(payload)

    with pytest.raises(RunJsonError) as raised:
        load_analysis_run(json.dumps(payload).encode())

    assert raised.value.code == code


def test_cross_field_contradiction_fails_schema_admissibility(
    reference_bytes: bytes,
) -> None:
    payload = _payload(_run(reference_bytes))
    payload["status"]["calculation_status"] = "incomplete"

    with pytest.raises(RunJsonError) as raised:
        load_analysis_run(json.dumps(payload).encode())

    assert raised.value.code == "RUN_SCHEMA_INVALID"


def test_strict_reader_rejects_duplicate_keys_and_nonfinite_numbers(
    reference_bytes: bytes,
) -> None:
    data = analysis_run_json(_run(reference_bytes), indent=None)
    duplicate = data.replace(b"{", b'{"run_schema_version":1,', 1)
    nonfinite = data.replace(b"{", b'{"unexpected":NaN,', 1)

    for invalid in (duplicate, nonfinite):
        with pytest.raises(RunJsonError) as raised:
            load_analysis_run(invalid)
        assert raised.value.code == "RUN_JSON_INVALID"


def test_writer_refuses_an_unsealed_run(reference_bytes: bytes) -> None:
    run = _run(reference_bytes).model_copy(
        update={"artifact_hash": "sha256:" + "0" * 64}
    )

    with pytest.raises(RunJsonError) as raised:
        analysis_run_json(run)

    assert raised.value.code == "RUN_ARTIFACT_HASH_MISMATCH"
