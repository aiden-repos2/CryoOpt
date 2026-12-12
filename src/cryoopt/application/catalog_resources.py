"""Project-confined loading of explicitly pinned catalog resources."""

from pathlib import Path

from pydantic import ValidationError

from cryoopt.catalogs.errors import CatalogResolutionError
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.catalogs.seed_materials import include_pinned_raicu_materials
from cryoopt.catalogs.snapshots import CatalogRecordEntry, CatalogSnapshot
from cryoopt.contracts.catalog import CatalogManifestReference, SourceKind
from cryoopt.contracts.catalog_file import CatalogFile
from cryoopt.contracts.project import SystemProject
from cryoopt.io.catalog_json import (
    CATALOG_HASH_POLICY,
    CatalogJsonError,
    catalog_content_hash,
    load_catalog_json,
    read_catalog_bytes,
)
from cryoopt.units import UnitConversionError


def load_project_catalogs(
    project_path: str | Path,
    project: SystemProject,
    *,
    bundled_registry: CatalogRegistry | None = None,
    catalog_ids: frozenset[str] | None = None,
) -> CatalogRegistry:
    """Load selected declared resources and verify their exact manifest pins."""
    return load_catalog_manifests(
        project_path,
        project.catalog_manifests,
        bundled_registry=bundled_registry,
        catalog_ids=catalog_ids,
    )


def load_catalog_manifests(
    project_path: str | Path,
    manifests: tuple[CatalogManifestReference, ...],
    *,
    bundled_registry: CatalogRegistry | None = None,
    catalog_ids: frozenset[str] | None = None,
) -> CatalogRegistry:
    """Verify pins independently of whether the entire project is complete."""
    project_directory = _project_directory(project_path)
    registry = bundled_registry or CatalogRegistry()
    for index, manifest in enumerate(manifests):
        if catalog_ids is not None and manifest.catalog_id not in catalog_ids:
            continue
        manifest_path = f"/catalog_manifests/{index}"
        if manifest.source_kind is SourceKind.BUNDLED:
            try:
                registry = include_pinned_raicu_materials(registry, manifest)
            except CatalogResolutionError as exc:
                raise _at_manifest(exc, manifest_path) from exc
            if bundled_registry is None and not registry.snapshots:
                raise CatalogResolutionError(
                    "CAT_BUNDLED_REGISTRY_REQUIRED",
                    "bundled catalog resolution requires an installed registry",
                    context={"path": manifest_path},
                )
            try:
                registry.verify_manifest(manifest)
            except CatalogResolutionError as exc:
                raise _at_manifest(exc, manifest_path) from exc
            continue
        if bundled_registry is not None:
            try:
                registry.verify_manifest(manifest)
            except CatalogResolutionError as exc:
                if exc.code not in {
                    "CAT_CATALOG_MISSING",
                    "CAT_CATALOG_VERSION_MISMATCH",
                }:
                    raise _at_manifest(exc, manifest_path) from exc
            else:
                continue
        catalog = _load_local_catalog(project_directory, manifest, manifest_path)
        try:
            registry = registry.register(_snapshot(catalog))
        except CatalogResolutionError as exc:
            raise _at_manifest(exc, manifest_path) from exc
    return registry


def _project_directory(project_path: str | Path) -> Path:
    try:
        return Path(project_path).absolute().parent.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise CatalogResolutionError(
            "CAT_PROJECT_DIRECTORY_UNAVAILABLE",
            "project directory could not be resolved",
            context={"error_type": type(exc).__name__},
        ) from exc


def _load_local_catalog(
    project_directory: Path,
    manifest: CatalogManifestReference,
    manifest_path: str,
) -> CatalogFile:
    assert manifest.resource_path is not None
    candidate = project_directory / manifest.resource_path
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise CatalogResolutionError(
            "CAT_RESOURCE_UNAVAILABLE",
            "catalog resource could not be resolved",
            context={
                "path": manifest_path,
                "resource_path": manifest.resource_path,
                "error_type": type(exc).__name__,
            },
        ) from exc
    if not resolved.is_relative_to(project_directory):
        raise CatalogResolutionError(
            "CAT_RESOURCE_OUTSIDE_PROJECT",
            "resolved catalog resource is outside the project directory",
            context={"path": manifest_path, "resource_path": manifest.resource_path},
        )
    if not resolved.is_file():
        raise CatalogResolutionError(
            "CAT_RESOURCE_NOT_FILE",
            "catalog resource is not a regular file",
            context={"path": manifest_path, "resource_path": manifest.resource_path},
        )
    try:
        data = read_catalog_bytes(resolved)
        document = load_catalog_json(data)
    except CatalogJsonError as exc:
        context = dict(exc.context)
        context.update(path=manifest_path, resource_path=manifest.resource_path)
        raise CatalogResolutionError(exc.code, str(exc), context=context) from exc
    except OSError as exc:
        raise CatalogResolutionError(
            "CAT_RESOURCE_READ_ERROR",
            "catalog resource could not be read",
            context={
                "path": manifest_path,
                "resource_path": manifest.resource_path,
                "error_type": type(exc).__name__,
            },
        ) from exc
    try:
        catalog = CatalogFile.model_validate_json(data, strict=True)
    except (ValidationError, UnitConversionError) as exc:
        raise CatalogResolutionError(
            "CATALOG_SCHEMA_INVALID",
            "catalog does not match the strict catalog schema",
            context={
                "path": manifest_path,
                "resource_path": manifest.resource_path,
                "error_type": type(exc).__name__,
            },
        ) from exc
    actual_hash = catalog_content_hash(document)
    if catalog.manifest.content_hash != actual_hash:
        raise CatalogResolutionError(
            "CATALOG_HASH_MISMATCH",
            "catalog content hash does not match its canonical payload",
            context={
                "path": manifest_path,
                "resource_path": manifest.resource_path,
                "expected_hash": catalog.manifest.content_hash,
                "actual_hash": actual_hash,
                "hash_policy": CATALOG_HASH_POLICY,
            },
        )
    _require_exact_manifest(manifest, catalog.manifest, manifest_path)
    return catalog


def _require_exact_manifest(
    expected: CatalogManifestReference,
    actual: CatalogManifestReference,
    path: str,
) -> None:
    if actual == expected:
        return
    mismatches = tuple(
        name
        for name in type(expected).model_fields
        if getattr(actual, name) != getattr(expected, name)
    )
    raise CatalogResolutionError(
        "CAT_MANIFEST_MISMATCH",
        "catalog resource manifest does not match the project pin",
        context={
            "path": path,
            "catalog_id": expected.catalog_id,
            "catalog_version": expected.catalog_version,
            "mismatched_fields": mismatches,
        },
    )


def _snapshot(catalog: CatalogFile) -> CatalogSnapshot:
    return CatalogSnapshot(
        catalog.manifest,
        tuple(
            CatalogRecordEntry(entry.record, entry.review_decision)
            for entry in catalog.records
        ),
    )


def _at_manifest(error: CatalogResolutionError, path: str) -> CatalogResolutionError:
    context = dict(error.context)
    context["path"] = path
    return CatalogResolutionError(error.code, str(error), context=context)


__all__ = ["load_catalog_manifests", "load_project_catalogs"]
