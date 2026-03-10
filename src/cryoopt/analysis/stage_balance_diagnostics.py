"""Explain incomplete stage totals and cooling margins."""

from cryoopt.analysis.results import StageCapacityEvaluation
from cryoopt.analysis.stage_accounting import CapacityBalance
from cryoopt.analysis.stage_ledger import StageLedgerEvaluation
from cryoopt.analysis.stage_ratings import StageRating
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.domain.system import ThermalNode

_MESSAGES = {
    "CAPACITY_RESULT_DUPLICATE": "Multiple capacity results target this stage.",
    "CAPACITY_REQUIRED_MISSING": "The refrigerated stage has no capacity result.",
    "CAPACITY_ACCOUNTING_INVALID": (
        "Capacity accounting is incomplete or inconsistent."
    ),
    "BALANCE_NUMERIC_INVALID": ("A stage-balance operation produced no finite result."),
    "HEATING_REQUIRED_FOR_SETPOINT": "The stage requires heat to hold its setpoint.",
    "ZERO_CAPACITY_INDETERMINATE": (
        "Zero capacity and zero load cannot establish reserve."
    ),
}
_REMEDIES = {
    "CAPACITY_RESULT_DUPLICATE": "Retain exactly one capacity selection per stage.",
    "CAPACITY_REQUIRED_MISSING": (
        "Provide an applicable capacity record for this stage."
    ),
    "CAPACITY_ACCOUNTING_INVALID": "Classify each valid contribution exactly once.",
    "BALANCE_NUMERIC_INVALID": (
        "Use finite values whose aggregate remains representable."
    ),
    "HEATING_REQUIRED_FOR_SETPOINT": (
        "Model the required heater or revise the setpoint."
    ),
    "ZERO_CAPACITY_INDETERMINATE": "Provide nonzero capacity to calculate reserve.",
}


def aggregation_diagnostics(
    stage: ThermalNode,
    ledger: StageLedgerEvaluation,
    balance: CapacityBalance,
    rating: StageRating,
    capacity: StageCapacityEvaluation | None,
    duplicate_capacity: bool,
) -> tuple[Diagnostic, ...]:
    issues: list[Diagnostic] = []
    if duplicate_capacity:
        issues.append(_diagnostic(stage, "CAPACITY_RESULT_DUPLICATE", Severity.ERROR))
    elif capacity is None:
        issues.append(_diagnostic(stage, "CAPACITY_REQUIRED_MISSING", Severity.ERROR))
    if balance.accounting_issue is not None:
        issues.append(
            _diagnostic(
                stage,
                "CAPACITY_ACCOUNTING_INVALID",
                Severity.ERROR,
                balance.accounting_issue,
            )
        )
    if ledger.numeric_failure or balance.numeric_failure or rating.numeric_failure:
        issues.append(_diagnostic(stage, "BALANCE_NUMERIC_INVALID", Severity.ERROR))
    if ledger.heating_required_w is not None and ledger.heating_required_w > 0.0:
        issues.append(
            _diagnostic(stage, "HEATING_REQUIRED_FOR_SETPOINT", Severity.WARNING)
        )
    if "ZERO_CAPACITY_INDETERMINATE" in rating.diagnostic_codes:
        issues.append(
            _diagnostic(stage, "ZERO_CAPACITY_INDETERMINATE", Severity.WARNING)
        )
    return tuple(issues)


def ordered_stage_diagnostics(
    diagnostics: list[Diagnostic],
) -> tuple[Diagnostic, ...]:
    return tuple(
        sorted(
            diagnostics,
            key=lambda item: (item.path, item.code, item.object_id or ""),
        )
    )


def _diagnostic(
    stage: ThermalNode,
    code: str,
    severity: Severity,
    detail: str | None = None,
) -> Diagnostic:
    return Diagnostic(
        code=code,
        severity=severity,
        message=_MESSAGES[code],
        path=f"/stage_balances/{stage.node_id}",
        object_id=stage.node_id,
        context={"detail": detail} if detail is not None else {},
        remedy=_REMEDIES[code],
    )
