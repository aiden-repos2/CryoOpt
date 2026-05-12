from dataclasses import FrozenInstanceError

import pytest
from pydantic import ValidationError

from cryoopt.analysis.results import (
    BalanceEvaluation,
    ComponentEvaluation,
    ThermalBudgetEvaluation,
)
from cryoopt.contracts.balances import (
    CapacityResultProvenance,
    StageBalance,
    SystemBalance,
)
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.contributions import ResolvedDataReference
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)


def _provenance(stage_id: str, *, screening: bool = False) -> CapacityResultProvenance:
    operating_configuration_id = f"configuration-{stage_id}"
    baseline_configuration_id = (
        f"baseline-{stage_id}" if screening else operating_configuration_id
    )
    return CapacityResultProvenance(
        model_id="SM-CAP-001",
        model_version="1.0.0",
        operating_configuration_id=operating_configuration_id,
        baseline_configuration_id=baseline_configuration_id,
        data_reference=ResolvedDataReference(
            catalog_id="capacity-catalog",
            record_id=f"capacity-{stage_id}",
            record_version="1.0.0",
            content_hash=f"sha256:{'1' * 64}",
        ),
    )


def _positive_stage(
    stage_id: str = "stage-a",
    *,
    load_w: float = 4.0,
    capacity_w: float = 10.0,
    rank: int = 1,
    evidence: EvidenceStatus = EvidenceStatus.UNREVIEWED,
) -> StageBalance:
    margin_w = capacity_w - load_w
    return StageBalance(
        stage_id=stage_id,
        known_heat_in_subtotal_w=load_w,
        known_heat_out_subtotal_w=0.0,
        gross_heat_in_w=load_w,
        gross_heat_out_w=0.0,
        signed_balance_w=load_w,
        cooling_required_w=load_w,
        heating_required_w=0.0,
        capacity_comparison_balance_w=load_w,
        capacity_required_w=load_w,
        capacity_w=capacity_w,
        capacity_basis=CapacityBasis.TOTAL_HEAT_LIFT,
        capacity_provenance=_provenance(stage_id),
        margin_w=margin_w,
        utilization=load_w / capacity_w,
        reserve_fraction=margin_w / capacity_w,
        reserve_status=ReserveStatus.NOT_CONFIGURED,
        bottleneck_rank=rank,
        contribution_ids=(f"load-{stage_id}",),
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=evidence,
        feasibility_status=(
            FeasibilityStatus.INFEASIBLE
            if margin_w < 0.0
            else FeasibilityStatus.FEASIBLE
        ),
    )


def _system(
    stages: tuple[StageBalance, ...],
    *,
    calculation: CalculationStatus = CalculationStatus.COMPLETE,
    applicability: ApplicabilityStatus = ApplicabilityStatus.APPLICABLE,
    evidence: EvidenceStatus = EvidenceStatus.UNREVIEWED,
    feasibility: FeasibilityStatus = FeasibilityStatus.FEASIBLE,
    primary: str | None = "stage-a",
    diagnostics: tuple[str, ...] = (),
) -> SystemBalance:
    return SystemBalance(
        stage_ids=tuple(stage.stage_id for stage in stages),
        primary_bottleneck_stage_id=primary,
        boundary_residual_w=0.0,
        conservation_tolerance_w=0.0,
        calculation_status=calculation,
        applicability_status=applicability,
        evidence_status=evidence,
        feasibility_status=feasibility,
        diagnostic_codes=diagnostics,
    )


def test_complete_total_basis_stage_is_immutable_and_self_consistent() -> None:
    stage = _positive_stage()

    assert stage.capacity_provenance is not None
    assert stage.capacity_provenance.data_reference.record_id == "capacity-stage-a"
    with pytest.raises(ValidationError):
        stage.margin_w = 0.0


def test_signed_ledger_preserves_residual_lost_by_rounded_gross_totals() -> None:
    payload = _positive_stage(load_w=1e-17).model_dump()
    payload.update(
        known_heat_in_subtotal_w=1.0,
        known_heat_out_subtotal_w=1.0,
        gross_heat_in_w=1.0,
        gross_heat_out_w=1.0,
    )

    stage = StageBalance.model_validate(payload)

    assert stage.signed_balance_w == 1e-17
    assert stage.cooling_required_w == 1e-17
    assert stage.heating_required_w == 0.0


def test_gross_ledger_rounding_bound_rejects_material_disagreement() -> None:
    payload = _positive_stage(load_w=1e-12).model_dump()
    payload.update(
        known_heat_in_subtotal_w=1.0,
        known_heat_out_subtotal_w=1.0,
        gross_heat_in_w=1.0,
        gross_heat_out_w=1.0,
    )

    with pytest.raises(ValidationError, match="signed balance must reconcile"):
        StageBalance.model_validate(payload)


