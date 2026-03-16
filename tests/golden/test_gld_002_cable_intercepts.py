from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

import pytest

from cryoopt.analysis import evaluate_thermal_budget
from cryoopt.analysis.results import ThermalBudgetEvaluation
from cryoopt.contracts.capacity import CapacityBasis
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

PROJECT_PATH = (
    Path(__file__).resolve().parents[2]
    / "examples"
    / "golden"
    / "gld_002"
    / "project.json"
)
RTOL = 1.0e-12
ATOL = 1.0e-15


@dataclass(frozen=True, slots=True)
class ExpectedStage:
    heat_in_w: float
    heat_out_w: float
    signed_w: float
    capacity_w: float
    margin_w: float
    utilization: float
    reserve: float
    rank: int
    contribution_ids: tuple[str, ...]


EXPECTED_STAGES = {
    "stage-100mk": ExpectedStage(
        0.0000234,
        0.0,
        0.0000234,
        0.00003,
        0.0000066,
        0.78,
        0.22,
        1,
        ("intercept-cable-segment-003",),
    ),
    "stage-4k": ExpectedStage(
        0.000276,
        0.0000234,
        0.0002526,
        0.0004,
        0.0001474,
        0.6315,
        0.3685,
        2,
        ("intercept-cable-segment-002", "intercept-cable-segment-003"),
    ),
    "stage-50k": ExpectedStage(
        0.0015,
        0.000276,
        0.001224,
        0.002,
        0.000776,
        0.612,
        0.388,
        3,
        ("intercept-cable-segment-001", "intercept-cable-segment-002"),
    ),
}


def _scenario() -> ScenarioInputs:
    project = SystemProject.model_validate_json(PROJECT_PATH.read_bytes())
    assert project.project_id == "gld-002-cable-intercepts"
    return normalize_project_inputs(project).scenarios[0]


def _evaluation() -> ThermalBudgetEvaluation:
    return evaluate_thermal_budget(_scenario())


def _assert_close(actual: float | None, expected: float) -> None:
    assert actual == pytest.approx(expected, rel=RTOL, abs=ATOL)


def test_gld_002_uses_the_declared_ideal_intercept_topology() -> None:
    scenario = _scenario()
    temperatures = {node.node_id: node.temperature_k for node in scenario.system.nodes}
    cable = scenario.system.cable_assemblies[0]

    assert scenario.scenario_id == "ideal-intercepts"
    assert temperatures == {
        "ambient": 300.0,
        "stage-100mk": 0.1,
        "stage-4k": 4.0,
        "stage-50k": 50.0,
    }
    assert cable.cable_id == "intercept-cable"
    assert cable.count == 2
    assert tuple(anchor.node_id for anchor in cable.anchors) == (
        "ambient",
        "stage-50k",
        "stage-4k",
        "stage-100mk",
    )
    assert tuple(anchor.path_position_m for anchor in cable.anchors) == (
        0.0,
        1.0,
        2.0,
        3.0,
    )
    assert tuple(item.constituent_id for item in cable.construction.constituents) == (
        "core",
        "shield",
    )


def test_gld_002_segment_results_and_signed_ledgers_match_the_oracle() -> None:
    result = _evaluation()
    expected = (
        (
            "intercept-cable-segment-001",
            ("ambient", "stage-50k"),
            0.0015,
            (-0.0015, 0.0015),
        ),
        (
            "intercept-cable-segment-002",
            ("stage-50k", "stage-4k"),
            0.000276,
            (-0.000276, 0.000276),
        ),
        (
            "intercept-cable-segment-003",
            ("stage-4k", "stage-100mk"),
            0.0000234,
            (-0.0000234, 0.0000234),
        ),
    )

    assert len(result.components.contributions) == len(expected)
    for contribution, oracle in zip(
        result.components.contributions, expected, strict=True
    ):
        contribution_id, endpoints, heat_w, ledger_w = oracle
        assert contribution.contribution_id == contribution_id
        assert contribution.endpoint_node_ids == endpoints
        assert contribution.status is ContributionStatus.VALID
        assert contribution.applicability_status is ApplicabilityStatus.APPLICABLE
        assert contribution.evidence_status is EvidenceStatus.NOT_ASSESSED
        _assert_close(contribution.heat_current_w, heat_w)
        assert (
            tuple(entry.node_id for entry in contribution.ledger_entries) == endpoints
        )
        for entry, expected_w in zip(
            contribution.ledger_entries, ledger_w, strict=True
        ):
            _assert_close(entry.signed_heat_w, expected_w)
        assert contribution.diagnostic_codes == ()


