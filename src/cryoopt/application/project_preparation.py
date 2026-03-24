"""Single project validation, resolution, and normalization workflow."""

from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from cryoopt.application.catalog_resources import load_project_catalogs
from cryoopt.application.project_failures import (
    catalog_failure,
    file_failure,
    json_failure,
    missing_catalog_failure,
    schema_failure,
    unit_failure,
    unsupported_schema_failure,
)
from cryoopt.application.validation_reports import hash_bytes
from cryoopt.catalogs.project_resolution import (
    CatalogResolutionTraceEntry,
    resolve_project_catalogs,
)
from cryoopt.catalogs.registry import CatalogRegistry, CatalogResolutionError
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.validation import ValidationReport
from cryoopt.domain.project import NormalizedProject
from cryoopt.domain.system import NormalizedProjectInputs
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.project_json import (
    ProjectJsonError,
    load_project_json,
    read_project_bytes,
)
from cryoopt.normalization.inputs import normalize_project_inputs
from cryoopt.normalization.project import normalize_project
from cryoopt.units import UnitConversionError
from cryoopt.validation_limits import MAX_PROJECT_BYTES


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
    source_path = Path(path)
    source_name = source_path.name or "project.json"
    try:
        data = read_project_bytes(source_path)
    except ProjectJsonError as exc:
        return json_failure(exc, source_name)
    except OSError as exc:
        return file_failure(exc, source_name)
    parsed = _parse_project(data, source_name)
    if isinstance(parsed, ValidationReport):
        return parsed
    project, source_hash = parsed
    registry = catalog_registry
    if project.catalog_manifests and registry is None:
        try:
            registry = load_project_catalogs(source_path, project)
        except CatalogResolutionError as exc:
            return catalog_failure(exc, project, source_name, source_hash)
    return _prepare(project, source_name, source_hash, registry)


def prepare_project_bytes(
    data: bytes,
    *,
    source_name: str = "project.json",
    catalog_registry: CatalogRegistry | None = None,
) -> ProjectPreparationOutcome:
    if len(data) > MAX_PROJECT_BYTES:
        return json_failure(
            ProjectJsonError(f"project exceeds {MAX_PROJECT_BYTES} bytes"),
            source_name,
        )
    parsed = _parse_project(data, source_name)
    if isinstance(parsed, ValidationReport):
        return parsed
    project, source_hash = parsed
    return _prepare(project, source_name, source_hash, catalog_registry)


def _parse_project(
    data: bytes,
    source_name: str,
) -> tuple[SystemProject, str] | ValidationReport:
    source_hash = hash_bytes(data)
    try:
        raw = load_project_json(data)
    except ProjectJsonError as exc:
        return json_failure(exc, source_name, source_hash)
    unsupported = unsupported_schema_failure(raw, source_name, source_hash)
    if unsupported is not None:
        return unsupported
    try:
        return SystemProject.model_validate_json(data, strict=True), source_hash
    except ValidationError as exc:
        return schema_failure(exc, source_name, source_hash)
    except UnitConversionError as exc:
        return unit_failure(exc, source_name, source_hash)


def _prepare(
    project: SystemProject,
    source_name: str,
    source_hash: str,
    registry: CatalogRegistry | None,
) -> ProjectPreparationOutcome:
    if project.catalog_manifests and registry is None:
        return missing_catalog_failure(project, source_name, source_hash)
    calculation_project = project
    trace: tuple[CatalogResolutionTraceEntry, ...] = ()
    actual_registry = registry or CatalogRegistry()
    if project.catalog_manifests:
        try:
            resolved = resolve_project_catalogs(project, actual_registry)
        except CatalogResolutionError as exc:
            return catalog_failure(exc, project, source_name, source_hash)
        calculation_project = resolved.calculation_project
        trace = resolved.trace
    try:
        normalized_project = normalize_project(calculation_project)
        normalized_inputs = normalize_project_inputs(calculation_project)
    except UnitConversionError as exc:
        return unit_failure(exc, source_name, source_hash)
    return PreparedProject(
        source_name=source_name,
        source_checksum=source_hash,
        source_project=project,
        calculation_project=calculation_project,
        catalog_registry=actual_registry,
        catalog_trace=trace,
        normalized_project=normalized_project,
        normalized_inputs=normalized_inputs,
        project_fingerprint=input_fingerprint(normalized_project),
    )


__all__ = [
    "PreparedProject",
    "ProjectPreparationOutcome",
    "prepare_project_bytes",
    "prepare_project_file",
]