def test_total_basis_must_compare_the_full_signed_balance() -> None:
    payload = _positive_stage().model_dump()
    payload["capacity_comparison_balance_w"] = 2.0
    payload["capacity_required_w"] = 2.0
    payload["margin_w"] = 8.0
    payload["utilization"] = 0.2
    payload["reserve_fraction"] = 0.8

    with pytest.raises(ValidationError, match="full signed balance"):
        StageBalance.model_validate(payload)


def test_incremental_basis_keeps_full_and_diff_ledgers_distinct() -> None:
    payload = _positive_stage().model_dump()
    payload["capacity_basis"] = CapacityBasis.INCREMENTAL_EXTERNAL_LOAD
    payload["capacity_comparison_balance_w"] = 2.0
    payload["capacity_required_w"] = 2.0
    payload["margin_w"] = 8.0
    payload["utilization"] = 0.2
    payload["reserve_fraction"] = 0.8

    stage = StageBalance.model_validate(payload)

    assert stage.signed_balance_w == 4.0
    assert stage.capacity_balance_w == 2.0


def test_incomplete_ledger_retains_only_known_subtotals_and_capacity() -> None:
    payload = _positive_stage().model_dump()
    for field in (
        "gross_heat_in_w",
        "gross_heat_out_w",
        "signed_balance_w",
        "cooling_required_w",
        "heating_required_w",
        "capacity_comparison_balance_w",
        "capacity_required_w",
        "margin_w",
        "utilization",
        "reserve_fraction",
        "bottleneck_rank",
    ):
        payload[field] = None
    payload.update(
        calculation_status=CalculationStatus.INCOMPLETE,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        reserve_status=ReserveStatus.UNAVAILABLE,
        diagnostic_codes=("CONTRIBUTION_INVALID",),
    )

    stage = StageBalance.model_validate(payload)

    assert stage.known_heat_in_subtotal_w == 4.0
    assert stage.capacity_w == 10.0
    assert stage.signed_balance_w is None


def test_numeric_overflow_may_make_known_subtotals_unavailable() -> None:
    payload = _positive_stage().model_dump()
    for field in (
        "known_heat_in_subtotal_w",
        "known_heat_out_subtotal_w",
        "gross_heat_in_w",
        "gross_heat_out_w",
        "signed_balance_w",
        "cooling_required_w",
        "heating_required_w",
        "capacity_comparison_balance_w",
        "capacity_required_w",
        "margin_w",
        "utilization",
        "reserve_fraction",
        "bottleneck_rank",
    ):
        payload[field] = None
    payload.update(
        calculation_status=CalculationStatus.INCOMPLETE,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        reserve_status=ReserveStatus.UNAVAILABLE,
        diagnostic_codes=("BALANCE_NUMERIC_INVALID",),
    )

    stage = StageBalance.model_validate(payload)

    assert stage.known_heat_in_subtotal_w is None
    assert stage.known_heat_out_subtotal_w is None


def test_derived_ratio_overflow_preserves_finite_independent_values() -> None:
    payload = _positive_stage().model_dump()
    payload.update(
        known_heat_in_subtotal_w=1.0e308,
        gross_heat_in_w=1.0e308,
        signed_balance_w=1.0e308,
        cooling_required_w=1.0e308,
        capacity_comparison_balance_w=1.0e308,
        capacity_required_w=1.0e308,
        capacity_w=5.0e-324,
        margin_w=None,
        utilization=None,
        reserve_fraction=None,
        reserve_status=ReserveStatus.UNAVAILABLE,
        bottleneck_rank=None,
        calculation_status=CalculationStatus.INCOMPLETE,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        diagnostic_codes=("BALANCE_NUMERIC_INVALID",),
    )

    stage = StageBalance.model_validate(payload)

    assert stage.signed_balance_w == 1.0e308
    assert stage.capacity_required_w == 1.0e308
    assert stage.utilization is None


def test_missing_capacity_preserves_the_complete_thermal_ledger() -> None:
    payload = _positive_stage().model_dump()
    for field in (
        "capacity_w",
        "capacity_comparison_balance_w",
        "capacity_required_w",
        "margin_w",
        "utilization",
        "reserve_fraction",
        "bottleneck_rank",
    ):
        payload[field] = None
    payload.update(
        calculation_status=CalculationStatus.INCOMPLETE,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        reserve_status=ReserveStatus.UNAVAILABLE,
        diagnostic_codes=("CAPACITY_REQUIRED_MISSING",),
    )

    stage = StageBalance.model_validate(payload)

    assert stage.signed_balance_w == 4.0
    assert stage.capacity_provenance is not None
    assert stage.margin_w is None


