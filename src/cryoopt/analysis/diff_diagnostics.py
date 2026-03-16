"""Explain why a scenario or metric cannot be compared."""

from collections.abc import Iterable, Mapping

from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.json_types import JsonValue


def diff_diagnostic(
    code: str,
    message: str,
    path: str,
    *,
    object_id: str | None = None,
    severity: Severity = Severity.WARNING,
    context: Mapping[str, JsonValue] | None = None,
) -> Diagnostic:
    return Diagnostic(
        code=code,
        severity=severity,
        message=message,
        path=path,
        object_id=object_id,
        context=context or {},
    )


def ordered_diagnostics(items: Iterable[Diagnostic]) -> tuple[Diagnostic, ...]:
    return tuple(
        sorted(
            items,
            key=lambda item: (item.path, item.code, item.object_id or ""),
        )
    )
