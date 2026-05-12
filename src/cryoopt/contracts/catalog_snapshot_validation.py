"""Validate the consumed catalog dependency closure in a persisted run."""

from collections.abc import Iterator, Mapping, Sequence
from typing import TYPE_CHECKING

from cryoopt.contracts.catalog import RecordReference
from cryoopt.contracts.project import Scenario
from cryoopt.contracts.record_references import record_references

if TYPE_CHECKING:
    from cryoopt.contracts.run import CatalogSnapshotEntry

type RecordKey = tuple[str, str, str]


def validate_catalog_snapshot(
    scenario: Scenario, entries: tuple["CatalogSnapshotEntry", ...]
) -> None:
    indexed = {
        (item.catalog_id, item.record_id, item.record_version): item for item in entries
    }
    pending = list(record_references(scenario.system))
    consumed: set[RecordKey] = set()
    legacy_snapshot = False
    while pending:
        reference = pending.pop()
        key = (reference.catalog_id, reference.record_id, reference.record_version)
        if key in consumed:
            continue
        entry = indexed.get(key)
        if entry is None:
            raise ValueError("run catalog snapshot must pin every consumed record")
        consumed.add(key)
        if entry.record_snapshot is None:
            legacy_snapshot = True
        else:
            pending.extend(_snapshot_references(entry.record_snapshot))
    # Early v1 runs omitted catalog records. Rebuild the dependencies
    # from the expanded scenario and verify each checksum.
    if not legacy_snapshot and set(indexed) != consumed:
        raise ValueError("run catalog snapshot contains unconsumed records")


def _snapshot_references(value: object) -> Iterator[RecordReference]:
    if isinstance(value, Mapping):
        if value.get("source_kind") == "catalog":
            yield RecordReference.model_validate(dict(value), strict=True)
        else:
            for item in value.values():
                yield from _snapshot_references(item)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            yield from _snapshot_references(item)
