"""Structured diagnostic contracts for expected validation outcomes."""

from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Annotated

from pydantic import Field, JsonValue, StringConstraints

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import Identifier
from cryoopt.contracts.immutable_mapping import FrozenMapping

DiagnosticCode = Annotated[
    str,
    StringConstraints(min_length=3, max_length=96, pattern=r"^[A-Z][A-Z0-9_]+$"),
]


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class Diagnostic(FrozenContract):
    code: DiagnosticCode
    severity: Severity
    message: str = Field(min_length=1, max_length=1000)
    path: str = Field(default="", max_length=512)
    object_id: Identifier | None = None
    context: FrozenMapping[str, JsonValue] = Field(default_factory=dict)
    remedy: str | None = Field(default=None, max_length=1000)
    caused_by: DiagnosticCode | None = None


def highest_severity(diagnostics: tuple[Diagnostic, ...]) -> Severity | None:
    """Return the highest diagnostic severity, or none for an empty sequence."""
    for severity in (Severity.ERROR, Severity.WARNING, Severity.INFO):
        if any(item.severity is severity for item in diagnostics):
            return severity
    return None


def pydantic_error_diagnostics(
    errors: Iterable[Mapping[str, object]],
) -> tuple[Diagnostic, ...]:
    diagnostics: list[Diagnostic] = []
    for error in errors:
        raw_location = error.get("loc", ())
        location_parts = raw_location if isinstance(raw_location, (tuple, list)) else ()
        location = "/" + "/".join(str(part) for part in location_parts)
        diagnostics.append(
            Diagnostic(
                code="PROJECT_SCHEMA_INVALID",
                severity=Severity.ERROR,
                message=str(error.get("msg", "invalid project value")),
                path=location,
                context={"error_type": str(error.get("type", "unknown"))},
                remedy="Correct the referenced field and validate the project again.",
            )
        )
    return tuple(diagnostics)
