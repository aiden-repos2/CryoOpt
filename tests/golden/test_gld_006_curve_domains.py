from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

import pytest

from cryoopt.analysis import evaluate_thermal_budget
from cryoopt.application.validate_project import validate_project_file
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
from cryoopt.domain.curves import TabulatedCapacity, TabulatedConductivity
from cryoopt.domain.paths import ConductiveSupport
from cryoopt.normalization.inputs import normalize_project_inputs

FIXTURE_DIR = (
    Path(__file__).resolve().parents[2]
    / "examples"
    / "golden"
    / "gld_006"
)
PROJECT_PATH = FIXTURE_DIR / "project.json"
RTOL = 1.0e-12
ATOL = 1.0e-15


@dataclass(frozen=True, slots=True)
class ExpectedEndpoint:
    scenario_id: str
    stage_id: str
    contribution_id: str
    endpoints: tuple[str, str]
    heat_w: float
    capacity_w: float
    margin_w: float
    utilization: float
    reserve: float
    tolerance_w: float
    capacity_endpoint_index: int


EXPECTED = (
    ExpectedEndpoint(
        "lower-endpoint",
        "stage-lower",
        "lower-support-conduction",
        ("boundary-lower", "stage-lower"),
        0.0003,
        0.001,
        0.0007,
        0.3,
        0.7,
        0.0000000000000003,
        0,
    ),
    ExpectedEndpoint(
        "upper-endpoint",
        "stage-upper",
        "upper-support-conduction",
        ("boundary-upper", "stage-upper"),
        0.0005,
        0.002,
        0.0015,
        0.25,
        0.75,
        0.0000000000000005,
        -1,
    ),
)


def _assert_close(actual: float | None, expected: float) -> None:
    assert actual == pytest.approx(expected, rel=RTOL, abs=ATOL)


def test_gld_006_inclusive_endpoints_pass_the_full_analysis_path() -> None:
    project = SystemProject.model_validate_json(PROJECT_PATH.read_bytes())
    scenarios = normalize_project_inputs(project).scenarios

    assert project.project_id == "gld-006-curve-domains"
    assert tuple(item.scenario_id for item in scenarios) == tuple(
        item.scenario_id for item in EXPECTED
    )
    for scenario, expected in zip(scenarios, EXPECTED, strict=True):
        original = deepcopy(scenario)
        stage_input = next(
            node for node in scenario.system.nodes if node.node_id == expected.stage_id
        )
        support = scenario.system.thermal_paths[0]
        assert isinstance(support, ConductiveSupport)
        capacity = stage_input.capacity
        assert capacity is not None
        assert isinstance(capacity.record.curve, TabulatedCapacity)
        assert isinstance(support.material.curve, TabulatedConductivity)
        capacity_knot = capacity.record.curve.knots[expected.capacity_endpoint_index]
        assert stage_input.temperature_k == capacity_knot.temperature_k
        endpoint_temperatures = sorted(
            node.temperature_k for node in scenario.system.nodes
        )
        assert endpoint_temperatures == [
            support.material.curve.knots[0].temperature_k,
            support.material.curve.knots[-1].temperature_k,
        ]

        result = evaluate_thermal_budget(scenario)

        assert scenario == original
        assert result.diagnostics == ()
        contribution = result.components.contributions[0]
        assert contribution.contribution_id == expected.contribution_id
        assert contribution.endpoint_node_ids == expected.endpoints
        assert contribution.status is ContributionStatus.VALID
        _assert_close(contribution.heat_current_w, expected.heat_w)
        _assert_close(contribution.ledger_entries[0].signed_heat_w, -expected.heat_w)
        _assert_close(contribution.ledger_entries[1].signed_heat_w, expected.heat_w)

        evaluated_capacity = result.components.capacities[0]
        assert evaluated_capacity.stage_id == expected.stage_id
        _assert_close(evaluated_capacity.capacity_w, expected.capacity_w)
        assert (
            evaluated_capacity.applicability_status
            is ApplicabilityStatus.APPLICABLE
        )
        assert evaluated_capacity.evidence_status is EvidenceStatus.NOT_ASSESSED

        stage = result.balances.stage_balances[0]
        assert stage.stage_id == expected.stage_id
        _assert_close(stage.known_heat_in_subtotal_w, expected.heat_w)
        _assert_close(stage.known_heat_out_subtotal_w, 0.0)
        _assert_close(stage.signed_balance_w, expected.heat_w)
        _assert_close(stage.capacity_required_w, expected.heat_w)
        _assert_close(stage.capacity_w, expected.capacity_w)
        _assert_close(stage.margin_w, expected.margin_w)
        _assert_close(stage.utilization, expected.utilization)
        _assert_close(stage.reserve_fraction, expected.reserve)
        assert stage.reserve_status is ReserveStatus.NOT_CONFIGURED
        assert stage.bottleneck_rank == 1
        assert stage.calculation_status is CalculationStatus.COMPLETE
        assert stage.applicability_status is ApplicabilityStatus.APPLICABLE
        assert stage.evidence_status is EvidenceStatus.NOT_ASSESSED
        assert stage.feasibility_status is FeasibilityStatus.FEASIBLE

        system = result.balances.system_balance
        _assert_close(system.boundary_residual_w, 0.0)
        _assert_close(system.conservation_tolerance_w, expected.tolerance_w)
        assert system.primary_bottleneck_stage_id == expected.stage_id
        assert system.calculation_status is CalculationStatus.COMPLETE
        assert system.feasibility_status is FeasibilityStatus.FEASIBLE


@pytest.mark.parametrize(
    ("filename", "expected_path", "message_fragment"),
    [
        (
            "invalid_conductivity_outside.json",
            "/scenarios/0/system",
            "path outside-support is outside its material domain",
        ),
        (
            "invalid_capacity_outside.json",
            "/scenarios/0/system/nodes/1",
            "stage temperature is outside the capacity data domain",
        ),
    ],
)
def test_gld_006_one_step_outside_is_rejected_before_analysis(
    filename: str,
    expected_path: str,
    message_fragment: str,
) -> None:
    report = validate_project_file(FIXTURE_DIR / filename)

    assert report.status is ValidationStatus.INVALID
    assert report.source_project_snapshot is None
    assert report.input_fingerprint is None
    root = next(
        item for item in report.diagnostics if message_fragment in item.message
    )
    assert root.code == "PROJECT_SCHEMA_INVALID"
    assert root.path == expected_path
    assert all(item.code == "PROJECT_SCHEMA_INVALID" for item in report.diagnostics)
