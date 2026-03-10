"""Reconcile the passive-edge ledger across every modeled node."""

from dataclasses import dataclass
from math import fsum, isfinite

from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.status import ContributionStatus, RequirementClass
from cryoopt.validation_limits import EDGE_CONSERVATION_REL_TOLERANCE


@dataclass(frozen=True, slots=True)
class EdgeConservation:
    residual_w: float | None
    tolerance_w: float
    complete: bool
    diagnostic_codes: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]


def reconcile_passive_edges(
    contributions: tuple[Contribution, ...],
) -> EdgeConservation:
    """Return a typed reconciliation without dropping invalid required edges."""
    passive = tuple(item for item in contributions if item.endpoint_node_ids)
    invalid_required = tuple(
        item
        for item in passive
        if item.requirement is RequirementClass.REQUIRED
        and item.status is not ContributionStatus.VALID
    )
    entries = tuple(
        entry.signed_heat_w
        for contribution in sorted(passive, key=lambda item: item.contribution_id)
        if contribution.status is ContributionStatus.VALID
        for entry in sorted(contribution.ledger_entries, key=lambda item: item.node_id)
    )
    largest_entry_w = max((abs(value) for value in entries), default=0.0)
    tolerance_w = EDGE_CONSERVATION_REL_TOLERANCE * largest_entry_w
    root_codes = tuple(
        sorted(
            {
                code
                for contribution in invalid_required
                for code in contribution.diagnostic_codes
            }
        )
    )
    if invalid_required:
        return EdgeConservation(None, tolerance_w, False, root_codes, ())

    try:
        residual_w = fsum(entries)
    except (OverflowError, ValueError):
        return _numeric_failure(tolerance_w)
    if not isfinite(residual_w):
        return _numeric_failure(tolerance_w)
    if abs(residual_w) > tolerance_w:
        diagnostic = Diagnostic(
            code="EDGE_LEDGER_CONSERVATION_FAILED",
            severity=Severity.ERROR,
            message="The passive-edge ledger does not conserve energy.",
            path="/system_balance/boundary_residual_w",
            context={
                "boundary_residual_w": residual_w,
                "conservation_tolerance_w": tolerance_w,
            },
            remedy="Inspect passive contribution endpoints and signed ledger values.",
        )
        return EdgeConservation(
            residual_w,
            tolerance_w,
            False,
            (diagnostic.code,),
            (diagnostic,),
        )
    return EdgeConservation(residual_w, tolerance_w, True, (), ())


def _numeric_failure(tolerance_w: float) -> EdgeConservation:
    diagnostic = Diagnostic(
        code="BALANCE_NUMERIC_INVALID",
        severity=Severity.ERROR,
        message="Passive-edge reconciliation produced no finite result.",
        path="/system_balance/boundary_residual_w",
        context={"operation": "passive_edge_reconciliation"},
        remedy="Reduce the numeric scale or inspect the contribution ledger.",
    )
    return EdgeConservation(
        None,
        tolerance_w,
        False,
        (diagnostic.code,),
        (diagnostic,),
    )
