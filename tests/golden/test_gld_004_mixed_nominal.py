from copy import deepcopy
from pathlib import Path

import pytest

from cryoopt.analysis import evaluate_thermal_budget
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)
from cryoopt.normalization.inputs import normalize_project_inputs

_PROJECT = (
    Path(__file__).parents[2] / "examples" / "golden" / "gld_004" / "project.json"
)
_REL_TOLERANCE = 1.0e-12
_ABS_TOLERANCE = 1.0e-15


def _expected(value: float) -> object:
    return pytest.approx(value, rel=_REL_TOLERANCE, abs=_ABS_TOLERANCE)


def test_gld_004_matches_independent_mixed_load_oracle() -> None:
    project = SystemProject.model_validate_json(_PROJECT.read_bytes())
    scenario = normalize_project_inputs(project).scenarios[0]
    original = deepcopy(scenario)

    result = evaluate_thermal_budget(scenario)

    expected_ids = (
        "cable-nominal-segment-001",
        "control-i2r-electrical-stage-4k",
        "payload-fixed-fixed",
        "radiation-nominal-radiation",
        "support-nominal-conduction",
    )
    assert tuple(c.contribution_id for c in result.components.contributions) == (
        expected_ids
    )
    heat_by_owner = {
        contribution.owner_id: contribution.heat_current_w
        for contribution in result.components.contributions
    }
    assert heat_by_owner == {
        "cable-nominal": _expected(0.0000012),
        "control-i2r": _expected(0.00002),
        "payload-fixed": _expected(0.0001),
        "radiation-nominal": _expected(0.000005525212834053308),
        "support-nominal": _expected(0.00006),
    }

    cable = result.components.cables[0].result
    assert cable is not None
    assert cable.mass_kg == _expected(0.004)
    assert cable.delay_s == _expected(1.0e-8)
    assert cable.diagnostic_codes == ()

    stage = result.balances.stage_balances[0]
    total = 0.0001867252128340533
    assert stage.known_heat_in_subtotal_w == _expected(total)
    assert stage.known_heat_out_subtotal_w == _expected(0.0)
    assert stage.gross_heat_in_w == _expected(total)
    assert stage.gross_heat_out_w == _expected(0.0)
    assert stage.signed_balance_w == _expected(total)
    assert stage.cooling_required_w == _expected(total)
    assert stage.heating_required_w == _expected(0.0)
    assert stage.capacity_balance_w == _expected(total)
    assert stage.capacity_required_w == _expected(total)
    assert stage.capacity_w == _expected(0.00025)
    assert stage.margin_w == _expected(0.00006327478716594669)
    assert stage.utilization == _expected(0.7469008513362132)
    assert stage.reserve_fraction == _expected(0.25309914866378677)
    assert stage.reserve_threshold == _expected(0.2)
    assert stage.reserve_status is ReserveStatus.MEETS_RESERVE
    assert stage.bottleneck_rank == 1
    assert stage.contribution_ids == expected_ids
    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert stage.applicability_status is ApplicabilityStatus.APPLICABLE
    assert stage.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
    assert stage.diagnostic_codes == ()

    system = result.balances.system_balance
    assert system.stage_ids == ("stage-4k",)
    assert system.boundary_residual_w == _expected(0.0)
    assert system.conservation_tolerance_w == _expected(6.0e-17)
    assert system.primary_bottleneck_stage_id == "stage-4k"
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.applicability_status is ApplicabilityStatus.APPLICABLE
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert system.diagnostic_codes == ()
    assert result.diagnostics == ()
    assert scenario == original
