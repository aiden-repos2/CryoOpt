"""Project validation use case producing a typed immutable report."""

from pathlib import Path

from pydantic import ValidationError

from cryoopt.application.validation_reports import (
    build_validation_report,
    hash_bytes,
)
from cryoopt.catalogs.project_resolution import resolve_project_catalogs
from cryoopt.catalogs.registry import CatalogRegistry, CatalogResolutionError
from cryoopt.contracts.diagnostics import (
    Diagnostic,
    Severity,
    pydantic_error_diagnostics,
)
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.io.project_json import (
    ProjectJsonError,
    load_project_json,
    read_project_bytes,
)
from cryoopt.json_types import JsonValue
from cryoopt.normalization.project import normalize_project
from cryoopt.units import UnitConversionError
from cryoopt.validation_limits import MAX_PROJECT_BYTES
from cryoopt.version import PROJECT_SCHEMA_VERSION


def validate_project_file(
    path: str | Path,
    *,
    catalog_registry: CatalogRegistry | None = None,
) -> ValidationReport:
    """Validate one project file without evaluating any scientific model."""
    source_path = Path(path)
    try:
        data = read_project_bytes(source_path)
    except ProjectJsonError as exc:
        return _json_error_report(
            exc, source_name=source_path.name or "project.json"
        )
    except OSError as exc:
        diagnostic = Diagnostic(
            code="PROJECT_RESOURCE_ERROR",
            severity=Severity.ERROR,
            message="Project file could not be read.",
            path="",
            context={"error_type": type(exc).__name__},
            remedy="Check that the path exists and is readable.",
        )
        return build_validation_report(
            source_name=source_path.name or "project.json",
            status=ValidationStatus.RESOURCE_ERROR,
            diagnostics=(diagnostic,),
        )
    return validate_project_bytes(
        data,
        source_name=source_path.name or "project.json",
        catalog_registry=catalog_registry,
    )


def validate_project_bytes(
    data: bytes,
    *,
    source_name: str = "project.json",
    catalog_registry: CatalogRegistry | None = None,
) -> ValidationReport:
    """Validate bounded project JSON and return a typed report for every input error."""
    if len(data) > MAX_PROJECT_BYTES:
        return _json_error_report(
            ProjectJsonError(f"project exceeds {MAX_PROJECT_BYTES} bytes"),
            source_name=source_name,
        )
    source_hash = hash_bytes(data)
    loaded = _load_raw_project(data, source_name, source_hash)
    if isinstance(loaded, ValidationReport):
        return loaded
    unsupported = _unsupported_schema_report(loaded, source_name, source_hash)
    if unsupported is not None:
        return unsupported
    return _validate_contract(data, source_name, source_hash, catalog_registry)


def _load_raw_project(
    data: bytes, source_name: str, source_hash: str
) -> dict[str, JsonValue] | ValidationReport:
    try:
        return load_project_json(data)
    except ProjectJsonError as exc:
        return _json_error_report(exc, source_name, source_hash)


def _json_error_report(
    error: ProjectJsonError,
    source_name: str,
    source_hash: str | None = None,
) -> ValidationReport:
    diagnostic = Diagnostic(
        code="PROJECT_JSON_INVALID",
        severity=Severity.ERROR,
        message=str(error),
        remedy=(
            "Provide one bounded UTF-8 JSON object with unique keys "
            "and finite numbers."
        ),
    )
    return build_validation_report(
        source_name=source_name,
        source_hash=source_hash,
        status=ValidationStatus.INVALID,
        diagnostics=(diagnostic,),
    )


def _unsupported_schema_report(
    raw: dict[str, JsonValue], source_name: str, source_hash: str
) -> ValidationReport | None:
    if raw.get("schema_version") != PROJECT_SCHEMA_VERSION:
        diagnostic = Diagnostic(
            code="PROJECT_SCHEMA_UNSUPPORTED",
            severity=Severity.ERROR,
            message=f"Only project schema {PROJECT_SCHEMA_VERSION} is supported.",
            path="/schema_version",
            context={"supplied": raw.get("schema_version")},
            remedy="Use a supported explicit migration before validation.",
        )
        return build_validation_report(
            source_name=source_name,
            source_hash=source_hash,
            status=ValidationStatus.INVALID,
            diagnostics=(diagnostic,),
        )
    return None


def _validate_contract(
    data: bytes,
    source_name: str,
    source_hash: str,
    catalog_registry: CatalogRegistry | None,
) -> ValidationReport:
    try:
        project = SystemProject.model_validate_json(data, strict=True)
    except ValidationError as exc:
        diagnostics = pydantic_error_diagnostics(exc.errors(include_url=False))
        return build_validation_report(
            source_name=source_name,
            source_hash=source_hash,
            status=ValidationStatus.INVALID,
            diagnostics=diagnostics,
        )
    except UnitConversionError as exc:
        return _unit_error_report(exc, source_name, source_hash)
    calculation_project = project
    if project.catalog_manifests and catalog_registry is None:
        diagnostic = Diagnostic(
            code="CATALOG_RESOLUTION_UNAVAILABLE",
            severity=Severity.ERROR,
            message="Required catalog manifests need a catalog registry.",
            path="/catalog_manifests",
            remedy="Provide the exact pinned catalogs or use complete inline records.",
        )
        return build_validation_report(
            source_name=source_name,
            source_hash=source_hash,
            status=ValidationStatus.RESOURCE_ERROR,
            diagnostics=(diagnostic,),
            project_id=project.project_id,
            project_schema_version=project.schema_version,
        )
    if project.catalog_manifests and catalog_registry is not None:
        try:
            resolution = resolve_project_catalogs(project, catalog_registry)
        except CatalogResolutionError as exc:
            return _catalog_error_report(exc, project, source_name, source_hash)
        calculation_project = resolution.calculation_project
    try:
        normalized = normalize_project(calculation_project)
    except UnitConversionError as exc:
        return _unit_error_report(exc, source_name, source_hash)
    return build_validation_report(
        source_name=source_name,
        source_hash=source_hash,
        status=ValidationStatus.VALID,
        project_snapshot=project,
        fingerprint=input_fingerprint(normalized),
    )


def _catalog_error_report(
    error: CatalogResolutionError,
    project: SystemProject,
    source_name: str,
    source_hash: str,
) -> ValidationReport:
    raw_path = error.context.get("path")
    path = raw_path if isinstance(raw_path, str) else "/catalog_manifests"
    context: dict[str, JsonValue] = {
        key: list(value) if isinstance(value, tuple) else value
        for key, value in error.context.items()
    }
    diagnostic = Diagnostic(
        code=error.code,
        severity=Severity.ERROR,
        message=str(error),
        path=path,
        context=context,
        remedy=(
            "Provide the exact applicable catalog snapshot referenced by the project."
        ),
    )
    return build_validation_report(
        source_name=source_name,
        source_hash=source_hash,
        status=ValidationStatus.RESOURCE_ERROR,
        diagnostics=(diagnostic,),
        project_id=project.project_id,
        project_schema_version=project.schema_version,
    )


def _unit_error_report(
    error: UnitConversionError, source_name: str, source_hash: str
) -> ValidationReport:
    diagnostic = Diagnostic(
        code="PROJECT_UNIT_INVALID",
        severity=Severity.ERROR,
        message=str(error),
        remedy=(
            "Use an explicit unit compatible with the documented field dimension."
        ),
    )
    return build_validation_report(
        source_name=source_name,
        source_hash=source_hash,
        status=ValidationStatus.INVALID,
        diagnostics=(diagnostic,),
    )