def test_gld_002_cable_component_totals_match_independent_values() -> None:
    evaluated = _evaluation().components.cables[0]
    cable = evaluated.result

    assert cable is not None
    assert cable.cable_id == "intercept-cable"
    assert tuple(
        (segment.segment_index, segment.warm_node_id, segment.cold_node_id)
        for segment in cable.segments
    ) == (
        (1, "ambient", "stage-50k"),
        (2, "stage-50k", "stage-4k"),
        (3, "stage-4k", "stage-100mk"),
    )
    for segment, heat_w in zip(
        cable.segments, (0.0015, 0.000276, 0.0000234), strict=True
    ):
        _assert_close(segment.length_m, 1.0)
        _assert_close(segment.heat_current_w, heat_w)
    _assert_close(cable.mass_kg, 0.018)
    _assert_close(cable.delay_s, 0.00000002)
    assert cable.attenuation_db is None
    assert cable.rf_power is None
    assert cable.diagnostic_codes == ()


def test_gld_002_stage_balances_capacity_and_ranking_match_the_oracle() -> None:
    result = _evaluation()
    stages = result.balances.stage_balances

    assert tuple(stage.stage_id for stage in stages) == tuple(EXPECTED_STAGES)
    assert tuple(item.stage_id for item in result.components.capacities) == tuple(
        EXPECTED_STAGES
    )
    for stage in stages:
        expected = EXPECTED_STAGES[stage.stage_id]
        _assert_close(stage.known_heat_in_subtotal_w, expected.heat_in_w)
        _assert_close(stage.known_heat_out_subtotal_w, expected.heat_out_w)
        _assert_close(stage.gross_heat_in_w, expected.heat_in_w)
        _assert_close(stage.gross_heat_out_w, expected.heat_out_w)
        _assert_close(stage.signed_balance_w, expected.signed_w)
        _assert_close(stage.cooling_required_w, expected.signed_w)
        _assert_close(stage.heating_required_w, 0.0)
        _assert_close(stage.capacity_balance_w, expected.signed_w)
        _assert_close(stage.capacity_required_w, expected.signed_w)
        _assert_close(stage.capacity_w, expected.capacity_w)
        _assert_close(stage.margin_w, expected.margin_w)
        _assert_close(stage.utilization, expected.utilization)
        _assert_close(stage.reserve_fraction, expected.reserve)
        assert stage.capacity_basis is CapacityBasis.TOTAL_HEAT_LIFT
        assert stage.reserve_threshold is None
        assert stage.reserve_status is ReserveStatus.NOT_CONFIGURED
        assert stage.bottleneck_rank == expected.rank
        assert stage.contribution_ids == expected.contribution_ids
        assert stage.calculation_status is CalculationStatus.COMPLETE
        assert stage.applicability_status is ApplicabilityStatus.APPLICABLE
        assert stage.evidence_status is EvidenceStatus.NOT_ASSESSED
        assert stage.feasibility_status is FeasibilityStatus.FEASIBLE
        assert stage.diagnostic_codes == ()


def test_gld_002_system_conserves_and_evaluation_is_deterministic() -> None:
    scenario = _scenario()
    original = deepcopy(scenario)

    first = evaluate_thermal_budget(scenario)
    second = evaluate_thermal_budget(scenario)

    system = first.balances.system_balance
    assert system.stage_ids == tuple(EXPECTED_STAGES)
    assert system.primary_bottleneck_stage_id == "stage-100mk"
    _assert_close(system.boundary_residual_w, 0.0)
    _assert_close(system.conservation_tolerance_w, 0.0000000000000015)
    assert system.calculation_status is CalculationStatus.COMPLETE
    assert system.applicability_status is ApplicabilityStatus.APPLICABLE
    assert system.evidence_status is EvidenceStatus.NOT_ASSESSED
    assert system.feasibility_status is FeasibilityStatus.FEASIBLE
    assert system.diagnostic_codes == ()
    assert first.diagnostics == ()
    assert scenario == original
    assert first == second
