"""Resolve exact input identities and local catalogs for optimization."""

from collections.abc import Mapping
from pathlib import Path

from cryoopt.application.catalog_resources import load_project_catalogs
from cryoopt.application.optimization_candidates import (
    OptimizationInputError,
    materialize_candidates,
)
from cryoopt.catalogs.registry import CatalogRegistry, CatalogResolutionError
from cryoopt.catalogs.snapshots import CatalogRecordEntry, CatalogSnapshot
from cryoopt.contracts.catalog import CatalogManifestReference, SourceKind
from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.catalog_json import CatalogJsonError, read_catalog_file
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.normalization.project import normalize_authored_project


class OptimizationCatalogError(ValueError):
    """A pinned catalog cannot be loaded or conflicts with another input."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def project_scientific_fingerprint(project: SystemProjectV2) -> str:
    """Use the same scientific project identity as sealed analysis runs."""
    return input_fingerprint(normalize_authored_project(project))


def load_optimization_catalogs(
    problem: OptimizationProblem,
    input_projects: Mapping[str, SystemProjectV2],
    source_paths: Mapping[str, Path],
    *,
    base_registry: CatalogRegistry | None = None,
) -> CatalogRegistry:
    """Merge pinned local snapshots, rejecting conflicting catalog identities."""
    if set(source_paths) != set(input_projects):
        raise OptimizationInputError("source paths must match pinned input projects")
    registry = base_registry
    for draft in materialize_candidates(problem, input_projects):
        if draft.project is None:
            continue
        path = source_paths[draft.source_project_fingerprint]
        try:
            registry = load_project_catalogs(
                path,
                draft.project,
                bundled_registry=registry,
            )
        except CatalogResolutionError as exc:
            raise OptimizationCatalogError(exc.code, str(exc)) from exc
    return registry or CatalogRegistry()


def load_pinned_bundled_catalogs(
    problem: OptimizationProblem,
    input_projects: Mapping[str, SystemProjectV2],
    files: Mapping[tuple[str, str], str | Path],
) -> CatalogRegistry:
    """Load only explicitly supplied files matching every bundled catalog pin."""
    materialize_candidates(problem, input_projects)
    pins = bundled_catalog_pins(problem, input_projects)
    if set(files) != set(pins):
        raise OptimizationCatalogError(
            "OPT_BUNDLED_FILES_MISMATCH",
            "supplied bundled catalog files do not match the exact declared pins",
        )
    registry = CatalogRegistry()
    for key in sorted(pins):
        try:
            catalog = read_catalog_file(files[key])
        except (CatalogJsonError, OSError) as exc:
            raise OptimizationCatalogError(
                "OPT_BUNDLED_FILE_INVALID",
                f"bundled catalog {key[0]} {key[1]} cannot be verified",
            ) from exc
        if catalog.manifest != pins[key]:
            raise OptimizationCatalogError(
                "OPT_BUNDLED_PIN_MISMATCH",
                f"bundled catalog {key[0]} {key[1]} differs from its pin",
            )
        snapshot = CatalogSnapshot(
            catalog.manifest,
            tuple(
                CatalogRecordEntry(entry.record, entry.review_decision)
                for entry in catalog.records
            ),
        )
        try:
            registry = registry.register(snapshot)
        except CatalogResolutionError as exc:
            raise OptimizationCatalogError(exc.code, str(exc)) from exc
    return registry


def bundled_catalog_pins(
    problem: OptimizationProblem,
    input_projects: Mapping[str, SystemProjectV2],
) -> dict[tuple[str, str], CatalogManifestReference]:
    references = (
        (problem.source_project,)
        if problem.mode == "generated_cable"
        else tuple(option.project for option in problem.authored_designs)
    )
    pins = [
        pin
        for reference in references
        if reference is not None
        for pin in input_projects[reference.project_fingerprint].catalog_manifests
    ]
    if problem.generated_cable is not None:
        pins.extend(
            option.catalog_manifest
            for option in problem.generated_cable.construction_options
            if option.catalog_manifest is not None
        )
    by_key: dict[tuple[str, str], CatalogManifestReference] = {}
    for pin in pins:
        if pin.source_kind is not SourceKind.BUNDLED:
            continue
        key = (pin.catalog_id, pin.catalog_version)
        prior = by_key.get(key)
        if prior is not None and prior != pin:
            raise OptimizationCatalogError(
                "OPT_BUNDLED_PIN_CONFLICT",
                f"bundled catalog {pin.catalog_id} {pin.catalog_version} "
                "has conflicting pins",
            )
        by_key[key] = pin
    return by_key


__all__ = [
    "OptimizationCatalogError",
    "bundled_catalog_pins",
    "load_optimization_catalogs",
    "load_pinned_bundled_catalogs",
    "project_scientific_fingerprint",
]
