from typing import cast

from tests.unit.diff_support import scenario

from cryoopt.analysis.diff_models import (
    ComparableScenario,
    DiffStatus,
)
from cryoopt.analysis.scenario_diff import compare_named_scenarios
from cryoopt.contracts.balances import StageBalance, SystemBalance
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)


def test_shared_stage_capacity_basis_mismatch_fails_before_rows() -> None:
    baseline = scenario("baseline")
    candidate = _with_basis(
        scenario("candidate"), CapacityBasis.INCREMENTAL_EXTERNAL_LOAD
    )

    result = compare_named_scenarios(
        (candidate, baseline), baseline_scenario_id="baseline"
    )

    assert result.status is DiffStatus.FAILED
    assert result.metrics == ()
    assert len(result.diagnostics) == 1
    diagnostic = result.diagnostics[0]
    assert diagnostic.code == "COMPARISON_INCOMPATIBLE_RUN"
    assert diagnostic.path == "/outcomes/candidate/basis"
    assert diagnostic.object_id == "candidate"
    differing = cast(tuple[str, ...], diagnostic.context["differing_fields"])
    assert differing == ("capacity_basis[stage-a]",)


def test_different_nonshared_stage_bases_remain_incomplete() -> None:
    baseline = scenario("baseline", stage_id="stage-a")
    candidate = _with_basis(
        scenario("candidate", stage_id="stage-b"),
        CapacityBasis.INCREMENTAL_EXTERNAL_LOAD,
    )

    result = compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )

    assert result.status is DiffStatus.INCOMPLETE
    assert len(result.metrics) == 14
    assert all(
        item.code != "COMPARISON_INCOMPATIBLE_RUN" for item in result.diagnostics
    )


def test_null_capacity_basis_retains_metric_unavailability() -> None:
    baseline = scenario("baseline")
    candidate = _without_capacity(scenario("candidate"))

    result = compare_named_scenarios(
        (baseline, candidate), baseline_scenario_id="baseline"
    )

    assert result.status is DiffStatus.INCOMPLETE
    assert result.metrics
    assert all(
        item.code != "COMPARISON_INCOMPATIBLE_RUN" for item in result.diagnostics
    )


def _with_basis(
    outcome: ComparableScenario, capacity_basis: CapacityBasis
) -> ComparableScenario:
    stage = outcome.stage_balances[0].model_copy(
        update={"capacity_basis": capacity_basis}
    )
    return ComparableScenario(
        scenario_id=outcome.scenario_id,
        basis=outcome.basis,
        stage_balances=(stage,),
        system_balance=outcome.system_balance,
        diagnostics=outcome.diagnostics,
    )


def _without_capacity(outcome: ComparableScenario) -> ComparableScenario:
    payload = outcome.stage_balances[0].model_dump()
    for field in (
        "capacity_comparison_balance_w",
        "capacity_required_w",
        "capacity_w",
        "capacity_basis",
        "capacity_provenance",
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
    system = SystemBalance(
        stage_ids=(stage.stage_id,),
        primary_bottleneck_stage_id=None,
        boundary_residual_w=0.0,
        conservation_tolerance_w=0.0,
        calculation_status=CalculationStatus.INCOMPLETE,
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.UNREVIEWED,
        feasibility_status=FeasibilityStatus.UNAVAILABLE,
        diagnostic_codes=("CAPACITY_REQUIRED_MISSING",),
    )
    return ComparableScenario(outcome.scenario_id, outcome.basis, (stage,), system)
