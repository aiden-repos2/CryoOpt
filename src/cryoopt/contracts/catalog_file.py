"""Strict persisted catalog-document contracts."""

from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import CatalogManifestReference
from cryoopt.contracts.identifiers import Sha256Digest
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.provenance import ReviewDecision
from cryoopt.contracts.thermal_paths import InlineRadiationRecord

MAX_CATALOG_CSV_ROWS = 250_000


class MaterialCatalogEntry(FrozenContract):
    record_type: Literal["material"]
    review_decision: ReviewDecision
    record: InlineMaterialRecord


class CapacityCatalogEntry(FrozenContract):
    record_type: Literal["capacity"]
    review_decision: ReviewDecision
    record: InlineCapacityRecord


class RadiationCatalogEntry(FrozenContract):
    record_type: Literal["radiation"]
    review_decision: ReviewDecision
    record: InlineRadiationRecord


class CableCatalogEntry(FrozenContract):
    record_type: Literal["cable"]
    review_decision: ReviewDecision
    record: InlineCableRecord


CatalogFileEntry = Annotated[
    MaterialCatalogEntry
    | CapacityCatalogEntry
    | RadiationCatalogEntry
    | CableCatalogEntry,
    Field(discriminator="record_type"),
]

_CATALOG_FILE_ENTRY_ADAPTER: TypeAdapter[CatalogFileEntry] = TypeAdapter(
    CatalogFileEntry
)


class CatalogCsvMetadata(FrozenContract):
    exchange_schema_version: Literal[1] = 1
    manifest: CatalogManifestReference
    row_count: int = Field(ge=1, le=MAX_CATALOG_CSV_ROWS)
    records_file_hash: Sha256Digest


class CatalogFile(FrozenContract):
    """One exact manifest and its typed immutable records."""

    manifest: CatalogManifestReference
    records: tuple[CatalogFileEntry, ...] = Field(
        min_length=1,
        max_length=MAX_CATALOG_CSV_ROWS,
    )

    @model_validator(mode="after")
    def canonicalize_record_order(self) -> "CatalogFile":
        keys = tuple(
            (entry.record.record_id, entry.record.record_version)
            for entry in self.records
        )
        if len(keys) != len(set(keys)):
            raise ValueError("catalog record ID and version pairs must be unique")
        ordered = tuple(sorted(self.records, key=catalog_entry_key))
        object.__setattr__(self, "records", ordered)
        return self


def catalog_entry_key(entry: CatalogFileEntry) -> tuple[str, str, str]:
    return (
        entry.record_type,
        entry.record.record_id,
        entry.record.record_version,
    )


def validate_catalog_file_entry_json(data: str | bytes) -> CatalogFileEntry:
    """Validate one strict discriminated catalog-entry envelope."""
    return _CATALOG_FILE_ENTRY_ADAPTER.validate_json(data, strict=True)


__all__ = [
    "MAX_CATALOG_CSV_ROWS",
    "CableCatalogEntry",
    "CapacityCatalogEntry",
    "CatalogCsvMetadata",
    "CatalogFile",
    "CatalogFileEntry",
    "MaterialCatalogEntry",
    "RadiationCatalogEntry",
    "catalog_entry_key",
    "validate_catalog_file_entry_json",
]
