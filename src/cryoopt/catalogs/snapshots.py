"""Typed records contained by one immutable catalog snapshot."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TypeVar

from cryoopt.catalogs.errors import CatalogResolutionError
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import CatalogManifestReference, RecordReference
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.provenance import ReviewDecision
from cryoopt.contracts.thermal_paths import InlineRadiationRecord

type CatalogRecord = (
    InlineMaterialRecord
    | InlineCapacityRecord
    | InlineRadiationRecord
    | InlineCableRecord
)

_RecordT = TypeVar(
    "_RecordT",
    InlineMaterialRecord,
    InlineCapacityRecord,
    InlineRadiationRecord,
    InlineCableRecord,
)
_CATALOG_RECORD_TYPES = (
    InlineMaterialRecord,
    InlineCapacityRecord,
    InlineRadiationRecord,
    InlineCableRecord,
)


@dataclass(frozen=True, slots=True)
class CatalogRecordEntry:
    """A typed catalog record and its explicit review decision."""

    record: CatalogRecord
    review_decision: ReviewDecision

    def __post_init__(self) -> None:
        if not isinstance(self.record, _CATALOG_RECORD_TYPES):
            raise TypeError("catalog entries require a supported inline record")
        if not isinstance(self.review_decision, ReviewDecision):
            raise TypeError("catalog review decision must be a ReviewDecision")


@dataclass(frozen=True, slots=True)
class CatalogSnapshot:
    """One exact catalog manifest and its immutable record set."""

    manifest: CatalogManifestReference
    records: tuple[CatalogRecordEntry, ...]
    _records_by_key: Mapping[tuple[str, str], CatalogRecordEntry] = field(
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        records = tuple(self.records)
        index: dict[tuple[str, str], CatalogRecordEntry] = {}
        for entry in records:
            key = (entry.record.record_id, entry.record.record_version)
            if key in index:
                raise CatalogResolutionError(
                    "CAT_DUPLICATE_RECORD",
                    "catalog snapshot contains a duplicate record key",
                    context={
                        "catalog_id": self.manifest.catalog_id,
                        "record_id": key[0],
                        "record_version": key[1],
                    },
                )
            index[key] = entry
        object.__setattr__(self, "records", records)
        object.__setattr__(self, "_records_by_key", MappingProxyType(index))

    def resolve(
        self,
        reference: RecordReference,
        expected_type: type[_RecordT],
    ) -> _RecordT:
        """Resolve an exact record from this already verified snapshot."""
        if reference.catalog_id != self.manifest.catalog_id:
            raise CatalogResolutionError(
                "CAT_RECORD_CATALOG_MISMATCH",
                "record reference targets a different catalog",
                context={
                    "expected_catalog_id": self.manifest.catalog_id,
                    "actual_catalog_id": reference.catalog_id,
                    "record_id": reference.record_id,
                },
            )
        entry = self._record_entry(reference)
        self._require_usable(entry, reference)
        if not isinstance(entry.record, expected_type):
            raise CatalogResolutionError(
                "CAT_RECORD_TYPE_MISMATCH",
                "catalog record has an incompatible type",
                context={
                    "record_id": reference.record_id,
                    "expected_type": expected_type.__name__,
                    "actual_type": type(entry.record).__name__,
                },
            )
        return entry.record

    def _record_entry(self, reference: RecordReference) -> CatalogRecordEntry:
        entry = self._records_by_key.get(
            (reference.record_id, reference.record_version)
        )
        if entry is not None:
            return entry
        versions = tuple(
            sorted(
                version
                for record_id, version in self._records_by_key
                if record_id == reference.record_id
            )
        )
        if versions:
            raise CatalogResolutionError(
                "CAT_RECORD_VERSION_MISMATCH",
                "catalog record version does not match the reference",
                context={
                    "record_id": reference.record_id,
                    "expected_version": reference.record_version,
                    "available_versions": versions,
                },
            )
        raise CatalogResolutionError(
            "CAT_RECORD_MISSING",
            "catalog record is not present",
            context={
                "catalog_id": reference.catalog_id,
                "record_id": reference.record_id,
                "record_version": reference.record_version,
            },
        )

    @staticmethod
    def _require_usable(
        entry: CatalogRecordEntry,
        reference: RecordReference,
    ) -> None:
        blocked = {
            ReviewDecision.QUARANTINED: (
                "CAT_RECORD_QUARANTINED",
                "catalog record is quarantined",
            ),
            ReviewDecision.REJECTED: (
                "CAT_RECORD_REJECTED",
                "catalog record was rejected",
            ),
        }
        failure = blocked.get(entry.review_decision)
        if failure is None:
            return
        raise CatalogResolutionError(
            failure[0],
            failure[1],
            context={
                "catalog_id": reference.catalog_id,
                "record_id": reference.record_id,
                "record_version": reference.record_version,
            },
        )
