"""Immutable validation-report envelope."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import CheckedRecord, FrozenContract
from cryoopt.contracts.diagnostics import Diagnostic, Severity, highest_severity
from cryoopt.contracts.identifiers import Identifier, Sha256Digest
from cryoopt.contracts.project import SystemProject


class ValidationStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    RESOURCE_ERROR = "resource_error"


class ValidationEnvironment(FrozenContract):
    cryoopt_version: str
    python_version: str
    platform: str


class ValidationReport(CheckedRecord):
    """Immutable validation outcome; only valid reports retain a project snapshot."""

    validation_schema_version: Literal[1] = 1
    report_id: Identifier
    created_at_utc: datetime
    source_name: str = Field(min_length=1, max_length=1000)
    source_artifact_hash: Sha256Digest | None = Field(title="Source checksum")
    project_id: Identifier | None = None
    project_schema_version: int | None = Field(default=None, ge=1)
    migration_steps: tuple[Identifier, ...] = ()
    status: ValidationStatus
    diagnostics: tuple[Diagnostic, ...] = ()
    highest_severity: Severity | None = None
    source_project_snapshot: SystemProject | None = None
    input_fingerprint: Sha256Digest | None = None
    fingerprint_policy: str | None = None
    environment: ValidationEnvironment

    @model_validator(mode="after")
    def validate_status_payload(self) -> "ValidationReport":
        if self.created_at_utc.utcoffset() != UTC.utcoffset(self.created_at_utc):
            raise ValueError("validation timestamp must use UTC")
        has_error = any(item.severity is Severity.ERROR for item in self.diagnostics)
        if self.status is ValidationStatus.VALID:
            required = (
                self.source_project_snapshot,
                self.input_fingerprint,
                self.project_id,
                self.project_schema_version,
            )
            if any(item is None for item in required) or has_error:
                raise ValueError(
                    "valid reports require a project snapshot and no errors"
                )
        elif (
            self.source_project_snapshot is not None
            or self.input_fingerprint is not None
        ):
            raise ValueError(
                "non-valid reports cannot contain a validated snapshot or fingerprint"
            )
        expected = highest_severity(self.diagnostics)
        if self.highest_severity is not expected:
            raise ValueError("highest_severity must match diagnostics")
        return self

    @property
    def source_checksum(self) -> str | None:
        return self.source_artifact_hash
