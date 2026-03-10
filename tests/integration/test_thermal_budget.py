from copy import deepcopy

import pytest

from cryoopt.analysis import evaluate_balances, evaluate_components
from cryoopt.analysis.thermal_budget import evaluate_thermal_budget
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.status import (
    FeasibilityStatus,
    ReserveStatus,
)
from cryoopt.normalization.inputs import normalize_project_inputs


def test_first_slice_matches_complete_analytical_oracle(
    reference_bytes: bytes,
) -> None:
    project = SystemProject.model_validate_json(reference_bytes)
    scenario = normalize_project_inputs(project).scenarios[0]
    original_scenario = deepcopy(scenario)

    result = evaluate_thermal_budget(scenario)

    contributions = {
        item.owner_id: item for item in result.components.contributions
    }
    assert contributions["support-1"].heat_current_w == pytest.approx(0.00296)
    assert contributions["payload-fixed-1"].heat_current_w == pytest.approx(
        0.00104
    )

    stage = result.balances.stage_balances[0]
    assert stage.signed_balance_w == pytest.approx(0.004)
    assert stage.cooling_required_w == pytest.approx(0.004)
    assert stage.capacity_w == pytest.approx(0.005)
    assert stage.margin_w == pytest.approx(0.001)
    assert stage.utilization == pytest.approx(0.8)
    assert stage.reserve_fraction == pytest.approx(0.2)
    assert stage.reserve_threshold == pytest.approx(0.15)
    assert stage.reserve_status is ReserveStatus.MEETS_RESERVE
    assert stage.bottleneck_rank == 1
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE

    system = result.balances.system_balance
    assert system.boundary_residual_w == pytest.approx(0.0)
    assert system.primary_bottleneck_stage_id == "stage-4k"
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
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
