"""Read size-limited CI reports and reject duplicate JSON keys."""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any, cast

type JsonObject = dict[str, Any]
MAX_EVIDENCE_JSON_BYTES = 4 * 1024 * 1024


class MatrixEvidenceError(ValueError):
    pass


def read_object(path: Path) -> JsonObject:
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError("evidence JSON must be a regular file")
        with path.open("rb") as stream:
            data = stream.read(MAX_EVIDENCE_JSON_BYTES + 1)
        if len(data) > MAX_EVIDENCE_JSON_BYTES:
            raise ValueError("evidence JSON exceeds the size limit")
        value = json.loads(
            data.decode("utf-8"),
            parse_constant=_invalid_number,
            object_pairs_hook=_unique_object,
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise MatrixEvidenceError(f"invalid evidence JSON: {path}") from exc
    return object_value(value, str(path))


def object_value(value: object, label: str) -> JsonObject:
    if not isinstance(value, dict):
        raise MatrixEvidenceError(f"{label} must be an object")
    return cast(JsonObject, value)


def sha256(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise MatrixEvidenceError(f"CI output is not a regular file: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return f"sha256:{digest.hexdigest()}"


def _unique_object(pairs: Iterable[tuple[str, Any]]) -> JsonObject:
    result: JsonObject = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def _invalid_number(token: str) -> None:
    raise ValueError(f"non-finite number: {token}")


__all__ = [
    "JsonObject",
    "MatrixEvidenceError",
    "object_value",
    "read_object",
    "sha256",
]
