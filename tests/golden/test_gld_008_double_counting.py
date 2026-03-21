from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import ValidationError

from cryoopt.analysis.thermal_budget import evaluate_thermal_budget
from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    ContributionStatus,
    FeasibilityStatus,
    ReserveStatus,
)
from cryoopt.contracts.validation import ValidationStatus
from cryoopt.normalization.inputs import normalize_project_inputs

_DIRECTORY = Path(__file__).resolve().parents[2] / "examples/golden/gld_008"
_VALID = _DIRECTORY / "project.json"
_INVALID = _DIRECTORY / "project.duplicate-owner.invalid.json"
_RTOL = 1.0e-12
_ATOL = 1.0e-15


def _expected(value: float) -> object:
    return pytest.approx(value, rel=_RTOL, abs=_ATOL)


def test_gld_008_valid_control_has_one_owned_contribution() -> None:
    report = validate_project_bytes(_VALID.read_bytes(), source_name=_VALID.name)
    assert report.status is ValidationStatus.VALID
    assert report.diagnostics == ()
    assert report.source_project_snapshot is not None
    project = report.source_project_snapshot
    scenario = normalize_project_inputs(project).scenarios[0]
    original = deepcopy(scenario)

    result = evaluate_thermal_budget(scenario)

    assert tuple(item.contribution_id for item in result.components.contributions) == (
        "payload-load-fixed",
    )
    contribution = result.components.contributions[0]
    assert contribution.owner_id == "payload-load"
    assert contribution.status is ContributionStatus.VALID
    assert contribution.receiving_stage_id == "stage-test"
    assert contribution.heat_current_w == _expected(3.0)
    assert tuple(
        (entry.node_id, entry.signed_heat_w) for entry in contribution.ledger_entries
    ) == (("stage-test", 3.0),)

    stage = result.balances.stage_balances[0]
    assert stage.stage_id == "stage-test"
    assert stage.known_heat_in_subtotal_w == _expected(3.0)
    assert stage.known_heat_out_subtotal_w == _expected(0.0)
    assert stage.gross_heat_in_w == _expected(3.0)
    assert stage.gross_heat_out_w == _expected(0.0)
    assert stage.signed_balance_w == _expected(3.0)
    assert stage.cooling_required_w == _expected(3.0)
    assert stage.heating_required_w == _expected(0.0)
    assert stage.capacity_balance_w == _expected(3.0)
    assert stage.capacity_required_w == _expected(3.0)
    assert stage.capacity_w == _expected(10.0)
    assert stage.margin_w == _expected(7.0)
    assert stage.utilization == _expected(0.3)
    assert stage.reserve_fraction == _expected(0.7)
    assert stage.reserve_threshold == _expected(0.2)
    assert stage.reserve_status is ReserveStatus.MEETS_RESERVE
    assert stage.bottleneck_rank == 1
    assert stage.contribution_ids == ("payload-load-fixed",)
    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert stage.applicability_status is ApplicabilityStatus.APPLICABLE
    assert stage.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
    assert stage.diagnostic_codes == ()

    system = result.balances.system_balance
    assert system.stage_ids == ("stage-test",)
    assert system.primary_bottleneck_stage_id == "stage-test"
    assert system.boundary_residual_w == _expected(0.0)
    assert system.conservation_tolerance_w == _expected(0.0)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.applicability_status is ApplicabilityStatus.APPLICABLE
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert system.diagnostic_codes == ()
    assert result.diagnostics == ()
    assert scenario == original


def test_gld_008_duplicate_owner_is_rejected_before_analysis() -> None:
    invalid_bytes = _INVALID.read_bytes()

    report = validate_project_bytes(invalid_bytes, source_name=_INVALID.name)

    assert report.status is ValidationStatus.INVALID
    assert report.source_project_snapshot is None
    assert report.input_fingerprint is None
    assert report.fingerprint_policy is None
    ownership_diagnostic = report.diagnostics[0]
    assert ownership_diagnostic.code == "PROJECT_SCHEMA_INVALID"
    assert ownership_diagnostic.path == "/scenarios/0/system"
    assert "component owner IDs must be globally unique" in ownership_diagnostic.message
    with pytest.raises(
        ValidationError, match="component owner IDs must be globally unique"
    ):
        SystemProject.model_validate_json(invalid_bytes, strict=True)
