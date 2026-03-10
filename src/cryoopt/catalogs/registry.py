"""Immutable registry of explicitly pinned catalog snapshots."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TypeVar

from cryoopt.catalogs.errors import CatalogResolutionError
from cryoopt.catalogs.snapshots import (
    CatalogRecord,
    CatalogRecordEntry,
    CatalogSnapshot,
)
from cryoopt.contracts.cables import InlineCableRecord
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.catalog import CatalogManifestReference, RecordReference
from cryoopt.contracts.material_records import InlineMaterialRecord
from cryoopt.contracts.thermal_paths import InlineRadiationRecord

_RecordT = TypeVar(
    "_RecordT",
    InlineMaterialRecord,
    InlineCapacityRecord,
    InlineRadiationRecord,
    InlineCableRecord,
)


@dataclass(frozen=True, slots=True)
class CatalogRegistry:
    """An immutable collection of exact catalog snapshots."""

    snapshots: tuple[CatalogSnapshot, ...] = ()
    _snapshots_by_key: Mapping[tuple[str, str], CatalogSnapshot] = field(
        init=False,
        repr=False,
        compare=False,
    )

    def __post_init__(self) -> None:
        snapshots = tuple(self.snapshots)
        index: dict[tuple[str, str], CatalogSnapshot] = {}
        for snapshot in snapshots:
            manifest = snapshot.manifest
            key = (manifest.catalog_id, manifest.catalog_version)
            if key in index:
                raise CatalogResolutionError(
                    "CAT_DUPLICATE_SNAPSHOT",
                    "registry contains a duplicate catalog snapshot key",
                    context={
                        "catalog_id": key[0],
                        "catalog_version": key[1],
                    },
                )
            index[key] = snapshot
        object.__setattr__(self, "snapshots", snapshots)
        object.__setattr__(self, "_snapshots_by_key", MappingProxyType(index))

    def register(self, snapshot: CatalogSnapshot) -> "CatalogRegistry":
        """Return a new registry containing the supplied snapshot."""
        return CatalogRegistry((*self.snapshots, snapshot))

    def verify_manifest(
        self, reference: CatalogManifestReference
    ) -> CatalogSnapshot:
        """Return the snapshot only when every manifest pin matches."""
        key = (reference.catalog_id, reference.catalog_version)
        snapshot = self._snapshots_by_key.get(key)
        if snapshot is None:
            self._raise_missing_snapshot(reference)
        assert snapshot is not None
        if snapshot.manifest != reference:
            mismatches = tuple(
                name
                for name in type(reference).model_fields
                if getattr(snapshot.manifest, name) != getattr(reference, name)
            )
            raise CatalogResolutionError(
                "CAT_MANIFEST_MISMATCH",
                "catalog manifest pins do not match the registered snapshot",
                context={
                    "catalog_id": reference.catalog_id,
                    "catalog_version": reference.catalog_version,
                    "mismatched_fields": mismatches,
                },
            )
        return snapshot

    def resolve(
        self,
        manifest: CatalogManifestReference,
        reference: RecordReference,
        expected_type: type[_RecordT],
    ) -> _RecordT:
        """Verify the catalog pins and resolve one exact typed record."""
        return self.verify_manifest(manifest).resolve(reference, expected_type)

    def _raise_missing_snapshot(self, reference: CatalogManifestReference) -> None:
        versions = tuple(
            sorted(
                version
                for catalog_id, version in self._snapshots_by_key
                if catalog_id == reference.catalog_id
            )
        )
        if versions:
            raise CatalogResolutionError(
                "CAT_CATALOG_VERSION_MISMATCH",
                "catalog version does not match a registered snapshot",
                context={
                    "catalog_id": reference.catalog_id,
                    "expected_version": reference.catalog_version,
                    "available_versions": versions,
                },
            )
        raise CatalogResolutionError(
            "CAT_CATALOG_MISSING",
            "catalog is not registered",
            context={
                "catalog_id": reference.catalog_id,
                "catalog_version": reference.catalog_version,
            },
        )


__all__ = [
    "CatalogRecord",
    "CatalogRecordEntry",
    "CatalogRegistry",
    "CatalogResolutionError",
    "CatalogSnapshot",
]
