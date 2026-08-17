"""Version-two validation report that preserves its source project."""

from typing import Literal

from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.validation import ValidationReport


class ValidationReportV2(ValidationReport):
    validation_schema_version: Literal[2] = 2  # type: ignore[assignment]
    source_project_snapshot: SystemProjectV2 | None = None
