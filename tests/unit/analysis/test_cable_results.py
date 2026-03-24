import json
from dataclasses import replace
from typing import Any

import pytest
from tests.unit._typed_fixture import variant_document

from cryoopt.analysis.cable_paths import evaluate_cable_paths
from cryoopt.analysis.cable_results import build_cable_result, build_cable_results
from cryoopt.analysis.thermal_budget import evaluate_components
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.status import CalculationStatus
from cryoopt.domain.system import ScenarioInputs
from cryoopt.normalization.inputs import normalize_project_inputs


def _scenario(document: bytes | dict[str, Any]) -> ScenarioInputs:
    payload = document if isinstance(document, bytes) else json.dumps(document)
    project = SystemProject.model_validate_json(payload)
    return normalize_project_inputs(project).scenarios[0]


def test_cable_result_preserves_scoped_trade_metrics(reference_bytes: bytes) -> None:
    components = evaluate_components(_scenario(variant_document(reference_bytes)))

    result = build_cable_results(components.cables, components.contributions)[0]

    assert result.cable_id == "cable-1"
    assert result.contribution_ids == ("cable-1-segment-001",)
    assert result.calculation_status is CalculationStatus.COMPLETE
    assert result.trade is not None
    assert result.trade.mass_kg == pytest.approx(0.00016)
    assert result.trade.delay_s == pytest.approx(5.0e-9)
    assert result.trade.attenuation_db == pytest.approx(0.3)
    assert result.trade.input_power_w == pytest.approx(0.001)
    assert result.trade.output_power_w is not None
    assert result.trade.lost_power_w is not None


def test_optional_trade_failures_do_not_invalidate_thermal_result(
    reference_bytes: bytes,
) -> None:
    document = variant_document(reference_bytes)
    construction = document["scenarios"][0]["system"]["cable_assemblies"][0][
        "construction"
    ]
    construction["constituents"][0].pop("density")
    for name in (
        "phase_velocity",
        "attenuation_rate",
        "attenuation_reference_frequency",
        "attenuation_reference_temperature",
        "attenuation_conditions",
    ):
        construction.pop(name)
    components = evaluate_components(_scenario(document))

    result = build_cable_results(components.cables, components.contributions)[0]

    assert result.calculation_status is CalculationStatus.COMPLETE
    assert result.trade is not None
    assert result.trade.mass_kg is None
    assert result.trade.delay_s is None
    assert result.trade.attenuation_db is None
    assert set(result.diagnostic_codes) == {
        "CBL_OPTIONAL_ATTENUATION_UNAVAILABLE",
        "CBL_OPTIONAL_DELAY_UNAVAILABLE",
        "CBL_OPTIONAL_MASS_UNAVAILABLE",
    }


def test_failed_cable_retains_segment_ids_and_root_cause(
    reference_bytes: bytes,
) -> None:
    scenario = _scenario(variant_document(reference_bytes))
    cable = replace(scenario.system.cable_assemblies[0], count=0)
    nodes = {node.node_id: node for node in scenario.system.nodes}
    contributions, evaluated, _ = evaluate_cable_paths(cable, nodes)

    result = build_cable_result(evaluated, contributions)

    assert result.calculation_status is CalculationStatus.INCOMPLETE
    assert result.trade is None
    assert result.contribution_ids == ("cable-1-segment-001",)
    assert result.diagnostic_codes == ("CBL_COUNT_INVALID",)
