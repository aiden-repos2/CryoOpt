"""Validation reports for expected project-preparation failures."""

from pydantic import ValidationError

from cryoopt.application.validation_reports import build_validation_report
from cryoopt.catalogs.registry import CatalogResolutionError
from cryoopt.contracts.diagnostics import (
    Diagnostic,
    Severity,
    pydantic_error_diagnostics,
)
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.io.project_json import ProjectJsonError
from cryoopt.json_types import JsonValue
from cryoopt.units import UnitConversionError
from cryoopt.version import SUPPORTED_PROJECT_SCHEMA_VERSIONS


def json_failure(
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


def schema_failure(
    error: ValidationError,
    source_name: str,
    source_hash: str,
) -> ValidationReport:
    return build_validation_report(
        source_name=source_name,
        source_hash=source_hash,
        status=ValidationStatus.INVALID,
        diagnostics=pydantic_error_diagnostics(error.errors(include_url=False)),
    )


def unsupported_schema_failure(
    raw: dict[str, JsonValue],
    source_name: str,
    source_hash: str,
) -> ValidationReport | None:
    supplied = raw.get("schema_version")
    if type(supplied) is int and supplied in SUPPORTED_PROJECT_SCHEMA_VERSIONS:
        return None
    diagnostic = Diagnostic(
        code="PROJECT_SCHEMA_UNSUPPORTED",
        severity=Severity.ERROR,
        message=(
            "Supported project schemas: "
            + ", ".join(str(item) for item in SUPPORTED_PROJECT_SCHEMA_VERSIONS)
            + "."
        ),
        path="/schema_version",
        context={"supplied": supplied},
        remedy="Use a supported explicit migration before validation.",
    )
    return build_validation_report(
        source_name=source_name,
        source_hash=source_hash,
        status=ValidationStatus.INVALID,
        diagnostics=(diagnostic,),
    )


def catalog_failure(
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


def missing_catalog_failure(
    project: SystemProject,
    source_name: str,
    source_hash: str,
) -> ValidationReport:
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


def unit_failure(
    error: UnitConversionError,
    source_name: str,
    source_hash: str,
) -> ValidationReport:
    diagnostic = Diagnostic(
        code="PROJECT_UNIT_INVALID",
        severity=Severity.ERROR,
        message=str(error),
        remedy="Use an explicit unit compatible with the documented field dimension.",
    )
    return build_validation_report(
        source_name=source_name,
        source_hash=source_hash,
        status=ValidationStatus.INVALID,
        diagnostics=(diagnostic,),
    )


def file_failure(error: OSError, source_name: str) -> ValidationReport:
    diagnostic = Diagnostic(
        code="PROJECT_RESOURCE_ERROR",
        severity=Severity.ERROR,
        message="Project file could not be read.",
        context={"error_type": type(error).__name__},
        remedy="Check that the path exists and is readable.",
    )
    return build_validation_report(
        source_name=source_name,
        status=ValidationStatus.RESOURCE_ERROR,
        diagnostics=(diagnostic,),
    )
