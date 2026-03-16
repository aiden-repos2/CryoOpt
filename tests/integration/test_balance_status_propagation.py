import json
from dataclasses import replace
from typing import Any, cast

import pytest

from cryoopt.analysis import (
    evaluate_balances,
    evaluate_components,
    evaluate_thermal_budget,
)
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    CalculationStatus,
    FeasibilityStatus,
    ReserveStatus,
)
from cryoopt.domain.paths import ConductiveSupport
from cryoopt.domain.system import ScenarioInputs
from cryoopt.normalization.inputs import normalize_project_inputs


def _document(reference_bytes: bytes) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(reference_bytes))


def _scenario(document: dict[str, Any]) -> ScenarioInputs:
    project = SystemProject.model_validate_json(json.dumps(document))
    return normalize_project_inputs(project).scenarios[0]


def _capacity(document: dict[str, Any]) -> dict[str, Any]:
    return cast(
        dict[str, Any],
        document["scenarios"][0]["system"]["nodes"][1]["capacity"],
    )


def test_absent_reserve_threshold_remains_not_configured(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes)
    document["scenarios"][0]["analysis_settings"].pop("reserve_threshold")

    result = evaluate_thermal_budget(_scenario(document))

    stage = result.balances.stage_balances[0]
    assert stage.reserve_threshold is None
    assert stage.reserve_status is ReserveStatus.NOT_CONFIGURED
    assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
    assert result.diagnostics == ()


def test_missing_capacity_keeps_all_stages_and_disables_system_ranking(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes)
    nodes = document["scenarios"][0]["system"]["nodes"]
    nodes.append(
        {
            "node_id": "stage-50k",
            "name": "Capacity-free test stage",
            "role": "refrigerated_stage",
            "temperature": {"value": 50.0, "unit": "K"},
        }
    )
    scenario = _scenario(document)

    result = evaluate_balances(scenario, evaluate_components(scenario))

    assert tuple(stage.stage_id for stage in result.stage_balances) == (
        "stage-4k",
        "stage-50k",
    )
    assert tuple(stage.bottleneck_rank for stage in result.stage_balances) == (
        None,
        None,
    )
    missing = result.stage_balances[1]
    assert missing.known_heat_in_subtotal_w == 0.0
    assert missing.diagnostic_codes == ("CAPACITY_REQUIRED_MISSING",)
    assert result.system_balance.calculation_status is CalculationStatus.INCOMPLETE
    assert result.system_balance.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert result.system_balance.primary_bottleneck_stage_id is None


def test_capacity_configuration_mismatch_propagates_as_screening(
    reference_bytes: bytes,
) -> None:
    document = _document(reference_bytes)
    _capacity(document)["operating_configuration_id"] = "alternate-config"

    result = evaluate_thermal_budget(_scenario(document))

    assert result.components.diagnostics[0].code == "CAPACITY_SCREENING_ONLY"
    stage = result.balances.stage_balances[0]
    assert stage.applicability_status is ApplicabilityStatus.SCREENING_ONLY
    assert stage.calculation_status is CalculationStatus.COMPLETE
    assert stage.margin_w == pytest.approx(0.001)
    assert stage.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert stage.bottleneck_rank is None
    system = result.balances.system_balance
    assert system.applicability_status is ApplicabilityStatus.SCREENING_ONLY
    assert system.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert system.primary_bottleneck_stage_id is None
    assert tuple(item.code for item in result.diagnostics) == (
        "CAPACITY_SCREENING_ONLY",
    )


@pytest.mark.parametrize(
    ("remove_loads", "expected_feasibility"),
    [
        (False, FeasibilityStatus.INFEASIBLE),
        (True, FeasibilityStatus.INDETERMINATE_ZERO_CAPACITY),
    ],
)
def test_zero_capacity_cases_are_unranked_with_system_status(
    reference_bytes: bytes,
    remove_loads: bool,
    expected_feasibility: FeasibilityStatus,
) -> None:
    document = _document(reference_bytes)
    model = _capacity(document)["record"]["capacity_model"]
    model["capacity"] = {"value": 0.0, "unit": "W"}
    if remove_loads:
        system = document["scenarios"][0]["system"]
        system["thermal_paths"] = []
        system["heat_sources"] = []
        versions = document["model_policy"]["model_versions"]
        versions.pop("SM-CND-001")
        versions.pop("SM-FIX-001")

    result = evaluate_thermal_budget(_scenario(document))

    stage = result.balances.stage_balances[0]
    assert stage.capacity_w == 0.0
    assert stage.feasibility_status is expected_feasibility
    assert stage.bottleneck_rank is None
    system_result = result.balances.system_balance
    assert system_result.calculation_status is CalculationStatus.COMPLETE
    assert system_result.feasibility_status is expected_feasibility
    assert system_result.primary_bottleneck_stage_id is None


def test_invalid_normalized_path_retains_root_cause_and_known_subtotal(
    reference_bytes: bytes,
) -> None:
    scenario = _scenario(_document(reference_bytes))
    path = scenario.system.thermal_paths[0]
    assert isinstance(path, ConductiveSupport)
    invalid_path = replace(path, length_m=0.0)
    invalid_system = replace(scenario.system, thermal_paths=(invalid_path,))
    invalid_scenario = replace(scenario, system=invalid_system)

    result = evaluate_thermal_budget(invalid_scenario)

    invalid = next(
        item for item in result.components.contributions if item.owner_id == "support-1"
    )
    assert invalid.diagnostic_codes == ("CND_GEOMETRY_NONPOSITIVE",)
    stage = result.balances.stage_balances[0]
    assert stage.known_heat_in_subtotal_w == pytest.approx(0.00104)
    assert stage.known_heat_out_subtotal_w == 0.0
    assert stage.gross_heat_in_w is None
    assert stage.signed_balance_w is None
    assert stage.capacity_w == pytest.approx(0.005)
    assert stage.calculation_status is CalculationStatus.INCOMPLETE
    assert stage.bottleneck_rank is None
    system = result.balances.system_balance
    assert system.calculation_status is CalculationStatus.INCOMPLETE
    assert system.feasibility_status is FeasibilityStatus.UNAVAILABLE
    assert tuple(item.code for item in result.diagnostics) == (
        "CND_GEOMETRY_NONPOSITIVE",
    )
