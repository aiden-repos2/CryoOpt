from copy import deepcopy

from tests.golden.gld_010_support import (
    CONTRIBUTION_IDS,
    EXPECTED_STAGES,
    ExpectedStage,
    close,
    evaluate_results,
)

from cryoopt.analysis.results import ThermalBudgetEvaluation
from cryoopt.contracts.capacity import AccountingClass, CapacityBasis
from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    FeasibilityStatus,
)


def test_gld_010_forward_results_match_independent_oracles() -> None:
    inputs, results = evaluate_results()
    original_inputs = deepcopy(inputs)

    assert tuple(item.scenario_id for item in inputs.scenarios) == tuple(
        EXPECTED_STAGES
    )
    for scenario_id, expected in EXPECTED_STAGES.items():
        result = results[scenario_id]
        contributions = result.components.contributions
        assert tuple(item.contribution_id for item in contributions) == (
            CONTRIBUTION_IDS
        )
        assert tuple(item.owner_id for item in contributions) == (
            "baseline-parasitic",
            "payload",
        )
        assert contributions[0].heat_current_w == close(0.003)
        assert contributions[1].heat_current_w == close(expected.payload_w)
        _assert_contribution_states(contributions, expected.basis)
        _assert_stage(result, expected)
        _assert_system(result)

    assert inputs == original_inputs


def _assert_contribution_states(
    contributions: tuple[Contribution, ...], basis: CapacityBasis
) -> None:
    for contribution in contributions:
        assert contribution.status is ContributionStatus.VALID
        assert contribution.applicability_status is ApplicabilityStatus.APPLICABLE
        assert contribution.evidence_status is EvidenceStatus.NOT_ASSESSED
        assert contribution.diagnostic_codes == ()
    if basis is CapacityBasis.TOTAL_HEAT_LIFT:
        assert tuple(item.capacity_accounting for item in contributions) == ((), ())
        return
    actual = tuple(
        (entry.stage_id, entry.accounting_class)
        for contribution in contributions
        for entry in contribution.capacity_accounting
    )
    assert actual == (
        ("stage-4k", AccountingClass.INCLUDED_IN_SOURCE_BASELINE),
        ("stage-4k", AccountingClass.INCREMENTAL_EXTERNAL),
    )


def _assert_stage(result: ThermalBudgetEvaluation, expected: ExpectedStage) -> None:
    assert result.components.diagnostics == ()
    assert len(result.components.capacities) == 1
    assert result.components.cables == ()
    stage = result.balances.stage_balances[0]
    assert stage.stage_id == "stage-4k"
    assert stage.known_heat_in_subtotal_w == close(expected.full_load_w)
    assert stage.known_heat_out_subtotal_w == close(0.0)
    assert stage.gross_heat_in_w == close(expected.full_load_w)
    assert stage.gross_heat_out_w == close(0.0)
    assert stage.signed_balance_w == close(expected.full_load_w)
    assert stage.cooling_required_w == close(expected.full_load_w)
    assert stage.heating_required_w == close(0.0)
    assert stage.capacity_balance_w == close(expected.diff_load_w)
    assert stage.capacity_required_w == close(expected.diff_load_w)
    assert stage.capacity_w == close(expected.capacity_w)
    assert stage.margin_w == close(expected.margin_w)
    assert stage.utilization == close(expected.utilization)
    assert stage.reserve_fraction == close(expected.reserve_fraction)
    assert stage.reserve_threshold == close(0.1)
    assert stage.capacity_basis is expected.basis
    assert stage.reserve_status is expected.reserve_status
    assert stage.bottleneck_rank == 1
    assert stage.contribution_ids == CONTRIBUTION_IDS
    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert stage.applicability_status is ApplicabilityStatus.APPLICABLE
    assert stage.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
    assert stage.diagnostic_codes == ()
    assert stage.capacity_provenance is not None
    assert (
        stage.capacity_provenance.operating_configuration_id
        == stage.capacity_provenance.baseline_configuration_id
    )


def _assert_system(result: ThermalBudgetEvaluation) -> None:
    system = result.balances.system_balance
    assert system.stage_ids == ("stage-4k",)
    assert system.primary_bottleneck_stage_id == "stage-4k"
    assert system.boundary_residual_w == close(0.0)
    assert system.conservation_tolerance_w == close(0.0)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.applicability_status is ApplicabilityStatus.APPLICABLE
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert system.diagnostic_codes == ()
    assert result.balances.diagnostics == ()
    assert result.diagnostics == ()
