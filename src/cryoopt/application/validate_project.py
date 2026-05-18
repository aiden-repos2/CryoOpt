"""Public project-validation service over the shared preparation workflow."""

from pathlib import Path

from cryoopt.application.project_preparation import (
    PreparedProject,
    prepare_project_bytes,
    prepare_project_file,
)
from cryoopt.application.validation_reports import build_validation_report
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.contracts.validation import ValidationReport, ValidationStatus


def validate_project_file(
    path: str | Path,
    *,
    catalog_registry: CatalogRegistry | None = None,
) -> ValidationReport:
    """Validate a file and automatically load confined local catalogs."""
    return _report(prepare_project_file(path, catalog_registry=catalog_registry))


def validate_project_bytes(
    data: bytes,
    *,
    source_name: str = "project.json",
    source_path: str | Path | None = None,
    catalog_registry: CatalogRegistry | None = None,
) -> ValidationReport:
    """Validate bytes; an explicit source path enables confined local catalogs."""
    return _report(
        prepare_project_bytes(
            data,
            source_name=source_name,
            source_path=source_path,
            catalog_registry=catalog_registry,
        )
    )


def _report(outcome: PreparedProject | ValidationReport) -> ValidationReport:
    if isinstance(outcome, ValidationReport):
        return outcome
    return build_validation_report(
        source_name=outcome.source_name,
        source_hash=outcome.source_checksum,
        status=ValidationStatus.VALID,
        project_snapshot=outcome.source_project,
        fingerprint=outcome.project_fingerprint,
    )


__all__ = ["validate_project_bytes", "validate_project_file"]
