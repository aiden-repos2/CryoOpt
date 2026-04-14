from pathlib import Path

import pytest

from cryoopt.application.compare_project import compare_project_file
from cryoopt.contracts.diff import (
    CableMetricId,
    DiffMetricRow,
    DiffStatus,
    ScenarioDiff,
    StageMetricId,
)
from cryoopt.contracts.project import SystemProject

ROOT = Path(__file__).parents[2]
PROJECT = ROOT / "examples/golden/gld_002/project.json"
BASELINE = "ideal-intercepts"
CANDIDATE = "single-cable"
EXPECTED_LOADS = {
    "stage-100mk": (0.0000234, 0.0000117, -0.0000117, -0.5),
    "stage-4k": (0.0002526, 0.0001263, -0.0001263, -0.5),
    "stage-50k": (0.001224, 0.000612, -0.000612, -0.5),
}
EXPECTED_MARGINS = {
    "stage-100mk": (0.0000066, 0.0000183, 0.0000117, 1.772727272727273),
    "stage-4k": (0.0001474, 0.0002737, 0.0001263, 0.856852103120760),
    "stage-50k": (0.000776, 0.001388, 0.000612, 0.788659793814433),
}


def _document() -> ScenarioDiff:
    outcome = compare_project_file(PROJECT, baseline_scenario_id=BASELINE)
    assert isinstance(outcome, ScenarioDiff)
    return outcome


def _metric(
    document: ScenarioDiff,
    metric_id: StageMetricId | CableMetricId,
    target_id: str,
) -> DiffMetricRow:
    return next(
        row
        for row in document.metrics
        if row.metric_id is metric_id
        and (row.stage_id == target_id or row.cable_id == target_id)
    )


def _assert_row(
    row: DiffMetricRow,
    expected: tuple[float, float, float, float],
) -> None:
    baseline, candidate = row.cells
    assert (baseline.scenario_id, candidate.scenario_id) == (BASELINE, CANDIDATE)
    assert baseline.source_value == pytest.approx(expected[0])
    assert candidate.source_value == pytest.approx(expected[1])
    assert candidate.absolute_delta == pytest.approx(expected[2])
    assert candidate.relative_delta == pytest.approx(expected[3])


def test_gld_002_candidate_changes_only_authored_identity_and_cable_count() -> None:
    project = SystemProject.model_validate_json(PROJECT.read_bytes(), strict=True)
    baseline, candidate = project.scenarios
    baseline_cable = baseline.system.cable_assemblies[0]
    candidate_cable = candidate.system.cable_assemblies[0]

    assert (baseline_cable.count, candidate_cable.count) == (2, 1)
    aligned_system = candidate.system.model_copy(
        update={"cable_assemblies": (candidate_cable.model_copy(update={"count": 2}),)}
    )
    aligned_candidate = candidate.model_copy(
        update={
            "scenario_id": baseline.scenario_id,
            "name": baseline.name,
            "description": baseline.description,
            "system": aligned_system,
        }
    )
    assert aligned_candidate == baseline


def test_gld_002_publishes_reconciled_per_stage_cable_count_deltas() -> None:
    document = _document()

    assert document.status is DiffStatus.INCOMPLETE
    assert tuple(item.scenario_id for item in document.scenario_outcomes) == (
        BASELINE,
        CANDIDATE,
    )
    for stage_id, expected in EXPECTED_LOADS.items():
        for metric_id in (
            StageMetricId.SIGNED_BALANCE,
            StageMetricId.COOLING_REQUIRED,
            StageMetricId.CAPACITY_REQUIRED,
        ):
            _assert_row(
                _metric(document, metric_id, stage_id),
                expected,
            )
        _assert_row(
            _metric(document, StageMetricId.MARGIN, stage_id),
            EXPECTED_MARGINS[stage_id],
        )


def test_gld_002_reconciles_mass_delay_and_intentional_optional_gaps() -> None:
    document = _document()

    _assert_row(
        _metric(document, CableMetricId.MASS, "intercept-cable"),
        (0.018, 0.009, -0.009, -0.5),
    )
    _assert_row(
        _metric(document, CableMetricId.DELAY, "intercept-cable"),
        (0.00000002, 0.00000002, 0.0, 0.0),
    )
    assert len(document.diagnostics) == 8
    assert {item.code for item in document.diagnostics} == {
        "COMPARISON_METRIC_UNAVAILABLE"
    }
    assert all(item.path.startswith("/cable_metrics/") for item in document.diagnostics)
