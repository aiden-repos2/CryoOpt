from pathlib import Path

import pytest

from cryoopt.analysis import evaluate_thermal_budget
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.status import (
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)
from cryoopt.normalization.inputs import normalize_project_inputs

_PROJECT = (
    Path(__file__).parents[2] / "examples" / "golden" / "gld_007" / "project.json"
)
_REL_TOLERANCE = 1.0e-12
_ABS_TOLERANCE = 1.0e-15


def _expected(value: float) -> object:
    return pytest.approx(value, rel=_REL_TOLERANCE, abs=_ABS_TOLERANCE)


def test_gld_007_authored_units_normalize_to_equal_systems_and_results() -> None:
    project = SystemProject.model_validate_json(_PROJECT.read_bytes())
    scenarios = normalize_project_inputs(project).scenarios
    alternate, si = scenarios

    assert alternate.scenario_id == "alternate-unit-input"
    assert si.scenario_id == "si-input"
    assert alternate.system == si.system
    assert alternate.analysis_settings == si.analysis_settings
    assert alternate.model_policy == si.model_policy

    alternate_result = evaluate_thermal_budget(alternate)
    si_result = evaluate_thermal_budget(si)
    assert alternate_result == si_result

    contributions = alternate_result.components.contributions
    assert tuple(item.contribution_id for item in contributions) == (
        "payload-1-fixed",
        "support-1-conduction",
    )
    assert contributions[0].heat_current_w == _expected(0.00104)
    assert contributions[1].heat_current_w == _expected(0.00296)

    stage = alternate_result.balances.stage_balances[0]
    assert stage.signed_balance_w == _expected(0.004)
    assert stage.capacity_w == _expected(0.005)
    assert stage.margin_w == _expected(0.001)
    assert stage.utilization == _expected(0.8)
    assert stage.reserve_fraction == _expected(0.2)
    assert stage.reserve_status is ReserveStatus.MEETS_RESERVE
    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
    assert stage.bottleneck_rank == 1

    system = alternate_result.balances.system_balance
    assert system.boundary_residual_w == _expected(0.0)
    assert system.conservation_tolerance_w == _expected(2.96e-15)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert alternate_result.diagnostics == ()
