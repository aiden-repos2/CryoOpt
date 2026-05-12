"""Verify that each resolved material matches the requested catalog entry."""

from typing import cast

from cryoopt.contracts.run import CatalogSnapshotEntry
from cryoopt.io.run_fingerprints import scientific_payload_fingerprint
from cryoopt.json_types import JsonValue

type RecordKey = tuple[str, str, str]


def catalog_intent_matches(
    expected: JsonValue,
    actual: JsonValue,
    records: dict[RecordKey, CatalogSnapshotEntry],
) -> bool:
    consumed: set[RecordKey] = set()
    return _intent_matches(expected, actual, records, frozenset(), consumed) and (
        consumed == set(records)
    )


def _intent_matches(
    expected: JsonValue,
    actual: JsonValue,
    records: dict[RecordKey, CatalogSnapshotEntry],
    ancestors: frozenset[RecordKey],
    consumed: set[RecordKey],
) -> bool:
    if isinstance(expected, dict):
        if expected.get("source_kind") == "catalog":
            return _resolved_reference_matches(
                expected, actual, records, ancestors, consumed
            )
        if not isinstance(actual, dict) or expected.keys() != actual.keys():
            return False
        return all(
            _intent_matches(value, actual[key], records, ancestors, consumed)
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(expected) == len(actual)
            and all(
                _intent_matches(left, right, records, ancestors, consumed)
                for left, right in zip(expected, actual, strict=True)
            )
        )
    return expected == actual


def _resolved_reference_matches(
    reference: dict[str, JsonValue],
    actual: JsonValue,
    records: dict[RecordKey, CatalogSnapshotEntry],
    ancestors: frozenset[RecordKey],
    consumed: set[RecordKey],
) -> bool:
    if not isinstance(actual, dict) or actual.get("source_kind") != "inline":
        return False
    identity = (
        reference.get("catalog_id"),
        reference.get("record_id"),
        reference.get("record_version"),
    )
    if any(not isinstance(item, str) for item in identity):
        return False
    key = (str(identity[0]), str(identity[1]), str(identity[2]))
    entry = records.get(key)
    if entry is None or key in ancestors:
        return False
    if actual.get("record_id") != key[1] or actual.get("record_version") != key[2]:
        return False
    consumed.add(key)
    if entry.record_snapshot is not None:
        snapshot = cast(
            JsonValue,
            entry.model_dump(mode="json", exclude_none=True)["record_snapshot"],
        )
        return scientific_payload_fingerprint(
            snapshot
        ) == entry.record_hash and _intent_matches(
            snapshot, actual, records, ancestors | {key}, consumed
        )
    # Legacy runs did not retain the original catalog payload.
    restored = _restore_nested_references(actual, records, consumed, preserve_root=True)
    return scientific_payload_fingerprint(restored) == entry.record_hash


def _restore_nested_references(
    value: JsonValue,
    records: dict[RecordKey, CatalogSnapshotEntry],
    consumed: set[RecordKey],
    *,
    preserve_root: bool = False,
) -> JsonValue:
    if isinstance(value, list):
        return [_restore_nested_references(item, records, consumed) for item in value]
    if not isinstance(value, dict):
        return value
    restored = {
        key: _restore_nested_references(item, records, consumed)
        for key, item in value.items()
    }
    if preserve_root or restored.get("source_kind") != "inline":
        return restored
    record_id = restored.get("record_id")
    record_version = restored.get("record_version")
    if not isinstance(record_id, str) or not isinstance(record_version, str):
        return restored
    record_hash = scientific_payload_fingerprint(restored)
    matches = tuple(
        item
        for item in records.values()
        if item.record_id == record_id
        and item.record_version == record_version
        and item.record_hash == record_hash
    )
    if len(matches) != 1:
        return restored
    entry = matches[0]
    consumed.add((entry.catalog_id, entry.record_id, entry.record_version))
    return {
        "source_kind": "catalog",
        "catalog_id": entry.catalog_id,
        "record_id": entry.record_id,
        "record_version": entry.record_version,
    }
