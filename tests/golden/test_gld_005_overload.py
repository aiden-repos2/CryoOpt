from copy import deepcopy
from pathlib import Path

import pytest

from cryoopt.analysis.thermal_budget import evaluate_thermal_budget
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    FeasibilityStatus,
    ReserveStatus,
)
from cryoopt.domain.system import ScenarioInputs
from cryoopt.normalization.inputs import normalize_project_inputs

_PROJECT = Path(__file__).resolve().parents[2] / "examples/golden/gld_005/project.json"
_RTOL = 1.0e-12
_ATOL = 1.0e-15


def _expected(value: float) -> object:
    return pytest.approx(value, rel=_RTOL, abs=_ATOL)


def _scenario() -> ScenarioInputs:
    project = SystemProject.model_validate_json(_PROJECT.read_bytes())
    return normalize_project_inputs(project).scenarios[0]


def test_gld_005_overload_matches_independent_oracle() -> None:
    scenario = _scenario()
    original = deepcopy(scenario)

    result = evaluate_thermal_budget(scenario)

    contributions = result.components.contributions
    assert tuple(item.contribution_id for item in contributions) == (
        "cold-load-a-fixed",
        "cold-load-b-fixed",
        "warm-load-fixed",
    )
    assert tuple(item.heat_current_w for item in contributions) == pytest.approx(
        (7.0, 5.0, 5.0), rel=_RTOL, abs=_ATOL
    )
    assert tuple(item.receiving_stage_id for item in contributions) == (
        "stage-cold",
        "stage-cold",
        "stage-warm",
    )
    assert all(item.status is ContributionStatus.VALID for item in contributions)
    assert all(item.endpoint_node_ids == () for item in contributions)
    assert all(
        len(item.ledger_entries) == 1
        and item.ledger_entries[0].signed_heat_w == item.heat_current_w
        for item in contributions
    )

    stages = result.balances.stage_balances
    assert tuple(stage.stage_id for stage in stages) == (
        "stage-cold",
        "stage-warm",
    )
    cold, warm = stages

    assert cold.known_heat_in_subtotal_w == _expected(12.0)
    assert cold.known_heat_out_subtotal_w == _expected(0.0)
    assert cold.gross_heat_in_w == _expected(12.0)
    assert cold.gross_heat_out_w == _expected(0.0)
    assert cold.signed_balance_w == _expected(12.0)
    assert cold.cooling_required_w == _expected(12.0)
    assert cold.heating_required_w == _expected(0.0)
    assert cold.capacity_balance_w == _expected(12.0)
    assert cold.capacity_required_w == _expected(12.0)
    assert cold.capacity_w == _expected(10.0)
    assert cold.margin_w == _expected(-2.0)
    assert cold.utilization == _expected(1.2)
    assert cold.reserve_fraction == _expected(-0.2)
    assert cold.reserve_threshold == _expected(0.25)
    assert cold.reserve_status is ReserveStatus.BELOW_RESERVE
    assert cold.bottleneck_rank == 1
    assert cold.contribution_ids == (
        "cold-load-a-fixed",
        "cold-load-b-fixed",
    )
    assert cold.calculation_status is CalculationStatus.COMPLETE
    assert cold.applicability_status is ApplicabilityStatus.APPLICABLE
    assert cold.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert cold.feasibility_status is FeasibilityStatus.INFEASIBLE
    assert cold.diagnostic_codes == ()

    assert warm.known_heat_in_subtotal_w == _expected(5.0)
    assert warm.known_heat_out_subtotal_w == _expected(0.0)
    assert warm.gross_heat_in_w == _expected(5.0)
    assert warm.gross_heat_out_w == _expected(0.0)
    assert warm.signed_balance_w == _expected(5.0)
    assert warm.cooling_required_w == _expected(5.0)
    assert warm.heating_required_w == _expected(0.0)
    assert warm.capacity_balance_w == _expected(5.0)
    assert warm.capacity_required_w == _expected(5.0)
    assert warm.capacity_w == _expected(10.0)
    assert warm.margin_w == _expected(5.0)
    assert warm.utilization == _expected(0.5)
    assert warm.reserve_fraction == _expected(0.5)
    assert warm.reserve_threshold == _expected(0.25)
    assert warm.reserve_status is ReserveStatus.MEETS_RESERVE
    assert warm.bottleneck_rank == 2
    assert warm.contribution_ids == ("warm-load-fixed",)
    assert warm.calculation_status is CalculationStatus.COMPLETE
    assert warm.applicability_status is ApplicabilityStatus.APPLICABLE
    assert warm.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert warm.feasibility_status is FeasibilityStatus.FEASIBLE
    assert warm.diagnostic_codes == ()

    system = result.balances.system_balance
    assert system.stage_ids == ("stage-cold", "stage-warm")
    assert system.primary_bottleneck_stage_id == "stage-cold"
    assert system.boundary_residual_w == _expected(0.0)
    assert system.conservation_tolerance_w == _expected(0.0)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.applicability_status is ApplicabilityStatus.APPLICABLE
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert system.feasibility_status is FeasibilityStatus.INFEASIBLE
    assert system.diagnostic_codes == ()
    assert result.diagnostics == ()
    assert scenario == original
