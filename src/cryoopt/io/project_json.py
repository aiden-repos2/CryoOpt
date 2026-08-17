"""Strict bounded JSON project input boundary."""

import json
import os
import tempfile
from collections.abc import Iterable
from contextlib import suppress
from math import isfinite
from pathlib import Path

from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.project_v2 import SystemProjectV2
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
    data = (
        json.dumps(parsed, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode()
    if len(data) > MAX_PROJECT_BYTES:
        raise ProjectJsonError(f"project exceeds {MAX_PROJECT_BYTES} bytes")
    return data


def load_system_project(data: bytes) -> SystemProject:
    """Load one strict project contract after all JSON boundary checks."""
    document = load_project_json(data)
    version = document.get("schema_version")
    if type(version) is not int or version not in (1, 2):
        raise ProjectJsonError("project schema version 1 or 2 must be explicit")
    contract = SystemProject if version == 1 else SystemProjectV2
    try:
        return contract.model_validate_json(data, strict=True)
    except (RecursionError, ValueError) as exc:
        raise ProjectJsonError(
            "project does not match the strict project schema"
        ) from exc


def read_system_project(path: str | Path) -> SystemProject:
    return load_system_project(read_project_bytes(path))


def write_system_project(path: str | Path, project: SystemProject) -> None:
    destination = Path(path)
    data = canonical_project_json(project)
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


__all__ = [
    "ProjectJsonError",
    "canonical_project_json",
    "load_project_json",
    "load_system_project",
    "read_project_bytes",
    "read_system_project",
    "write_system_project",
]
