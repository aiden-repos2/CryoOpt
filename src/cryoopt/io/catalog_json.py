"""Bounded catalog JSON parsing and canonical payload hashing."""

import json
from collections.abc import Iterable, Mapping
from math import isfinite
from pathlib import Path
from types import MappingProxyType

from cryoopt.io.fingerprint_encoding import canonical_json_fingerprint
from cryoopt.json_types import JsonValue
from cryoopt.validation_limits import (
    MAX_FREE_TEXT_LENGTH,
    MAX_PROJECT_BYTES,
    MAX_PROJECT_DEPTH,
)
from cryoopt.version import CATALOG_HASH_POLICY

MAX_CATALOG_BYTES = MAX_PROJECT_BYTES

type CatalogJsonContextValue = str | tuple[str, ...]


class CatalogJsonError(ValueError):
    """Stable catalog input failure suitable for application conversion."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        context: Mapping[str, CatalogJsonContextValue] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.context = MappingProxyType(dict(context or {}))


def read_catalog_bytes(path: str | Path) -> bytes:
    """Read at most one byte beyond the accepted catalog size."""
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_CATALOG_BYTES + 1)
    if len(data) > MAX_CATALOG_BYTES:
        raise CatalogJsonError(
            "CATALOG_FILE_TOO_LARGE",
            f"catalog exceeds {MAX_CATALOG_BYTES} bytes",
        )
    return data


def load_catalog_json(data: bytes) -> dict[str, JsonValue]:
    """Parse one bounded strict JSON object without interpreting its schema."""
    if len(data) > MAX_CATALOG_BYTES:
        raise CatalogJsonError(
            "CATALOG_FILE_TOO_LARGE",
            f"catalog exceeds {MAX_CATALOG_BYTES} bytes",
        )
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CatalogJsonError(
            "CATALOG_JSON_INVALID", "catalog is not valid UTF-8"
        ) from exc
    try:
        value = json.loads(
            text,
            parse_constant=_reject_nonfinite,
            object_pairs_hook=_unique_object,
        )
    except (json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise CatalogJsonError("CATALOG_JSON_INVALID", str(exc)) from exc
    if not isinstance(value, dict):
        raise CatalogJsonError(
            "CATALOG_JSON_INVALID", "catalog root must be a JSON object"
        )
    _check_limits(value)
    return value


def catalog_content_hash(document: Mapping[str, JsonValue]) -> str:
    """Hash canonical content excluding only manifest.content_hash."""
    manifest = document.get("manifest")
    if not isinstance(manifest, dict):
        raise CatalogJsonError(
            "CATALOG_SCHEMA_INVALID", "catalog manifest must be a JSON object"
        )
    payload: dict[str, JsonValue] = dict(document)
    payload["manifest"] = {
        key: value for key, value in manifest.items() if key != "content_hash"
    }
    try:
        return canonical_json_fingerprint(payload)
    except (TypeError, ValueError) as exc:
        raise CatalogJsonError("CATALOG_JSON_INVALID", str(exc)) from exc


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
        raise CatalogJsonError(
            "CATALOG_JSON_INVALID",
            f"catalog nesting exceeds {MAX_PROJECT_DEPTH}",
        )
    if isinstance(value, dict):
        for key, item in value.items():
            if len(key) > MAX_FREE_TEXT_LENGTH:
                _raise_text_limit()
            _check_limits(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _check_limits(item, depth + 1)
    elif isinstance(value, float) and not isfinite(value):
        raise CatalogJsonError(
            "CATALOG_JSON_INVALID", "non-finite JSON numbers are prohibited"
        )
    elif isinstance(value, str) and len(value) > MAX_FREE_TEXT_LENGTH:
        _raise_text_limit()


def _raise_text_limit() -> None:
    raise CatalogJsonError(
        "CATALOG_JSON_INVALID", "catalog text exceeds the character limit"
    )


__all__ = [
    "CATALOG_HASH_POLICY",
    "MAX_CATALOG_BYTES",
    "CatalogJsonError",
    "catalog_content_hash",
    "load_catalog_json",
    "read_catalog_bytes",
]
