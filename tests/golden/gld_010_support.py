"""Independent GLD-010 oracles and fixture adapters."""

from dataclasses import dataclass
from pathlib import Path

import pytest

from cryoopt.analysis import (
    DiffBasis,
    EngineBasis,
    MetricId,
    ScenarioDeltas,
    comparable_from_thermal_budget,
    compare_named_scenarios,
    evaluate_thermal_budget,
)
from cryoopt.analysis.results import ThermalBudgetEvaluation
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.status import ReserveStatus
from cryoopt.domain.system import NormalizedProjectInputs
from cryoopt.normalization.inputs import normalize_project_inputs

PROJECT_PATH = Path(__file__).parents[2] / "examples/golden/gld_010/project.json"
REL_TOLERANCE = 1.0e-12
ABS_TOLERANCE = 1.0e-15
CONTRIBUTION_IDS = ("baseline-parasitic-fixed", "payload-fixed")
RATIO_METRICS = {MetricId.UTILIZATION, MetricId.RESERVE_FRACTION}


@dataclass(frozen=True, slots=True)
class ExpectedStage:
    payload_w: float
    full_load_w: float
    diff_load_w: float
    capacity_w: float
    margin_w: float
    utilization: float
    reserve_fraction: float
    basis: CapacityBasis
    reserve_status: ReserveStatus


EXPECTED_STAGES = {
    "incremental-a-reference": ExpectedStage(
        0.002,
        0.005,
        0.002,
        0.003,
        0.001,
        2.0 / 3.0,
        1.0 / 3.0,
        CapacityBasis.INCREMENTAL_EXTERNAL_LOAD,
        ReserveStatus.MEETS_RESERVE,
    ),
    "incremental-b-payload-plus": ExpectedStage(
        0.0025,
        0.0055,
        0.0025,
        0.003,
        0.0005,
        5.0 / 6.0,
        1.0 / 6.0,
        CapacityBasis.INCREMENTAL_EXTERNAL_LOAD,
        ReserveStatus.MEETS_RESERVE,
    ),
    "total-a-reference": ExpectedStage(
        0.002,
        0.005,
        0.005,
        0.006,
        0.001,
        5.0 / 6.0,
        1.0 / 6.0,
        CapacityBasis.TOTAL_HEAT_LIFT,
        ReserveStatus.MEETS_RESERVE,
    ),
    "total-b-payload-plus": ExpectedStage(
        0.0025,
        0.0055,
        0.0055,
        0.006,
        0.0005,
        11.0 / 12.0,
        1.0 / 12.0,
        CapacityBasis.TOTAL_HEAT_LIFT,
        ReserveStatus.BELOW_RESERVE,
    ),
}

PAIR_DELTAS = {
    CapacityBasis.TOTAL_HEAT_LIFT: {
        MetricId.CAPACITY: (0.0, 0.0),
        MetricId.CAPACITY_REQUIRED: (0.0005, 0.1),
        MetricId.COOLING_REQUIRED: (0.0005, 0.1),
        MetricId.MARGIN: (-0.0005, -0.5),
        MetricId.RESERVE_FRACTION: (-1.0 / 12.0, -0.5),
        MetricId.SIGNED_BALANCE: (0.0005, 0.1),
        MetricId.UTILIZATION: (1.0 / 12.0, 0.1),
    },
    CapacityBasis.INCREMENTAL_EXTERNAL_LOAD: {
        MetricId.CAPACITY: (0.0, 0.0),
        MetricId.CAPACITY_REQUIRED: (0.0005, 0.25),
        MetricId.COOLING_REQUIRED: (0.0005, 0.1),
        MetricId.MARGIN: (-0.0005, -0.5),
        MetricId.RESERVE_FRACTION: (-1.0 / 6.0, -0.5),
        MetricId.SIGNED_BALANCE: (0.0005, 0.1),
        MetricId.UTILIZATION: (1.0 / 6.0, 0.25),
    },
}


def close(value: float) -> object:
    return pytest.approx(value, rel=REL_TOLERANCE, abs=ABS_TOLERANCE)


def evaluate_results() -> tuple[
    NormalizedProjectInputs, dict[str, ThermalBudgetEvaluation]
]:
    project = SystemProject.model_validate_json(PROJECT_PATH.read_bytes())
    inputs = normalize_project_inputs(project)
    return inputs, {
        scenario.scenario_id: evaluate_thermal_budget(scenario)
        for scenario in inputs.scenarios
    }


def compare_scenarios(
    scenario_ids: tuple[str, str],
    results: dict[str, ThermalBudgetEvaluation],
) -> ScenarioDeltas:
    outcomes = tuple(
        comparable_from_thermal_budget(
            scenario_id=scenario_id,
            basis=diff_basis(),
            result=results[scenario_id],
        )
        for scenario_id in scenario_ids
    )
    return compare_named_scenarios(
        outcomes,
        baseline_scenario_id=scenario_ids[0],
    )


def diff_basis() -> DiffBasis:
    return DiffBasis(
        project_id="gld-010-capacity-basis",
        source_checksum=f"sha256:{'a' * 64}",
        project_fingerprint=f"sha256:{'b' * 64}",
        fingerprint_policy="sha256-f64-project-v1",
        engine=EngineBasis(package_version="0.1.0.dev0", build_id="gld-010"),
        model_versions=(
            ("SM-BAL-001", "1.0.0"),
            ("SM-CAP-001", "1.0.0"),
            ("SM-FIX-001", "1.0.0"),
            ("SM-NET-001", "1.0.0"),
        ),
        catalog_manifests=(),
        numerical_policy_id="NUM-001",
        numerical_policy_version=1,
        physical_constants_version="0.1.0-draft.1",
    )
