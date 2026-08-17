"""Read and write validation reports with size and integrity checks."""

import json
import os
import tempfile
from collections.abc import Iterable
from contextlib import suppress
from math import isfinite
from pathlib import Path

from cryoopt.contracts.validation import ValidationReport
from cryoopt.contracts.validation_v2 import ValidationReportV2
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.validation_integrity import validation_checksum
from cryoopt.json_types import JsonValue
from cryoopt.normalization.project import normalize_authored_project
from cryoopt.validation_limits import (
    MAX_FREE_TEXT_LENGTH,
    MAX_PROJECT_DEPTH,
    MAX_RUN_BYTES,
)
from cryoopt.version import FINGERPRINT_POLICY, PROJECT_FINGERPRINT_POLICY_V2

MAX_VALIDATION_REPORT_BYTES = MAX_RUN_BYTES


class ValidationJsonError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def read_validation_bytes(path: str | Path) -> bytes:
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_VALIDATION_REPORT_BYTES + 1)
    if len(data) > MAX_VALIDATION_REPORT_BYTES:
        raise ValidationJsonError(
            "VALIDATION_FILE_TOO_LARGE", "validation report exceeds the size limit"
        )
    return data


def load_validation_report(data: bytes) -> ValidationReport:
    document = _load_document(data)
    version = document.get("validation_schema_version")
    if type(version) is not int or version not in (1, 2):
        raise ValidationJsonError(
            "VALIDATION_SCHEMA_INVALID", "validation schema version is unsupported"
        )
    contract = ValidationReport if version == 1 else ValidationReportV2
    try:
        report = contract.model_validate_json(data, strict=True)
    except (RecursionError, ValueError) as exc:
        raise ValidationJsonError(
            "VALIDATION_SCHEMA_INVALID",
            "validation report does not match the strict schema",
        ) from exc
    if validation_checksum(report) != report.checksum:
        raise ValidationJsonError(
            "VALIDATION_ARTIFACT_HASH_MISMATCH",
            "validation report hash does not match its persisted content",
        )
    _verify_valid_identity(report)
    return report


def validation_report_json(
    report: ValidationReport, *, indent: int | None = 2
) -> bytes:
    if validation_checksum(report) != report.checksum:
        raise ValidationJsonError(
            "VALIDATION_ARTIFACT_HASH_MISMATCH",
            "validation report hash does not match its persisted content",
        )
    _verify_valid_identity(report)
    payload = report.model_dump(mode="json", exclude_none=True)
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
    if len(data) > MAX_VALIDATION_REPORT_BYTES:
        raise ValidationJsonError(
            "VALIDATION_FILE_TOO_LARGE", "validation report exceeds the size limit"
        )
    return data


def _verify_valid_identity(report: ValidationReport) -> None:
    snapshot = report.source_project_snapshot
    if snapshot is None:
        return
    if (
        report.project_id != snapshot.project_id
        or report.project_schema_version != snapshot.schema_version
    ):
        raise ValidationJsonError(
            "VALIDATION_PROJECT_IDENTITY_MISMATCH",
            "validation report project identity contradicts its snapshot",
        )
    expected_policy = (
        PROJECT_FINGERPRINT_POLICY_V2
        if int(report.validation_schema_version) == 2
        else FINGERPRINT_POLICY
    )
    if report.fingerprint_policy != expected_policy:
        raise ValidationJsonError(
            "VALIDATION_FINGERPRINT_POLICY_MISMATCH",
            "validation report uses an unsupported fingerprint policy",
        )
    expected = input_fingerprint(normalize_authored_project(snapshot))
    if report.input_fingerprint != expected:
        raise ValidationJsonError(
            "VALIDATION_INPUT_FINGERPRINT_MISMATCH",
            "validation report fingerprint contradicts its project snapshot",
        )


def write_validation_report(path: str | Path, report: ValidationReport) -> None:
    destination = Path(path)
    data = validation_report_json(report)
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
    if len(data) > MAX_VALIDATION_REPORT_BYTES:
        raise ValidationJsonError(
            "VALIDATION_FILE_TOO_LARGE", "validation report exceeds the size limit"
        )
    try:
        value = json.loads(
            data.decode("utf-8"),
            parse_constant=_reject_nonfinite,
            object_pairs_hook=_unique_object,
        )
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        RecursionError,
        ValueError,
    ) as exc:
        raise ValidationJsonError(
            "VALIDATION_JSON_INVALID",
            "validation report is not strict UTF-8 JSON",
        ) from exc
    if not isinstance(value, dict):
        raise ValidationJsonError(
            "VALIDATION_JSON_INVALID", "validation report root must be an object"
        )
    _check_limits(value)
    return value


def _reject_nonfinite(token: str) -> None:
    del token
    raise ValueError("non-finite JSON numbers are prohibited")


def _unique_object(pairs: Iterable[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def _check_limits(value: JsonValue, depth: int = 0) -> None:
    if depth > MAX_PROJECT_DEPTH:
        raise ValidationJsonError(
            "VALIDATION_JSON_INVALID", "validation report nesting exceeds the limit"
        )
    if isinstance(value, dict):
        for key, item in value.items():
            if len(key) > MAX_FREE_TEXT_LENGTH:
                _text_limit()
            _check_limits(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_limits(item, depth + 1)
    elif isinstance(value, float) and not isfinite(value):
        raise ValidationJsonError(
            "VALIDATION_JSON_INVALID", "validation report numbers must be finite"
        )
    elif isinstance(value, str) and len(value) > MAX_FREE_TEXT_LENGTH:
        _text_limit()


def _text_limit() -> None:
    raise ValidationJsonError(
        "VALIDATION_JSON_INVALID", "validation report text exceeds the limit"
    )


__all__ = [
    "MAX_VALIDATION_REPORT_BYTES",
    "ValidationJsonError",
    "load_validation_report",
    "read_validation_bytes",
    "validation_report_json",
    "write_validation_report",
]
