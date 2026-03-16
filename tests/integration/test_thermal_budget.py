from copy import deepcopy

import pytest

from cryoopt.analysis import evaluate_balances, evaluate_components
from cryoopt.analysis.thermal_budget import evaluate_thermal_budget
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)
from cryoopt.normalization.inputs import normalize_project_inputs

_REL_TOLERANCE = 1.0e-12
_ABS_TOLERANCE = 1.0e-15


def _expected(value: float) -> object:
    return pytest.approx(value, rel=_REL_TOLERANCE, abs=_ABS_TOLERANCE)


def test_first_slice_matches_complete_analytical_oracle(
    reference_bytes: bytes,
) -> None:
    project = SystemProject.model_validate_json(reference_bytes)
    scenario = normalize_project_inputs(project).scenarios[0]
    original_scenario = deepcopy(scenario)

    result = evaluate_thermal_budget(scenario)

    ordered_contributions = result.components.contributions
    assert tuple(item.contribution_id for item in ordered_contributions) == (
        "payload-fixed-1-fixed",
        "support-1-conduction",
    )
    contributions = {item.owner_id: item for item in ordered_contributions}
    assert contributions["support-1"].heat_current_w == _expected(0.00296)
    assert contributions["payload-fixed-1"].heat_current_w == _expected(0.00104)

    stage = result.balances.stage_balances[0]
    assert stage.known_heat_in_subtotal_w == _expected(0.004)
    assert stage.known_heat_out_subtotal_w == _expected(0.0)
    assert stage.gross_heat_in_w == _expected(0.004)
    assert stage.gross_heat_out_w == _expected(0.0)
    assert stage.signed_balance_w == _expected(0.004)
    assert stage.cooling_required_w == _expected(0.004)
    assert stage.heating_required_w == _expected(0.0)
    assert stage.capacity_balance_w == _expected(0.004)
    assert stage.capacity_required_w == _expected(0.004)
    assert stage.capacity_w == _expected(0.005)
    assert stage.margin_w == _expected(0.001)
    assert stage.utilization == _expected(0.8)
    assert stage.reserve_fraction == _expected(0.2)
    assert stage.reserve_threshold == _expected(0.15)
    assert stage.reserve_status is ReserveStatus.MEETS_RESERVE
    assert stage.bottleneck_rank == 1
    assert stage.contribution_ids == (
        "payload-fixed-1-fixed",
        "support-1-conduction",
    )
    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert stage.applicability_status is ApplicabilityStatus.APPLICABLE
    assert stage.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
    assert stage.diagnostic_codes == ()

    system = result.balances.system_balance
    assert system.stage_ids == ("stage-4k",)
    assert system.boundary_residual_w == _expected(0.0)
    assert system.conservation_tolerance_w == _expected(2.96e-15)
    assert system.primary_bottleneck_stage_id == "stage-4k"
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.applicability_status is ApplicabilityStatus.APPLICABLE
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert system.diagnostic_codes == ()
    assert result.diagnostics == ()
    assert scenario == original_scenario


def test_balance_orchestration_does_not_mutate_component_results(
    reference_bytes: bytes,
) -> None:
    project = SystemProject.model_validate_json(reference_bytes)
    scenario = normalize_project_inputs(project).scenarios[0]
    components = evaluate_components(scenario)
    original_components = deepcopy(components)

    evaluate_balances(scenario, components)

    assert components == original_components
