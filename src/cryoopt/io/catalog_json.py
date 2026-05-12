"""Bounded catalog JSON parsing and canonical payload hashing."""

import json
from collections.abc import Mapping
from pathlib import Path

from cryoopt.contracts.catalog_file import CatalogFile
from cryoopt.fingerprint_encoding import canonical_json_fingerprint
from cryoopt.io.catalog_json_parsing import CatalogJsonError, parse_catalog_json
from cryoopt.json_types import JsonValue
from cryoopt.version import CATALOG_HASH_POLICY

MAX_CATALOG_BYTES = 50 * 1024 * 1024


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
    return parse_catalog_json(data, max_bytes=MAX_CATALOG_BYTES)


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
    records = payload.get("records")
    if isinstance(records, list):
        payload["records"] = _canonical_records(records)
    try:
        return canonical_json_fingerprint(payload)
    except (TypeError, ValueError) as exc:
        raise CatalogJsonError("CATALOG_JSON_INVALID", str(exc)) from exc


def load_catalog_file(data: bytes) -> CatalogFile:
    """Load one strict typed catalog and verify its canonical content hash."""
    document = load_catalog_json(data)
    try:
        catalog = CatalogFile.model_validate_json(data, strict=True)
    except (RecursionError, ValueError) as exc:
        raise CatalogJsonError(
            "CATALOG_SCHEMA_INVALID",
            "catalog does not match the strict catalog schema",
        ) from exc
    _verify_catalog_hash(catalog, document)
    return catalog


def read_catalog_file(path: str | Path) -> CatalogFile:
    return load_catalog_file(read_catalog_bytes(path))


def canonical_catalog_json(catalog: CatalogFile) -> bytes:
    payload = verified_catalog_payload(catalog)
    data = (
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode()
    if len(data) > MAX_CATALOG_BYTES:
        raise CatalogJsonError(
            "CATALOG_FILE_TOO_LARGE", f"catalog exceeds {MAX_CATALOG_BYTES} bytes"
        )
    return data


def verified_catalog_payload(catalog: CatalogFile) -> dict[str, JsonValue]:
    """Retain hash-significant omitted defaults and explicit nulls when present."""
    canonical = catalog.model_dump(mode="json", exclude_none=True)
    if catalog_content_hash(canonical) == catalog.manifest.content_hash:
        return canonical
    authored = catalog.model_dump(mode="json", exclude_unset=True)
    _verify_catalog_hash(catalog, authored)
    return authored


def _verify_catalog_hash(
    catalog: CatalogFile, document: Mapping[str, JsonValue]
) -> None:
    actual = catalog_content_hash(document)
    expected = catalog.manifest.content_hash
    if actual != expected:
        raise CatalogJsonError(
            "CATALOG_HASH_MISMATCH",
            "catalog content hash does not match its canonical payload",
            context={"expected_hash": expected, "actual_hash": actual},
        )


def _canonical_records(records: list[JsonValue]) -> list[JsonValue]:
    keys: list[tuple[str, str, str]] = []
    for entry in records:
        if not isinstance(entry, dict):
            return records
        record = entry.get("record")
        if not isinstance(record, dict):
            return records
        values = (
            entry.get("record_type"),
            record.get("record_id"),
            record.get("record_version"),
        )
        if not all(isinstance(item, str) for item in values):
            return records
        keys.append((str(values[0]), str(values[1]), str(values[2])))
    paired = zip(keys, records, strict=True)
    return [item for _, item in sorted(paired, key=lambda pair: pair[0])]


__all__ = [
    "CATALOG_HASH_POLICY",
    "MAX_CATALOG_BYTES",
    "CatalogJsonError",
    "canonical_catalog_json",
    "catalog_content_hash",
    "load_catalog_file",
    "load_catalog_json",
    "read_catalog_bytes",
    "read_catalog_file",
]
