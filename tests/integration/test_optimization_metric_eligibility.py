"""Optimizer metrics and eligibility come from shared forward-run results."""

import json
from pathlib import Path
from typing import Any, Literal

import pytest
from tests.integration._optimization_support import (
    authored_document,
    authored_problem,
    cable_document,
    generated_problem,
    project,
    ref,
)
from tests.unit._typed_fixture import variant_document

from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.optimization_problem import (
    MetricId,
    MetricTarget,
    OptimizationObjective,
)

ROOT = Path(__file__).resolve().parents[2]


def _objective(
    metric_id: MetricId,
    *,
    target_id: str | None = None,
    direction: Literal["min", "max"] = "min",
) -> OptimizationObjective:
    return OptimizationObjective(
        metric=MetricTarget(
            metric_id=metric_id,
            case_id="nominal",
            target_id=target_id,
        ),
        direction=direction,
    )


def _generated_study(
    document: dict[str, Any],
    objectives: tuple[OptimizationObjective, ...],
) -> OptimizationStudy:
    source = project(document)
    problem = generated_problem(source).model_copy(update={"objectives": objectives})
    return run_optimization(problem, {ref(source).project_fingerprint: source})


def _authored_study(
    document: dict[str, Any],
    objectives: tuple[OptimizationObjective, ...],
) -> OptimizationStudy:
    source = project(document)
    problem = authored_problem((source,)).model_copy(update={"objectives": objectives})
    return run_optimization(problem, {ref(source).project_fingerprint: source})


def _quantity(value: float, unit: str) -> dict[str, float | str]:
    return {"value": value, "unit": unit}


def _circulation_document(
    *, screening_only: bool = False, required: bool = False
) -> dict[str, Any]:
    document = cable_document()
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-CIR-001"] = "1.0.0"
    scenario = document["scenarios"][0]
    if required:
        scenario["operating_case"]["required_study_constraints"] = ["circulation"]
    domain = {
        "minimum": _quantity(0.09, "K"),
        "maximum": _quantity(0.11, "K"),
    }
    request = {
        "mxc_stage_id": "stage-100mk",
        "model_kind": "full_95_11",
        "inlet_temperature": _quantity(0.01, "K"),
        "heat_load_source": "selected_stage_total",
        "heat_load_basis": "total_heat",
        "study_domain": domain,
        "available_flow_limit": _quantity(1.0, "mol/s"),
    }
    if not screening_only:
        request.update(
            model_applicability_domain=domain,
            applicability_source_note="Synthetic analytical fixture.",
        )
    scenario["study"] = {"circulation": request}
    return document


