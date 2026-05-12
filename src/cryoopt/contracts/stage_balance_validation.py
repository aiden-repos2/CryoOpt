"""Truth-table validation for stage thermal-balance results."""

from math import fsum, ulp

from cryoopt.contracts.balances import StageBalance
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)


def validate_stage_balance(stage: StageBalance) -> None:
    _validate_ordering(stage)
    ledger_complete = _validate_ledger(stage)
    capacity_complete = _validate_capacity(stage, ledger_complete)
    numeric_failure = "BALANCE_NUMERIC_INVALID" in stage.diagnostic_codes
    expected_complete = ledger_complete and capacity_complete and not numeric_failure
    if (stage.calculation_status is CalculationStatus.COMPLETE) != expected_complete:
        raise ValueError("calculation status must match available required values")
    if expected_complete:
        _validate_complete_rating(stage)
    else:
        _validate_incomplete_result(stage)


def _validate_ordering(stage: StageBalance) -> None:
    if stage.contribution_ids != tuple(sorted(set(stage.contribution_ids))):
        raise ValueError("contribution IDs must be unique and sorted")
    if stage.diagnostic_codes != tuple(sorted(set(stage.diagnostic_codes))):
        raise ValueError("diagnostic codes must be unique and sorted")


def _validate_ledger(stage: StageBalance) -> bool:
    known_values = (
        stage.known_heat_in_subtotal_w,
        stage.known_heat_out_subtotal_w,
    )
    if any(value is None for value in known_values):
        if not all(value is None for value in known_values):
            raise ValueError("known heat subtotals must be present together")
        if "BALANCE_NUMERIC_INVALID" not in stage.diagnostic_codes:
            raise ValueError("missing known subtotals require a numeric diagnostic")
    ledger_values = (
        stage.gross_heat_in_w,
        stage.gross_heat_out_w,
        stage.signed_balance_w,
        stage.cooling_required_w,
        stage.heating_required_w,
    )
    ledger_complete = all(value is not None for value in ledger_values)
    if not ledger_complete:
        if any(value is not None for value in ledger_values):
            raise ValueError("complete ledger values must be present together")
        return False
    if any(value is None for value in known_values):
        raise ValueError("complete ledger requires finite known subtotals")

    assert stage.gross_heat_in_w is not None
    assert stage.gross_heat_out_w is not None
    assert stage.known_heat_in_subtotal_w is not None
    assert stage.known_heat_out_subtotal_w is not None
    assert stage.signed_balance_w is not None
    assert stage.cooling_required_w is not None
    assert stage.heating_required_w is not None
    if (
        stage.gross_heat_in_w != stage.known_heat_in_subtotal_w
        or stage.gross_heat_out_w != stage.known_heat_out_subtotal_w
    ):
        raise ValueError("complete gross totals must equal known subtotals")
    expected_signed = fsum((stage.gross_heat_in_w, -stage.gross_heat_out_w))
    # Gross sums each round once; direct signed summation can retain a residual
    # lost when two separately rounded gross values nearly cancel.
    rounding_bound = fsum(
        (
            ulp(stage.gross_heat_in_w),
            ulp(stage.gross_heat_out_w),
            ulp(stage.signed_balance_w),
        )
    )
    if abs(stage.signed_balance_w - expected_signed) > rounding_bound:
        raise ValueError("signed balance must reconcile with gross input and output")
    if stage.cooling_required_w != max(
        stage.signed_balance_w, 0.0
    ) or stage.heating_required_w != max(-stage.signed_balance_w, 0.0):
        raise ValueError("cooling and heating must decompose the signed balance")
    return True


def _validate_capacity(stage: StageBalance, ledger_complete: bool) -> bool:
    has_basis = stage.capacity_basis is not None
    has_provenance = stage.capacity_provenance is not None
    if has_basis != has_provenance:
        raise ValueError("capacity basis and provenance must be present together")
    if stage.capacity_w is not None and not has_provenance:
        raise ValueError("capacity value requires exact provenance")

    balance_values = (
        stage.capacity_balance_w,
        stage.capacity_required_w,
    )
    balance_complete = all(value is not None for value in balance_values)
    if not balance_complete and any(value is not None for value in balance_values):
        raise ValueError("capacity check values must be present together")
    if balance_complete and (not ledger_complete or stage.capacity_w is None):
        raise ValueError("capacity check requires complete load and capacity")
    if not balance_complete:
        return False

    assert stage.capacity_balance_w is not None
    assert stage.capacity_required_w is not None
    if stage.capacity_required_w != max(stage.capacity_balance_w, 0.0):
        raise ValueError(
            "capacity required must be the positive part of the signed load"
        )
    if (
        stage.capacity_basis is CapacityBasis.TOTAL_HEAT_LIFT
        and stage.capacity_balance_w != stage.signed_balance_w
    ):
        raise ValueError("total-heat-lift capacity must use the full signed balance")
    return True


def _validate_incomplete_result(stage: StageBalance) -> None:
    if stage.feasibility_status is not FeasibilityStatus.UNAVAILABLE:
        raise ValueError("incomplete result cannot establish feasibility")
    if (
        any(
            value is not None
            for value in (
                stage.margin_w,
                stage.utilization,
                stage.reserve_fraction,
                stage.bottleneck_rank,
            )
        )
        or stage.reserve_status is not ReserveStatus.UNAVAILABLE
    ):
        raise ValueError("incomplete result cannot contain dependent rating metrics")
    if not stage.diagnostic_codes:
        raise ValueError("incomplete result requires a diagnostic code")


