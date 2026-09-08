"""Explicitly load the measured, domain-bounded preview material seed."""

from importlib.resources import files

from cryoopt.catalogs.errors import CatalogResolutionError
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.catalogs.snapshots import CatalogRecordEntry, CatalogSnapshot
from cryoopt.contracts.catalog import CatalogManifestReference, SourceKind
from cryoopt.io.catalog_json import CatalogJsonError, load_catalog_file

_RESOURCE = "resources/raicu_sc086_conductors.v1.json"
_CATALOG_ID = "raicu-2025-sc086-conductor-materials"


def load_raicu_sc086_materials() -> CatalogRegistry:
    """Return an opt-in registry with the pinned Raicu conductor measurements."""
    catalog = load_catalog_file(files("cryoopt").joinpath(_RESOURCE).read_bytes())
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
    except (OSError, CatalogJsonError) as exc:
        raise CatalogResolutionError(
            "CAT_BUNDLED_RESOURCE_INVALID", "packaged material seed is unavailable"
        ) from exc
    seed.verify_manifest(manifest)
    return registry.register(seed.snapshots[0])


__all__ = ["include_pinned_raicu_materials", "load_raicu_sc086_materials"]
