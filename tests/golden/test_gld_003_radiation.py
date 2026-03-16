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

_PROJECT = Path(__file__).resolve().parents[2] / "examples/golden/gld_003/project.json"
_RTOL = 1.0e-12
_ATOL = 1.0e-15


def _expected(value: float) -> object:
    return pytest.approx(value, rel=_RTOL, abs=_ATOL)


def _scenario() -> ScenarioInputs:
    project = SystemProject.model_validate_json(_PROJECT.read_bytes())
    return normalize_project_inputs(project).scenarios[0]


def test_gld_003_nested_radiation_matches_independent_oracle() -> None:
    scenario = _scenario()
    original = deepcopy(scenario)

    result = evaluate_thermal_budget(scenario)

    contributions = result.components.contributions
    assert tuple(item.contribution_id for item in contributions) == (
        "rad-ambient-warm-radiation",
        "rad-warm-cold-radiation",
    )
    ambient_warm, warm_cold = contributions
    assert ambient_warm.status is ContributionStatus.VALID
    assert ambient_warm.endpoint_node_ids == ("ambient", "stage-warm")
    assert ambient_warm.heat_current_w == _expected(453.629953534754352)
    assert tuple(item.node_id for item in ambient_warm.ledger_entries) == (
        "ambient",
        "stage-warm",
    )
    assert tuple(
        item.signed_heat_w for item in ambient_warm.ledger_entries
    ) == pytest.approx(
        (-453.629953534754352, 453.629953534754352),
        rel=_RTOL,
        abs=_ATOL,
    )
    assert warm_cold.status is ContributionStatus.VALID
    assert warm_cold.endpoint_node_ids == ("stage-warm", "stage-cold")
    assert warm_cold.heat_current_w == _expected(5.66980738174251095706)
    assert tuple(item.node_id for item in warm_cold.ledger_entries) == (
        "stage-warm",
        "stage-cold",
    )
    assert tuple(
        item.signed_heat_w for item in warm_cold.ledger_entries
    ) == pytest.approx(
        (-5.66980738174251095706, 5.66980738174251095706),
        rel=_RTOL,
        abs=_ATOL,
    )
    assert all(
        item.applicability_status is ApplicabilityStatus.APPLICABLE
        for item in contributions
    )
    assert all(
        item.evidence_status is EvidenceStatus.NOT_ASSESSED for item in contributions
    )

    stages = result.balances.stage_balances
    assert tuple(stage.stage_id for stage in stages) == (
        "stage-cold",
        "stage-warm",
    )
    cold, warm = stages

    assert cold.known_heat_in_subtotal_w == _expected(5.66980738174251095706)
    assert cold.known_heat_out_subtotal_w == _expected(0.0)
    assert cold.gross_heat_in_w == _expected(5.66980738174251095706)
    assert cold.gross_heat_out_w == _expected(0.0)
    assert cold.signed_balance_w == _expected(5.66980738174251095706)
    assert cold.cooling_required_w == _expected(5.66980738174251095706)
    assert cold.heating_required_w == _expected(0.0)
    assert cold.capacity_balance_w == _expected(5.66980738174251095706)
    assert cold.capacity_required_w == _expected(5.66980738174251095706)
    assert cold.capacity_w == _expected(10.0)
    assert cold.margin_w == _expected(4.33019261825748904294)
    assert cold.utilization == _expected(0.566980738174251095706)
    assert cold.reserve_fraction == _expected(0.433019261825748904294)
    assert cold.reserve_threshold == _expected(0.1)
    assert cold.reserve_status is ReserveStatus.MEETS_RESERVE
    assert cold.bottleneck_rank == 2
    assert cold.contribution_ids == ("rad-warm-cold-radiation",)
    assert cold.feasibility_status is FeasibilityStatus.FEASIBLE

    assert warm.known_heat_in_subtotal_w == _expected(453.629953534754352)
    assert warm.known_heat_out_subtotal_w == _expected(5.66980738174251095706)
    assert warm.gross_heat_in_w == _expected(453.629953534754352)
    assert warm.gross_heat_out_w == _expected(5.66980738174251095706)
    assert warm.signed_balance_w == _expected(447.96014615301184104294)
    assert warm.cooling_required_w == _expected(447.96014615301184104294)
    assert warm.heating_required_w == _expected(0.0)
    assert warm.capacity_balance_w == _expected(447.96014615301184104294)
    assert warm.capacity_required_w == _expected(447.96014615301184104294)
    assert warm.capacity_w == _expected(500.0)
    assert warm.margin_w == _expected(52.03985384698815895706)
    assert warm.utilization == _expected(0.89592029230602368208588)
    assert warm.reserve_fraction == _expected(0.10407970769397631791412)
    assert warm.reserve_threshold == _expected(0.1)
    assert warm.reserve_status is ReserveStatus.MEETS_RESERVE
    assert warm.bottleneck_rank == 1
    assert warm.contribution_ids == (
        "rad-ambient-warm-radiation",
        "rad-warm-cold-radiation",
    )
    assert warm.feasibility_status is FeasibilityStatus.FEASIBLE

    for stage in stages:
        assert stage.calculation_status is CalculationStatus.COMPLETE
        assert stage.applicability_status is ApplicabilityStatus.APPLICABLE
        assert stage.evidence_status is EvidenceStatus.NOT_ASSESSED
        assert stage.diagnostic_codes == ()

    system = result.balances.system_balance
    assert system.stage_ids == ("stage-cold", "stage-warm")
    assert system.primary_bottleneck_stage_id == "stage-warm"
    assert system.boundary_residual_w == _expected(0.0)
    assert system.conservation_tolerance_w == _expected(4.53629953534754352e-10)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.applicability_status is ApplicabilityStatus.APPLICABLE
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert system.diagnostic_codes == ()
    assert result.diagnostics == ()
    assert scenario == original
