"""Full-project catalog resolution and calculation preparation."""

from dataclasses import dataclass
from pathlib import Path

from cryoopt.application.catalog_resources import load_project_catalogs
from cryoopt.application.project_failures import (
    catalog_failure,
    missing_catalog_failure,
    unit_failure,
)
from cryoopt.application.project_source import (
    ParsedProject,
    parse_project_bytes,
    parse_project_file,
)
from cryoopt.catalogs.project_resolution import (
    CatalogResolutionTraceEntry,
    resolve_project_catalogs,
)
from cryoopt.catalogs.registry import CatalogRegistry, CatalogResolutionError
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.validation import ValidationReport
from cryoopt.domain.project import NormalizedProject
from cryoopt.domain.system import NormalizedProjectInputs
from cryoopt.normalization.inputs import normalize_project_inputs
from cryoopt.units import UnitConversionError


@dataclass(frozen=True, slots=True)
class PreparedProject:
    source_name: str
    source_checksum: str
    source_project: SystemProject
    calculation_project: SystemProject
    catalog_registry: CatalogRegistry
    catalog_trace: tuple[CatalogResolutionTraceEntry, ...]
    normalized_project: NormalizedProject
    normalized_inputs: NormalizedProjectInputs
    project_fingerprint: str


type ProjectPreparationOutcome = PreparedProject | ValidationReport


def prepare_project_file(
    path: str | Path,
    *,
    catalog_registry: CatalogRegistry | None = None,
) -> ProjectPreparationOutcome:
    parsed = parse_project_file(path)
    if isinstance(parsed, ValidationReport):
        return parsed
    return prepare_parsed_project(parsed, catalog_registry=catalog_registry)


def prepare_project_bytes(
    data: bytes,
    *,
    source_name: str = "project.json",
    source_path: str | Path | None = None,
    catalog_registry: CatalogRegistry | None = None,
) -> ProjectPreparationOutcome:
    parsed = parse_project_bytes(
        data,
        source_name=source_name,
        source_path=Path(source_path) if source_path is not None else None,
    )
    if isinstance(parsed, ValidationReport):
        return parsed
    return prepare_parsed_project(parsed, catalog_registry=catalog_registry)


def prepare_parsed_project(
    parsed: ParsedProject,
    *,
    catalog_registry: CatalogRegistry | None = None,
) -> ProjectPreparationOutcome:
    project = parsed.source_project
    registry = catalog_registry
    if project.catalog_manifests and parsed.source_path is not None:
        try:
            registry = load_project_catalogs(
                parsed.source_path,
                project,
                bundled_registry=catalog_registry,
            )
        except CatalogResolutionError as exc:
            return catalog_failure(
                exc,
                project,
                parsed.source_name,
                parsed.source_checksum,
            )
    if project.catalog_manifests and registry is None:
        return missing_catalog_failure(
            project,
            parsed.source_name,
            parsed.source_checksum,
        )
    calculation_project = project
    trace: tuple[CatalogResolutionTraceEntry, ...] = ()
    actual_registry = registry or CatalogRegistry()
    if project.catalog_manifests:
        try:
            resolved = resolve_project_catalogs(project, actual_registry)
        except CatalogResolutionError as exc:
            return catalog_failure(
                exc,
                project,
                parsed.source_name,
                parsed.source_checksum,
            )
        calculation_project = resolved.calculation_project
        trace = resolved.trace
    try:
        normalized_inputs = normalize_project_inputs(calculation_project)
    except UnitConversionError as exc:
        return unit_failure(
            exc,
            parsed.source_name,
            parsed.source_checksum,
        )
    return PreparedProject(
        source_name=parsed.source_name,
        source_checksum=parsed.source_checksum,
        source_project=project,
        calculation_project=calculation_project,
        catalog_registry=actual_registry,
        catalog_trace=trace,
        normalized_project=parsed.normalized_project,
        normalized_inputs=normalized_inputs,
        project_fingerprint=parsed.project_fingerprint,
    )


__all__ = [
    "PreparedProject",
    "ProjectPreparationOutcome",
    "prepare_parsed_project",
    "prepare_project_bytes",
    "prepare_project_file",
]