def test_heating_required_retains_capacity_diff_without_rating() -> None:
    stage = StageBalance(
        stage_id="stage-a",
        known_heat_in_subtotal_w=0.0,
        known_heat_out_subtotal_w=2.0,
        gross_heat_in_w=0.0,
        gross_heat_out_w=2.0,
        signed_balance_w=-2.0,
        cooling_required_w=0.0,
        heating_required_w=2.0,
        capacity_comparison_balance_w=-2.0,
        capacity_required_w=0.0,
        capacity_w=10.0,
        capacity_basis=CapacityBasis.TOTAL_HEAT_LIFT,
        capacity_provenance=_provenance("stage-a"),
        reserve_status=ReserveStatus.UNAVAILABLE,
        contribution_ids=("path-a",),
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.UNREVIEWED,
        feasibility_status=FeasibilityStatus.HEATING_REQUIRED,
        diagnostic_codes=("HEATING_REQUIRED_FOR_SETPOINT",),
    )

    assert stage.capacity_required_w == 0.0
    assert stage.margin_w is None


def test_screening_result_may_retain_only_a_labeled_margin() -> None:
    payload = _positive_stage().model_dump()
    payload.update(
        capacity_provenance=_provenance("stage-a", screening=True).model_dump(),
        applicability_status=ApplicabilityStatus.SCREENING_ONLY,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        utilization=None,
        reserve_fraction=None,
        reserve_status=ReserveStatus.UNAVAILABLE,
        bottleneck_rank=None,
        diagnostic_codes=("CAPACITY_SCREENING_ONLY",),
    )

    stage = StageBalance.model_validate(payload)

    assert stage.margin_w == 6.0
    assert stage.feasibility_status is FeasibilityStatus.UNAVAILABLE


def test_applicable_capacity_requires_matching_configurations() -> None:
    payload = _positive_stage().model_dump()
    payload["capacity_provenance"] = _provenance("stage-a", screening=True).model_dump()

    with pytest.raises(ValidationError, match="matching configurations"):
        StageBalance.model_validate(payload)


def test_screening_capacity_requires_mismatch_and_exact_diagnostic() -> None:
    payload = _positive_stage().model_dump()
    payload.update(
        applicability_status=ApplicabilityStatus.SCREENING_ONLY,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        utilization=None,
        reserve_fraction=None,
        reserve_status=ReserveStatus.UNAVAILABLE,
        bottleneck_rank=None,
        diagnostic_codes=("UNRELATED_NOTICE",),
    )

    with pytest.raises(ValidationError, match="differing configurations"):
        StageBalance.model_validate(payload)

    payload["capacity_provenance"] = _provenance("stage-a", screening=True).model_dump()
    with pytest.raises(ValidationError, match="requires its diagnostic code"):
        StageBalance.model_validate(payload)


@pytest.mark.parametrize(
    ("load_w", "expected_margin", "expected_status", "diagnostics"),
    [
        (4.0, -4.0, FeasibilityStatus.INFEASIBLE, ()),
        (
            0.0,
            0.0,
            FeasibilityStatus.INDETERMINATE_ZERO_CAPACITY,
            ("ZERO_CAPACITY_INDETERMINATE",),
        ),
    ],
)
def test_zero_capacity_states_have_no_ratios_or_rank(
    load_w: float,
    expected_margin: float,
    expected_status: FeasibilityStatus,
    diagnostics: tuple[str, ...],
) -> None:
    payload = _positive_stage(load_w=load_w).model_dump()
    payload.update(
        capacity_w=0.0,
        margin_w=expected_margin,
        utilization=None,
        reserve_fraction=None,
        reserve_status=ReserveStatus.UNAVAILABLE,
        bottleneck_rank=None,
        feasibility_status=expected_status,
        diagnostic_codes=diagnostics,
    )

    stage = StageBalance.model_validate(payload)

    assert stage.margin_w == expected_margin
    assert stage.utilization is None


def test_reserve_status_follows_explicit_threshold() -> None:
    stage = _positive_stage().model_copy(
        update={
            "reserve_threshold": 0.7,
            "reserve_status": ReserveStatus.BELOW_RESERVE,
        }
    )

    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
    assert stage.reserve_status is ReserveStatus.BELOW_RESERVE


