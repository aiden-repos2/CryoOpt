"""Read and write reproducibility reports with size and integrity checks."""

import json
import os
import tempfile
from collections.abc import Iterable
from contextlib import suppress
from math import isfinite
from pathlib import Path

from cryoopt.contracts.reproducibility import ReproducibilityReport
from cryoopt.io.run_fingerprints import document_checksum
from cryoopt.json_types import JsonValue
from cryoopt.validation_limits import (
    MAX_FREE_TEXT_LENGTH,
    MAX_PROJECT_DEPTH,
    MAX_RUN_BYTES,
)


class ReproducibilityJsonError(ValueError):
    """A reproducibility report is malformed or fails integrity checks."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def read_reproducibility_bytes(path: str | Path) -> bytes:
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_RUN_BYTES + 1)
    if len(data) > MAX_RUN_BYTES:
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_FILE_TOO_LARGE", _size_message()
        )
    return data


def load_reproducibility_report(data: bytes) -> ReproducibilityReport:
    _load_document(data)
    try:
        report = ReproducibilityReport.model_validate_json(data, strict=True)
    except (RecursionError, ValueError) as exc:
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_SCHEMA_INVALID",
            "reproducibility report does not match the strict schema",
        ) from exc
    if report_checksum(report) != report.checksum:
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_ARTIFACT_HASH_MISMATCH",
            "reproducibility file checksum does not match its persisted content",
        )
    return report


def reproducibility_report_json(
    report: ReproducibilityReport, *, indent: int | None = 2
) -> bytes:
    _verify_report(report)
    payload = report.model_dump(mode="json", exclude_none=True)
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
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_FILE_TOO_LARGE", _size_message()
        )
    return data


def write_reproducibility_report(
    path: str | Path, report: ReproducibilityReport
) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = reproducibility_report_json(report)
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


def report_checksum(report: ReproducibilityReport) -> str:
    payload = report.model_dump(mode="json", exclude_none=True)
    return document_checksum(payload)


def seal_reproducibility_report(
    report: ReproducibilityReport,
) -> ReproducibilityReport:
    return report.model_copy(update={"artifact_hash": report_checksum(report)})


def _verify_report(report: ReproducibilityReport) -> None:
    if report_checksum(report) != report.checksum:
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_ARTIFACT_HASH_MISMATCH",
            "reproducibility file checksum does not match its persisted content",
        )


def _load_document(data: bytes) -> dict[str, JsonValue]:
    if len(data) > MAX_RUN_BYTES:
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_FILE_TOO_LARGE", _size_message()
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
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_JSON_INVALID",
            "reproducibility report is not strict UTF-8 JSON",
        ) from exc
    if not isinstance(value, dict):
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_JSON_INVALID",
            "reproducibility report root must be a JSON object",
        )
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
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_JSON_INVALID",
            "reproducibility report nesting exceeds the limit",
        )
    if isinstance(value, dict):
        for key, item in value.items():
            if len(key) > MAX_FREE_TEXT_LENGTH:
                _text_error()
            _check_limits(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_limits(item, depth + 1)
    elif isinstance(value, float) and not isfinite(value):
        raise ReproducibilityJsonError(
            "REPRODUCIBILITY_JSON_INVALID",
            "reproducibility report numbers must be finite",
        )
    elif isinstance(value, str) and len(value) > MAX_FREE_TEXT_LENGTH:
        _text_error()


def _text_error() -> None:
    raise ReproducibilityJsonError(
        "REPRODUCIBILITY_JSON_INVALID",
        "reproducibility report text exceeds the limit",
    )


def _size_message() -> str:
    return f"reproducibility report exceeds {MAX_RUN_BYTES} bytes"


__all__ = [
    "ReproducibilityJsonError",
    "load_reproducibility_report",
    "read_reproducibility_bytes",
    "report_checksum",
    "reproducibility_report_json",
    "seal_reproducibility_report",
    "write_reproducibility_report",
]
