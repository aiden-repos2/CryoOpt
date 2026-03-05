"""Strict bounded JSON project input boundary."""

import json
from collections.abc import Iterable
from math import isfinite
from pathlib import Path

from cryoopt.contracts.project import SystemProject
from cryoopt.json_types import JsonValue
from cryoopt.validation_limits import (
    MAX_FREE_TEXT_LENGTH,
    MAX_PROJECT_BYTES,
    MAX_PROJECT_DEPTH,
)


class ProjectJsonError(ValueError):
    pass


def read_project_bytes(path: str | Path) -> bytes:
    """Read at most one byte beyond the accepted project size."""
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_PROJECT_BYTES + 1)
    if len(data) > MAX_PROJECT_BYTES:
        raise ProjectJsonError(f"project exceeds {MAX_PROJECT_BYTES} bytes")
    return data


def load_project_json(data: bytes) -> dict[str, JsonValue]:
    if len(data) > MAX_PROJECT_BYTES:
        raise ProjectJsonError(f"project exceeds {MAX_PROJECT_BYTES} bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ProjectJsonError("project is not valid UTF-8") from exc
    try:
        value = json.loads(
            text,
            parse_constant=_reject_nonfinite,
            object_pairs_hook=_unique_object,
        )
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise ProjectJsonError(str(exc)) from exc
    if not isinstance(value, dict):
        raise ProjectJsonError("project root must be a JSON object")
    _check_depth(value)
    return value


def canonical_project_json(project: SystemProject) -> bytes:
    text = project.model_dump_json(indent=2, exclude_none=True)
    parsed = json.loads(text)
    return (
        json.dumps(parsed, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode()


def _reject_nonfinite(token: str) -> None:
    raise ValueError(f"non-finite JSON number {token!r} is prohibited")


def _unique_object(pairs: Iterable[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key {key!r}")
        result[key] = value
    return result


def _check_depth(value: JsonValue, depth: int = 0) -> None:
    if depth > MAX_PROJECT_DEPTH:
        raise ProjectJsonError(f"project nesting exceeds {MAX_PROJECT_DEPTH}")
    if isinstance(value, dict):
        for key, item in value.items():
            if len(key) > MAX_FREE_TEXT_LENGTH:
                raise ProjectJsonError("project text exceeds the character limit")
            _check_depth(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_depth(item, depth + 1)
    elif isinstance(value, float) and not isfinite(value):
        raise ProjectJsonError("non-finite JSON numbers are prohibited")
    elif isinstance(value, str) and len(value) > MAX_FREE_TEXT_LENGTH:
        raise ProjectJsonError("project text exceeds the character limit")
