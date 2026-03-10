"""Calculate cooling margin, utilization and reserve for a stage."""

from dataclasses import dataclass
from math import isfinite

from cryoopt.analysis.stage_accounting import CapacityBalance
from cryoopt.analysis.stage_ledger import finite_sum
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    FeasibilityStatus,
    ReserveStatus,
)


@dataclass(frozen=True, slots=True)
class StageRating:
    margin_w: float | None
    utilization: float | None
    reserve_fraction: float | None
    reserve_status: ReserveStatus
    feasibility_status: FeasibilityStatus
    diagnostic_codes: tuple[str, ...] = ()
    numeric_failure: bool = False


def evaluate_stage_rating(
    balance: CapacityBalance,
    heating_required_w: float | None,
    applicability: ApplicabilityStatus,
    reserve_threshold: float | None,
) -> StageRating:
    if balance.capacity_w is None or balance.required_w is None:
        return _unavailable_rating()
    margin_w = finite_sum((balance.capacity_w, -balance.required_w))
    if margin_w is None:
        return _numeric_failure_rating()
    if applicability is ApplicabilityStatus.SCREENING_ONLY:
        return StageRating(
            margin_w,
            None,
            None,
            ReserveStatus.UNAVAILABLE,
            FeasibilityStatus.UNAVAILABLE,
        )
    if heating_required_w is not None and heating_required_w > 0.0:
        return StageRating(
            None,
            None,
            None,
            ReserveStatus.UNAVAILABLE,
            FeasibilityStatus.HEATING_REQUIRED,
            ("HEATING_REQUIRED_FOR_SETPOINT",),
        )
    if balance.capacity_w == 0.0:
        return _zero_capacity_rating(margin_w, balance.required_w)
    utilization = _finite_ratio(balance.required_w, balance.capacity_w)
    reserve = _finite_ratio(margin_w, balance.capacity_w)
    if utilization is None or reserve is None:
        return _numeric_failure_rating()
    reserve_status = ReserveStatus.NOT_CONFIGURED
    if reserve_threshold is not None:
        reserve_status = (
            ReserveStatus.MEETS_RESERVE
            if reserve >= reserve_threshold
            else ReserveStatus.BELOW_RESERVE
        )
    feasibility = (
        FeasibilityStatus.INFEASIBLE if margin_w < 0.0 else FeasibilityStatus.FEASIBLE
    )
    return StageRating(
        margin_w,
        utilization,
        reserve,
        reserve_status,
        feasibility,
    )


def _zero_capacity_rating(margin_w: float, required_w: float) -> StageRating:
    if required_w > 0.0:
        return StageRating(
            margin_w,
            None,
            None,
            ReserveStatus.UNAVAILABLE,
            FeasibilityStatus.INFEASIBLE,
        )
    return StageRating(
        margin_w,
        None,
        None,
        ReserveStatus.UNAVAILABLE,
        FeasibilityStatus.INDETERMINATE_ZERO_CAPACITY,
        ("ZERO_CAPACITY_INDETERMINATE",),
    )


def _unavailable_rating() -> StageRating:
    return StageRating(
        None,
        None,
        None,
        ReserveStatus.UNAVAILABLE,
        FeasibilityStatus.UNAVAILABLE,
    )


def _numeric_failure_rating() -> StageRating:
    return StageRating(
        None,
        None,
        None,
        ReserveStatus.UNAVAILABLE,
        FeasibilityStatus.UNAVAILABLE,
        ("BALANCE_NUMERIC_INVALID",),
        True,
    )


def _finite_ratio(numerator: float, denominator: float) -> float | None:
    try:
        result = numerator / denominator
    except (OverflowError, ZeroDivisionError):
        return None
    return result if isfinite(result) else None
