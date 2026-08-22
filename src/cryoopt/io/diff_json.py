"""Read and write scenario diffs with size and integrity checks."""

import json
import os
import tempfile
from collections.abc import Iterable
from contextlib import suppress
from math import isfinite
from pathlib import Path

from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.contracts.result_serialization import result_json_payload
from cryoopt.io.diff_integrity import (
    diff_checksum,
    diff_fingerprint,
)
from cryoopt.json_types import JsonValue
from cryoopt.validation_limits import (
    MAX_DIFF_BYTES,
    MAX_FREE_TEXT_LENGTH,
    MAX_PROJECT_DEPTH,
)


class DiffJsonError(ValueError):
    """The scenario diff failed a format or integrity check."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def read_diff_bytes(path: str | Path) -> bytes:
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_DIFF_BYTES + 1)
    if len(data) > MAX_DIFF_BYTES:
        raise DiffJsonError("COMPARISON_FILE_TOO_LARGE", _size_message())
    return data


def load_scenario_diff(
    data: bytes,
) -> ScenarioDiff | ScenarioDiffV2:
    """Read a scenario diff and verify its fingerprint and checksum."""
    document = _load_document(data)
    try:
        version = document.get("comparison_schema_version", 1)
        if type(version) is not int or version not in (1, 2):
            raise ValueError("unsupported scenario diff schema version")
        contract = ScenarioDiffV2 if version == 2 else ScenarioDiff
        diff = contract.model_validate_json(data, strict=True)
    except (RecursionError, ValueError) as exc:
        raise DiffJsonError(
            "COMPARISON_SCHEMA_INVALID",
            "scenario diff does not match the strict schema",
        ) from exc
    _verify_diff(diff)
    return diff


def scenario_diff_json(diff: ScenarioDiff, *, indent: int | None = 2) -> bytes:
    _verify_diff(diff)
    payload = result_json_payload(diff)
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
    if len(data) > MAX_DIFF_BYTES:
        raise DiffJsonError("COMPARISON_FILE_TOO_LARGE", _size_message())
    return data


def write_scenario_diff(path: str | Path, diff: ScenarioDiff) -> None:
    destination = Path(path)
    data = scenario_diff_json(diff)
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


def _verify_diff(diff: ScenarioDiff) -> None:
    if diff_fingerprint(diff) != diff.diff_fingerprint:
        raise DiffJsonError(
            "COMPARISON_FINGERPRINT_MISMATCH",
            "scenario diff fingerprint does not match its scientific content",
        )
    if diff_checksum(diff) != diff.checksum:
        raise DiffJsonError(
            "COMPARISON_ARTIFACT_HASH_MISMATCH",
            "scenario diff file checksum does not match its persisted content",
        )


def _load_document(data: bytes) -> dict[str, JsonValue]:
    if len(data) > MAX_DIFF_BYTES:
        raise DiffJsonError("COMPARISON_FILE_TOO_LARGE", _size_message())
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
        raise DiffJsonError(
            "COMPARISON_JSON_INVALID", "scenario diff is not strict UTF-8 JSON"
        ) from exc
    if not isinstance(value, dict):
        raise DiffJsonError(
            "COMPARISON_JSON_INVALID", "scenario diff root must be a JSON object"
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
        raise DiffJsonError(
            "COMPARISON_JSON_INVALID", "scenario diff nesting exceeds the limit"
        )
    if isinstance(value, dict):
        for key, item in value.items():
            if len(key) > MAX_FREE_TEXT_LENGTH:
                raise DiffJsonError(
                    "COMPARISON_JSON_INVALID", "scenario diff text exceeds the limit"
                )
            _check_limits(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_limits(item, depth + 1)
    elif isinstance(value, float) and not isfinite(value):
        raise DiffJsonError(
            "COMPARISON_JSON_INVALID", "scenario diff numbers must be finite"
        )
    elif isinstance(value, str) and len(value) > MAX_FREE_TEXT_LENGTH:
        raise DiffJsonError(
            "COMPARISON_JSON_INVALID", "scenario diff text exceeds the limit"
        )


def _size_message() -> str:
    return f"scenario diff exceeds {MAX_DIFF_BYTES} bytes"


__all__ = [
    "DiffJsonError",
    "load_scenario_diff",
    "read_diff_bytes",
    "scenario_diff_json",
    "write_scenario_diff",
]