def _validate_complete_rating(stage: StageBalance) -> None:
    if stage.applicability_status is ApplicabilityStatus.OUT_OF_DOMAIN:
        raise ValueError("out-of-domain result cannot be complete")
    assert stage.capacity_provenance is not None
    configurations_match = (
        stage.capacity_provenance.operating_configuration_id
        == stage.capacity_provenance.baseline_configuration_id
    )
    if (
        stage.applicability_status is ApplicabilityStatus.APPLICABLE
        and not configurations_match
    ):
        raise ValueError("applicable capacity requires matching configurations")
    if (
        stage.applicability_status is ApplicabilityStatus.SCREENING_ONLY
        and configurations_match
    ):
        raise ValueError("screening-only capacity requires differing configurations")
    assert stage.heating_required_w is not None
    assert stage.capacity_w is not None
    assert stage.capacity_required_w is not None
    if stage.applicability_status is ApplicabilityStatus.SCREENING_ONLY:
        _validate_screening_result(stage)
    elif stage.heating_required_w > 0.0:
        _validate_heating_result(stage)
    elif stage.capacity_w == 0.0:
        _validate_zero_capacity_result(stage)
    else:
        _validate_positive_capacity_result(stage)


def _validate_screening_result(stage: StageBalance) -> None:
    assert stage.capacity_w is not None
    assert stage.capacity_required_w is not None
    expected_margin = fsum((stage.capacity_w, -stage.capacity_required_w))
    if stage.margin_w is not None and stage.margin_w != expected_margin:
        raise ValueError(
            "screening margin must use the load on the selected capacity basis"
        )
    if stage.feasibility_status is not FeasibilityStatus.UNAVAILABLE:
        raise ValueError("screening-only result cannot establish feasibility")
    _require_unavailable_reserve_metrics(stage, "screening-only result")
    if "CAPACITY_SCREENING_ONLY" not in stage.diagnostic_codes:
        raise ValueError("screening-only result requires its diagnostic code")


def _validate_heating_result(stage: StageBalance) -> None:
    if stage.feasibility_status is not FeasibilityStatus.HEATING_REQUIRED:
        raise ValueError("positive heating load requires heating-required status")
    if stage.margin_w is not None:
        raise ValueError("heating-required result cannot contain a margin")
    _require_unavailable_reserve_metrics(stage, "heating-required result")
    if "HEATING_REQUIRED_FOR_SETPOINT" not in stage.diagnostic_codes:
        raise ValueError("heating-required result requires its diagnostic code")


def _validate_zero_capacity_result(stage: StageBalance) -> None:
    assert stage.capacity_required_w is not None
    expected_margin = fsum((0.0, -stage.capacity_required_w))
    if stage.margin_w != expected_margin:
        raise ValueError("zero-capacity margin must equal negative required load")
    expected_status = (
        FeasibilityStatus.INFEASIBLE
        if stage.capacity_required_w > 0.0
        else FeasibilityStatus.INDETERMINATE_ZERO_CAPACITY
    )
    if stage.feasibility_status is not expected_status:
        raise ValueError("zero-capacity feasibility is inconsistent with load")
    _require_unavailable_reserve_metrics(stage, "zero-capacity result")
    if (
        stage.capacity_required_w == 0.0
        and "ZERO_CAPACITY_INDETERMINATE" not in stage.diagnostic_codes
    ):
        raise ValueError("indeterminate zero capacity requires its diagnostic code")


def _validate_positive_capacity_result(stage: StageBalance) -> None:
    assert stage.capacity_w is not None
    assert stage.capacity_required_w is not None
    expected_margin = fsum((stage.capacity_w, -stage.capacity_required_w))
    expected_utilization = stage.capacity_required_w / stage.capacity_w
    expected_reserve = expected_margin / stage.capacity_w
    if stage.margin_w != expected_margin:
        raise ValueError("margin must equal capacity minus required load")
    if stage.utilization != expected_utilization:
        raise ValueError("utilization must equal required load over capacity")
    if stage.reserve_fraction != expected_reserve:
        raise ValueError("reserve fraction must equal margin over capacity")
    expected_feasibility = (
        FeasibilityStatus.INFEASIBLE
        if expected_margin < 0.0
        else FeasibilityStatus.FEASIBLE
    )
    if stage.feasibility_status is not expected_feasibility:
        raise ValueError("feasibility must follow the unrounded margin sign")
    expected_reserve_status = ReserveStatus.NOT_CONFIGURED
    if stage.reserve_threshold is not None:
        expected_reserve_status = (
            ReserveStatus.MEETS_RESERVE
            if expected_reserve >= stage.reserve_threshold
            else ReserveStatus.BELOW_RESERVE
        )
    if stage.reserve_status is not expected_reserve_status:
        raise ValueError("reserve status must follow the configured threshold")


def _require_unavailable_reserve_metrics(stage: StageBalance, state: str) -> None:
    if (
        any(
            value is not None
            for value in (
                stage.utilization,
                stage.reserve_fraction,
                stage.bottleneck_rank,
            )
        )
        or stage.reserve_status is not ReserveStatus.UNAVAILABLE
    ):
        raise ValueError(f"{state} cannot contain reserve or ranking metrics")
