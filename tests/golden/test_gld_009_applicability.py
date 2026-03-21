from copy import deepcopy

from tests.golden.gld_009_support import PROJECT, close, registry

from cryoopt.analysis import evaluate_thermal_budget
from cryoopt.analysis.results import ThermalBudgetEvaluation
from cryoopt.catalogs import resolve_project_catalogs
from cryoopt.contracts.diagnostics import Severity
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)
from cryoopt.normalization.inputs import normalize_project_inputs


def test_gld_009_analysis_propagates_applicable_and_screening_states() -> None:
    catalog_registry = registry()
    project = SystemProject.model_validate_json(PROJECT.read_bytes(), strict=True)
    calculation = resolve_project_catalogs(
        project, catalog_registry
    ).calculation_project
    inputs = normalize_project_inputs(calculation)
    original_inputs = deepcopy(inputs)
    scenarios = {item.scenario_id: item for item in inputs.scenarios}

    control = evaluate_thermal_budget(scenarios["applicable-control"])
    screening = evaluate_thermal_budget(scenarios["configuration-mismatch"])

    _assert_common_numerics(control)
    _assert_common_numerics(screening)
    _assert_control(control)
    _assert_screening(screening)
    assert inputs == original_inputs


def _assert_common_numerics(result: ThermalBudgetEvaluation) -> None:
    assert tuple(item.contribution_id for item in result.components.contributions) == (
        "payload-fixed",
    )
    assert result.components.contributions[0].heat_current_w == close(0.004)
    assert len(result.components.capacities) == 1
    capacity = result.components.capacities[0]
    assert capacity.calculation_status is CalculationStatus.COMPLETE
    assert capacity.capacity_w == close(0.005)
    assert capacity.data_reference.record_id == "gld-009-approved-capacity"
    stage = result.balances.stage_balances[0]
    assert stage.known_heat_in_subtotal_w == close(0.004)
    assert stage.known_heat_out_subtotal_w == close(0.0)
    assert stage.gross_heat_in_w == close(0.004)
    assert stage.gross_heat_out_w == close(0.0)
    assert stage.signed_balance_w == close(0.004)
    assert stage.cooling_required_w == close(0.004)
    assert stage.heating_required_w == close(0.0)
    assert stage.capacity_balance_w == close(0.004)
    assert stage.capacity_required_w == close(0.004)
    assert stage.capacity_w == close(0.005)
    assert stage.margin_w == close(0.001)
    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert stage.evidence_status is EvidenceStatus.NOT_ASSESSED
    system = result.balances.system_balance
    assert system.stage_ids == ("stage-4k",)
    assert system.boundary_residual_w == close(0.0)
    assert system.conservation_tolerance_w == close(0.0)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED


def _assert_control(result: ThermalBudgetEvaluation) -> None:
    capacity = result.components.capacities[0]
    assert capacity.applicability_status is ApplicabilityStatus.APPLICABLE
    assert capacity.diagnostic_codes == ()
    stage = result.balances.stage_balances[0]
    assert stage.utilization == close(0.8)
    assert stage.reserve_fraction == close(0.2)
    assert stage.reserve_threshold == close(0.15)
    assert stage.reserve_status is ReserveStatus.MEETS_RESERVE
    assert stage.bottleneck_rank == 1
    assert stage.applicability_status is ApplicabilityStatus.APPLICABLE
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
    assert stage.diagnostic_codes == ()
    system = result.balances.system_balance
    assert system.primary_bottleneck_stage_id == "stage-4k"
    assert system.applicability_status is ApplicabilityStatus.APPLICABLE
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert system.diagnostic_codes == ()
    assert result.components.diagnostics == ()
    assert result.balances.diagnostics == ()
    assert result.diagnostics == ()


def _assert_screening(result: ThermalBudgetEvaluation) -> None:
    capacity = result.components.capacities[0]
    assert capacity.operating_configuration_id == "gld-009-alternate-config"
    assert capacity.baseline_configuration_id == "gld-009-reference-config"
    assert capacity.applicability_status is ApplicabilityStatus.SCREENING_ONLY
    assert capacity.diagnostic_codes == ("CAPACITY_SCREENING_ONLY",)
    stage = result.balances.stage_balances[0]
    assert stage.utilization is None
    assert stage.reserve_fraction is None
    assert stage.reserve_status is ReserveStatus.UNAVAILABLE
    assert stage.bottleneck_rank is None
    assert stage.applicability_status is ApplicabilityStatus.SCREENING_ONLY
    assert stage.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert stage.diagnostic_codes == ("CAPACITY_SCREENING_ONLY",)
    system = result.balances.system_balance
    assert system.primary_bottleneck_stage_id is None
    assert system.applicability_status is ApplicabilityStatus.SCREENING_ONLY
    assert system.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert system.diagnostic_codes == ("CAPACITY_SCREENING_ONLY",)
    assert result.balances.diagnostics == ()
    assert len(result.components.diagnostics) == 1
    assert result.diagnostics == result.components.diagnostics
    diagnostic = result.diagnostics[0]
    assert diagnostic.code == "CAPACITY_SCREENING_ONLY"
    assert diagnostic.severity is Severity.WARNING
    assert diagnostic.path == "/nodes/stage-4k/capacity"
    assert diagnostic.object_id == "stage-4k"
    assert dict(diagnostic.context) == {
        "operating_configuration_id": "gld-009-alternate-config",
        "baseline_configuration_id": "gld-009-reference-config",
    }