def test_capacity_required_reads_incremental_accounting_field() -> None:
    document = json.loads((ROOT / "examples/golden/gld_010/project.json").read_text())
    document["schema_version"] = 2
    scenario = next(
        item
        for item in document["scenarios"]
        if item["scenario_id"] == "incremental-a-reference"
    )
    scenario["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "capacity-basis",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    document["scenarios"] = [scenario]

    study = _authored_study(
        document,
        (_objective("stage_capacity_required_w", target_id="stage-4k"),),
    )

    candidate = study.result.candidates[0]
    stage = study.runs[0].stage_balances[0]
    assert candidate.outcome == "feasible"
    assert candidate.objectives[0].value == pytest.approx(0.002)
    assert stage.capacity_required_w == candidate.objectives[0].value
    assert stage.cooling_required_w == pytest.approx(0.005)


def test_smallest_margin_uses_only_declared_required_stages() -> None:
    study = _generated_study(
        cable_document(),
        (_objective("smallest_stage_margin_w", direction="max"),),
    )

    candidate = study.result.candidates[0]
    run = study.runs[0]
    case = run.study_results.operating_case
    assert case is not None
    assert candidate.objectives[0].value == pytest.approx(0.000776)
    assert candidate.objectives[0].value == case.smallest_stage_margin_w
    margins = []
    for stage in run.stage_balances:
        assert stage.margin_w is not None
        margins.append(stage.margin_w)
    assert min(margins) == pytest.approx(6.6e-6)


def test_cable_electrical_metrics_match_forward_trade(reference_bytes: bytes) -> None:
    document = variant_document(reference_bytes)
    document["schema_version"] = 2
    document["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "cable-trade",
        "kind": "nominal",
        "required_for_design": True,
        "required_channels": [
            {
                "channel_kind": "readout",
                "count": 2,
                "cable_assembly_ids": ["cable-1"],
            }
        ],
    }
    study = _generated_study(
        document,
        (
            _objective("cable_delay_s", target_id="cable-1"),
            _objective("cable_attenuation_db", target_id="cable-1"),
        ),
    )

    candidate = study.result.candidates[0]
    trade = study.runs[0].cable_results[0].trade
    assert trade is not None
    assert study.result.pareto_candidate_ids == (candidate.candidate_id,)
    assert [item.value for item in candidate.objectives] == pytest.approx([5e-9, 0.3])
    assert candidate.objectives[0].value == trade.delay_s
    assert candidate.objectives[1].value == trade.attenuation_db
    assert trade.attenuation_basis == "reference_condition_estimate"


def test_circulation_metric_and_screening_only_eligibility() -> None:
    applicable = _generated_study(
        _circulation_document(),
        (_objective("required_circulation_mol_s"),),
    )
    applicable_flow = applicable.runs[0].study_results.circulation
    assert applicable_flow is not None
    assert applicable_flow.applicability == "applicable"
    assert applicable.result.candidates[0].objectives[0].value == pytest.approx(
        2.466013278533038e-5
    )
    assert applicable.result.candidates[0].objectives[0].value == (
        applicable_flow.required_flow_mol_s
    )

    optional = _generated_study(
        _circulation_document(screening_only=True),
        (_objective("stage_cooling_required_w", target_id="stage-50k"),),
    )
    optional_flow = optional.runs[0].study_results.circulation
    assert optional_flow is not None
    assert optional_flow.applicability == "screening_only"
    assert optional.result.candidates[0].outcome == "feasible"
    assert optional.result.selected_candidate_id == "candidate-0001"

    selected = _generated_study(
        _circulation_document(screening_only=True),
        (_objective("required_circulation_mol_s"),),
    )
    selected_candidate = selected.result.candidates[0]
    assert selected_candidate.outcome == "unknown"
    assert selected_candidate.objectives[0].missing_reason == (
        "circulation result is not applicable"
    )
    assert selected.result.selected_candidate_id is None

    required = _generated_study(
        _circulation_document(screening_only=True, required=True),
        (_objective("stage_cooling_required_w", target_id="stage-50k"),),
    )
    required_case = required.runs[0].study_results.operating_case
    assert required_case is not None
    assert required_case.study_constraints_met["circulation"] is None
    assert required_case.overall_requirements_met is None
    assert required.result.candidates[0].outcome == "unknown"
    assert required.result.selected_candidate_id is None


def test_screening_only_required_stage_cannot_win() -> None:
    document = cable_document()
    stage_input = next(
        item
        for item in document["scenarios"][0]["system"]["nodes"]
        if item["node_id"] == "stage-50k"
    )
    stage_input["capacity"]["operating_configuration_id"] = "unsupported-config"

    study = _generated_study(
        document,
        (_objective("stage_cooling_required_w", target_id="stage-50k"),),
    )

    stage = next(
        item for item in study.runs[0].stage_balances if item.stage_id == "stage-50k"
    )
    case = study.runs[0].study_results.operating_case
    assert case is not None
    assert stage.calculation_status == "complete"
    assert stage.applicability_status == "screening_only"
    assert stage.margin_w == pytest.approx(0.000776)
    assert case.overall_requirements_met is None
    assert study.result.candidates[0].outcome == "unknown"
    assert study.result.selected_candidate_id is None


def test_device_metrics_match_forward_device_result() -> None:
    document = authored_document()
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-QUB-001"] = "1.0.0"
    measured = {
        "kind": "measured",
        "temperature": _quantity(20.0, "mK"),
        "source_note": "Synthetic analytical thermometer.",
    }
    document["scenarios"][0]["study"] = {
        "device": {
            "qubit": {
                "stage_id": "stage-4k",
                "frequency": _quantity(5.0, "GHz"),
                "temperature": measured,
            },
            "readout": {
                "stage_id": "stage-4k",
                "frequency": _quantity(5.0, "GHz"),
                "temperature": {
                    **measured,
                    "temperature": _quantity(40.0, "mK"),
                },
            },
        }
    }
    study = _authored_study(
        document,
        (
            _objective("excited_population"),
            _objective("readout_occupation"),
        ),
    )

    candidate = study.result.candidates[0]
    device = study.runs[0].study_results.device
    assert device is not None
    assert study.result.pareto_candidate_ids == (candidate.candidate_id,)
    assert candidate.objectives[0].value == pytest.approx(6.155812261735622e-6)
    assert candidate.objectives[1].value == pytest.approx(0.002487269739867197)
    assert candidate.objectives[0].value == device.excited_population
    assert candidate.objectives[1].value == device.readout_occupation
