"""Explicitly load the measured, domain-bounded preview material seed."""

import hashlib
from importlib.resources import files

from cryoopt.catalogs.errors import CatalogResolutionError
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.catalogs.snapshots import CatalogRecordEntry, CatalogSnapshot
from cryoopt.contracts.catalog import CatalogManifestReference, SourceKind
from cryoopt.contracts.catalog_file import CatalogFile

_RESOURCE = "resources/raicu_sc086_conductors.v1.json"
_RESOURCE_SHA256 = "d3421a2e72a7fafd03e70b8514446d1599dc369fad046d861e05709d058c7cf9"
_CATALOG_ID = "raicu-2025-sc086-conductor-materials"


def load_raicu_sc086_materials() -> CatalogRegistry:
    """Return an opt-in registry with the pinned Raicu conductor measurements."""
    payload = files("cryoopt").joinpath(_RESOURCE).read_bytes()
    if hashlib.sha256(payload).hexdigest() != _RESOURCE_SHA256:
        raise ValueError("Packaged material seed differs from its pinned revision")
    catalog = CatalogFile.model_validate_json(payload, strict=True)
    snapshot = CatalogSnapshot(
        catalog.manifest,
        tuple(
            CatalogRecordEntry(entry.record, entry.review_decision)
            for entry in catalog.records
        ),
    )
    return CatalogRegistry((snapshot,))


def include_pinned_raicu_materials(
    registry: CatalogRegistry, manifest: CatalogManifestReference
) -> CatalogRegistry:
    """Install the seed only for an explicit matching bundled project pin."""
    if (
        manifest.source_kind is not SourceKind.BUNDLED
        or manifest.catalog_id != _CATALOG_ID
    ):
        return registry
    try:
        registry.verify_manifest(manifest)
    except CatalogResolutionError as exc:
        if exc.code not in {"CAT_CATALOG_MISSING", "CAT_CATALOG_VERSION_MISMATCH"}:
            raise
    else:
        return registry
    try:
        seed = load_raicu_sc086_materials()
    except (OSError, ValueError) as exc:
        raise CatalogResolutionError(
            "CAT_BUNDLED_RESOURCE_INVALID", "packaged material seed is unavailable"
        ) from exc
    seed.verify_manifest(manifest)
    return registry.register(seed.snapshots[0])


__all__ = ["include_pinned_raicu_materials", "load_raicu_sc086_materials"]
