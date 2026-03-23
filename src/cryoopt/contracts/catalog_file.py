"""Strict persisted catalog-document contracts."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import CatalogManifestReference
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.provenance import ReviewDecision
from cryoopt.contracts.thermal_paths import InlineRadiationRecord
from cryoopt.validation_limits import MAX_COMPONENTS_PER_SCENARIO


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


class CatalogFile(FrozenContract):
    """One exact manifest and its typed immutable records."""

    manifest: CatalogManifestReference
    records: tuple[CatalogFileEntry, ...] = Field(
        min_length=1,
        max_length=MAX_COMPONENTS_PER_SCENARIO,
    )

    @model_validator(mode="after")
    def require_unique_record_keys(self) -> "CatalogFile":
        keys = tuple(
            (entry.record.record_id, entry.record.record_version)
            for entry in self.records
        )
        if len(keys) != len(set(keys)):
            raise ValueError("catalog record ID and version pairs must be unique")
        return self


__all__ = [
    "CableCatalogEntry",
    "CapacityCatalogEntry",
    "CatalogFile",
    "CatalogFileEntry",
    "MaterialCatalogEntry",
    "RadiationCatalogEntry",
]
