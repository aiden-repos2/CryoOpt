"""Conversion of expected kernel failures to structured diagnostics."""

from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.status import ApplicabilityStatus
from cryoopt.physics.errors import ModelInputError


def diagnostic_for(
    error: ModelInputError, *, object_id: str, path: str
) -> Diagnostic:
    return Diagnostic(
        code=error.code,
        severity=Severity.ERROR,
        message=str(error),
        path=path,
        object_id=object_id,
        context=dict(error.context),
        remedy="Correct the input or provide data covering the requested domain.",
    )


def applicability_for(error: ModelInputError) -> ApplicabilityStatus:
    if "OUT_OF_DOMAIN" in error.code:
        return ApplicabilityStatus.OUT_OF_DOMAIN
    return ApplicabilityStatus.APPLICABLE
