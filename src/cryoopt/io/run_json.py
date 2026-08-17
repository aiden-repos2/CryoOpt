"""Read and write saved runs with size and integrity checks."""

import json
import os
import tempfile
from collections.abc import Iterable
from contextlib import suppress
from math import isfinite
from pathlib import Path
from typing import cast

from cryoopt.contracts.result_serialization import result_json_payload
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.io.model_evidence import (
    ModelEvidenceMismatchError,
    ModelEvidenceUnavailableError,
    PackagedEvidenceError,
)
from cryoopt.io.run_fingerprints import scientific_payload_fingerprint
from cryoopt.io.run_integrity import (
    authored_project_snapshot,
    result_fingerprint,
    run_checksum,
    selected_scenario_snapshot,
    source_scenario_matches_calculation,
    verify_run_model_evidence,
)
from cryoopt.json_types import JsonValue
from cryoopt.validation_limits import (
    MAX_FREE_TEXT_LENGTH,
    MAX_PROJECT_DEPTH,
    MAX_RUN_BYTES,
)


class RunJsonError(ValueError):
    """The run failed a format or integrity check."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def read_run_bytes(path: str | Path) -> bytes:
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_RUN_BYTES + 1)
    if len(data) > MAX_RUN_BYTES:
        raise RunJsonError("RUN_FILE_TOO_LARGE", _size_message())
    return data


def load_analysis_run(data: bytes) -> AnalysisRun:
    """Parse one run and recompute every self-contained identity."""
    document = _load_document(data)
    version = document.get("run_schema_version")
    if type(version) is not int or version not in (1, 2):
        raise RunJsonError("RUN_SCHEMA_INVALID", "run schema version is unsupported")
    contract = AnalysisRun if version == 1 else AnalysisRunV2
    try:
        run = contract.model_validate_json(data, strict=True)
    except (RecursionError, ValueError) as exc:
        raise RunJsonError(
            "RUN_SCHEMA_INVALID", "run does not match the strict schema"
        ) from exc
    _verify_run(run)
    return run


def analysis_run_json(run: AnalysisRun, *, indent: int | None = 2) -> bytes:
    _verify_run(run)
    payload = result_json_payload(run)
    _check_limits(payload)
    data = (
        json.dumps(
            payload,
            indent=indent,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":") if indent is None else None,
        )
        + "\n"
    ).encode()
    if len(data) > MAX_RUN_BYTES:
        raise RunJsonError("RUN_FILE_TOO_LARGE", _size_message())
    return data


def _verify_run(run: AnalysisRun) -> None:
    snapshots = run.input.model_dump(mode="json")
    project_snapshot = cast(JsonValue, snapshots["normalized_project_snapshot"])
    scenario_snapshot = cast(JsonValue, snapshots["normalized_snapshot"])
    try:
        expected_project = authored_project_snapshot(run)
        expected_scenario = selected_scenario_snapshot(run)
        source_matches = source_scenario_matches_calculation(run)
    except (TypeError, ValueError) as exc:
        raise RunJsonError(
            "RUN_SOURCE_INTENT_INVALID",
            "run calculation snapshot cannot be derived from its source intent",
        ) from exc
    if (
        scientific_payload_fingerprint(project_snapshot)
        != run.input.project_fingerprint
    ):
        raise RunJsonError(
            "RUN_PROJECT_FINGERPRINT_MISMATCH",
            "run project fingerprint does not match its normalized snapshot",
        )
    if project_snapshot != expected_project:
        raise RunJsonError(
            "RUN_PROJECT_SNAPSHOT_MISMATCH",
            "run normalized project contradicts its embedded source project",
        )
    if (
        scientific_payload_fingerprint(expected_project)
        != run.input.project_fingerprint
    ):
        raise RunJsonError(
            "RUN_PROJECT_FINGERPRINT_MISMATCH",
            "run project fingerprint does not match its embedded source project",
        )
    if not source_matches:
        raise RunJsonError(
            "RUN_SCENARIO_SOURCE_MISMATCH",
            "run calculation scenario contradicts its selected source intent",
        )
    if scientific_payload_fingerprint(scenario_snapshot) != run.input.input_fingerprint:
        raise RunJsonError(
            "RUN_INPUT_FINGERPRINT_MISMATCH",
            "run scenario fingerprint does not match its normalized snapshot",
        )
    if scenario_snapshot != expected_scenario:
        raise RunJsonError(
            "RUN_SCENARIO_SNAPSHOT_MISMATCH",
            "run normalized scenario contradicts its calculation snapshot",
        )
    if scientific_payload_fingerprint(expected_scenario) != run.input.input_fingerprint:
        raise RunJsonError(
            "RUN_INPUT_FINGERPRINT_MISMATCH",
            "run scenario fingerprint does not match its calculation snapshot",
        )
    try:
        verify_run_model_evidence(run)
    except (ModelEvidenceMismatchError, ModelEvidenceUnavailableError) as exc:
        raise RunJsonError(
            "RUN_MODEL_EVIDENCE_MISMATCH",
            "run model evidence does not match the packaged authoritative manifest",
        ) from exc
    except PackagedEvidenceError as exc:
        raise RunJsonError(
            "RUN_MODEL_EVIDENCE_UNAVAILABLE",
            "packaged authoritative model evidence cannot be verified",
        ) from exc
    if result_fingerprint(run) != run.result_fingerprint:
        raise RunJsonError(
            "RUN_RESULT_FINGERPRINT_MISMATCH",
            "run result fingerprint does not match its scientific content",
        )
    if run_checksum(run) != run.checksum:
        raise RunJsonError(
            "RUN_ARTIFACT_HASH_MISMATCH",
            "run checksum does not match its persisted content",
        )


def write_analysis_run(path: str | Path, run: AnalysisRun) -> None:
    destination = Path(path)
    data = analysis_run_json(run)
    destination.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", dir=destination.parent
    )
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, destination)
    except BaseException:
        with suppress(FileNotFoundError):
            os.unlink(temporary_name)
        raise


def _load_document(data: bytes) -> dict[str, JsonValue]:
    if len(data) > MAX_RUN_BYTES:
        raise RunJsonError("RUN_FILE_TOO_LARGE", _size_message())
    try:
        text = data.decode("utf-8")
        value = json.loads(
            text,
            parse_constant=_reject_nonfinite,
            object_pairs_hook=_unique_object,
        )
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        RecursionError,
        ValueError,
    ) as exc:
        raise RunJsonError("RUN_JSON_INVALID", "run is not strict UTF-8 JSON") from exc
    if not isinstance(value, dict):
        raise RunJsonError("RUN_JSON_INVALID", "run root must be a JSON object")
    _check_limits(value)
    return value


def _reject_nonfinite(token: str) -> None:
    raise ValueError(f"non-finite JSON number {token!r} is prohibited")


def _unique_object(pairs: Iterable[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def _check_limits(value: JsonValue, depth: int = 0) -> None:
    if depth > MAX_PROJECT_DEPTH:
        raise RunJsonError("RUN_JSON_INVALID", "run nesting exceeds the limit")
    if isinstance(value, dict):
        for key, item in value.items():
            if len(key) > MAX_FREE_TEXT_LENGTH:
                raise RunJsonError("RUN_JSON_INVALID", "run text exceeds the limit")
            _check_limits(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_limits(item, depth + 1)
    elif isinstance(value, float) and not isfinite(value):
        raise RunJsonError("RUN_JSON_INVALID", "run numbers must be finite")
    elif isinstance(value, str) and len(value) > MAX_FREE_TEXT_LENGTH:
        raise RunJsonError("RUN_JSON_INVALID", "run text exceeds the limit")


def _size_message() -> str:
    return f"run exceeds {MAX_RUN_BYTES} bytes"


__all__ = [
    "RunJsonError",
    "analysis_run_json",
    "load_analysis_run",
    "read_run_bytes",
    "write_analysis_run",
]