def test_balance_collection_aggregates_statuses_and_orders_bottlenecks() -> None:
    stage_a = _positive_stage(
        "stage-a", load_w=8.0, rank=1, evidence=EvidenceStatus.VERIFIED
    )
    stage_b = _positive_stage(
        "stage-b", load_w=4.0, rank=2, evidence=EvidenceStatus.UNREVIEWED
    )
    stages = (stage_a, stage_b)
    system = _system(stages, evidence=EvidenceStatus.UNREVIEWED)

    result = BalanceEvaluation(stages, system, ())

    assert result.system_balance.primary_bottleneck_stage_id == "stage-a"
    with pytest.raises(FrozenInstanceError):
        result.system_balance = system  # type: ignore[misc]


def test_balance_collection_rejects_rank_order_inconsistent_with_reserve() -> None:
    stage_a = _positive_stage("stage-a", load_w=8.0, rank=2)
    stage_b = _positive_stage("stage-b", load_w=4.0, rank=1)
    stages = (stage_a, stage_b)
    system = _system(stages, primary="stage-b")

    with pytest.raises(ValueError, match="bottleneck ranks"):
        BalanceEvaluation(stages, system, ())


def test_rank_is_assigned_only_after_complete_system_eligibility_is_known() -> None:
    unranked = _positive_stage().model_copy(update={"bottleneck_rank": None})
    assert unranked.bottleneck_rank is None

    with pytest.raises(ValueError, match="bottleneck ranks"):
        BalanceEvaluation((unranked,), _system((unranked,), primary=None), ())


def test_boundary_failure_may_worsen_system_status_beyond_complete_stages() -> None:
    stage = _positive_stage().model_copy(update={"bottleneck_rank": None})
    system = _system(
        (stage,),
        calculation=CalculationStatus.INCOMPLETE,
        applicability=ApplicabilityStatus.OUT_OF_DOMAIN,
        evidence=EvidenceStatus.NOT_ASSESSED,
        feasibility=FeasibilityStatus.UNAVAILABLE,
        primary=None,
        diagnostics=("BOUNDARY_CONTRIBUTION_INVALID",),
    )

    result = BalanceEvaluation((stage,), system, ())

    assert result.system_balance.calculation_status is CalculationStatus.INCOMPLETE
    assert (
        result.system_balance.applicability_status is ApplicabilityStatus.OUT_OF_DOMAIN
    )


def test_out_of_domain_system_cannot_claim_complete_calculation() -> None:
    stage = _positive_stage().model_copy(update={"bottleneck_rank": None})

    with pytest.raises(ValidationError, match="cannot be complete"):
        _system(
            (stage,),
            applicability=ApplicabilityStatus.OUT_OF_DOMAIN,
            feasibility=FeasibilityStatus.UNAVAILABLE,
            primary=None,
        )


def test_screening_stage_makes_system_feasibility_and_bottleneck_unavailable() -> None:
    payload = _positive_stage().model_dump()
    payload.update(
        capacity_provenance=_provenance("stage-a", screening=True).model_dump(),
        applicability_status=ApplicabilityStatus.SCREENING_ONLY,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        utilization=None,
        reserve_fraction=None,
        reserve_status=ReserveStatus.UNAVAILABLE,
        bottleneck_rank=None,
        diagnostic_codes=("CAPACITY_SCREENING_ONLY",),
    )
    stage = StageBalance.model_validate(payload)
    stages = (stage,)
    system = _system(
        stages,
        applicability=ApplicabilityStatus.SCREENING_ONLY,
        feasibility=FeasibilityStatus.UNAVAILABLE,
        primary=None,
    )

    result = BalanceEvaluation(stages, system, ())

    assert result.system_balance.feasibility_status is FeasibilityStatus.UNAVAILABLE


def test_top_level_result_requires_deterministically_merged_diagnostics() -> None:
    stage = _positive_stage()
    balances = BalanceEvaluation(
        (stage,),
        _system((stage,)),
        (_diagnostic("BALANCE_NOTICE", "/balances"),),
    )
    components = ComponentEvaluation(
        contributions=(),
        capacities=(),
        cables=(),
        diagnostics=(_diagnostic("COMPONENT_NOTICE", "/components"),),
    )
    merged = (*balances.diagnostics, *components.diagnostics)

    result = ThermalBudgetEvaluation(components, balances, merged)

    assert tuple(item.code for item in result.diagnostics) == (
        "BALANCE_NOTICE",
        "COMPONENT_NOTICE",
    )
    with pytest.raises(ValueError, match="must merge"):
        ThermalBudgetEvaluation(components, balances, tuple(reversed(merged)))


def _diagnostic(code: str, path: str) -> Diagnostic:
    return Diagnostic(
        code=code,
        severity=Severity.INFO,
        message=code,
        path=path,
    )
