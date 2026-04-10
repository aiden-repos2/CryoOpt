"""Canonical integrity identity for validation reports."""

from cryoopt.contracts.validation import ValidationReport
from cryoopt.io.run_fingerprints import document_checksum


def validation_checksum(report: ValidationReport) -> str:
    payload = report.model_dump(
        mode="json", exclude={"artifact_hash"}, exclude_none=True
    )
    return document_checksum(payload)


def seal_validation_report(report: ValidationReport) -> ValidationReport:
    return report.model_copy(update={"artifact_hash": validation_checksum(report)})


__all__ = ["seal_validation_report", "validation_checksum"]
