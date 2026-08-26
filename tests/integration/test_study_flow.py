"""Synthetic low-temperature circulation studies survive the shared v2 run path."""

import json
from typing import Any

import pytest

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.study_operating_case import evaluate_operating_case
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.study_results import PackageOutcome
from cryoopt.io.run_integrity import identities_match
from cryoopt.io.run_json import analysis_run_json, load_analysis_run
from cryoopt.visualization.run_views import run_views


def _quantity(value: float, unit: str) -> dict[str, float | str]:
    return {"value": value, "unit": unit}


def _domain(lower_mk: float, upper_mk: float) -> dict[str, object]:
    return {
        "minimum": _quantity(lower_mk, "mK"),
        "maximum": _quantity(upper_mk, "mK"),
    }


def _project(reference_bytes: bytes) -> dict[str, Any]:
    project: dict[str, Any] = json.loads(reference_bytes)
    project["schema_version"] = 2
    project["metadata"]["description"] = (
        "Synthetic 20 mK fixture; capacity and heat are chosen for arithmetic tests."
    )
    project["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    versions = project["model_policy"]["model_versions"]
    del versions["SM-CND-001"]
    versions.update(
        {"SM-QUB-001": "1.0.0", "SM-CIR-001": "1.0.0", "SM-ENV-001": "1.0.0"}
    )
    scenario = project["scenarios"][0]
    scenario["name"] = "Synthetic low-temperature operation"
    scenario["description"] = "A fixed 36.9 microwatt load at an assumed 20 mK stage."
    system = scenario["system"]
    system["thermal_paths"] = []
    stage = system["nodes"][1]
    stage["node_id"] = "mxc"
    stage["name"] = "Synthetic mixing-chamber stage"
    stage["temperature"] = _quantity(20.0, "mK")
    capacity = stage["capacity"]["record"]
    capacity["record_id"] = "synthetic-mxc-capacity"
    capacity["origin_note"] = "Synthetic 100 microwatt rating, not manufacturer data."
    capacity["source_conditions"] = ["single fixture stage at 20 mK"]
    capacity["capacity_model"]["capacity"] = _quantity(100.0, "uW")
    capacity["capacity_model"]["temperature_domain"] = _domain(10.0, 50.0)
    source = system["heat_sources"][0]
    source["receiving_stage_id"] = "mxc"
    source["power"] = _quantity(36.9, "uW")
    source["source_note"] = "Synthetic frozen payload load for equation checks."
    scenario["study"] = {
        "device": {
            "qubit": {
                "stage_id": "mxc",
                "frequency": _quantity(2.862, "GHz"),
                "temperature": {
                    "kind": "offset_floor",
                    "offset": _quantity(5.0, "mK"),
                    "floor": _quantity(0.0, "mK"),
                },
                "max_excited_population": 0.005,
            }
        },
        "circulation": {
            "mxc_stage_id": "mxc",
            "model_kind": "full_95_11",
            "inlet_temperature": _quantity(10.0, "mK"),
            "heat_load_source": "selected_stage_total",
            "heat_load_basis": "total_heat",
            "study_domain": _domain(10.0, 50.0),
            "model_applicability_domain": _domain(10.0, 50.0),
            "applicability_source_note": (
                "Synthetic declared domain for this analytical fixture only."
            ),
            "reference_flow": _quantity(1.0, "mmol/s"),
            "available_flow_limit": _quantity(1.0, "mmol/s"),
        },
        "envelope": {
            "study_domain": _domain(10.0, 50.0),
            "enabled_constraints": ["circulation", "qubit_population"],
        },
    }
    return project


def _run_and_reopen(project: dict[str, Any]) -> AnalysisRunV2:
    run = analyze_project_bytes(json.dumps(project).encode())
    assert isinstance(run, AnalysisRunV2)
    assert identities_match(run)
    reopened = load_analysis_run(analysis_run_json(run))
    assert isinstance(reopened, AnalysisRunV2)
    assert reopened.study_results == run.study_results
    assert identities_match(reopened)
    return reopened


def test_bounded_flow_and_qubit_limits_survive_reopening(
    reference_bytes: bytes,
) -> None:
    run = _run_and_reopen(_project(reference_bytes))
    flow = run.study_results.circulation
    envelope = run.study_results.envelope

    assert flow is not None and envelope is not None
    assert flow.outcome.state == "available"
    assert flow.applicability == "applicable"
    assert flow.heat_load_w == pytest.approx(36.9e-6)
    assert flow.required_flow_mol_s == pytest.approx(0.001)
    assert flow.reference_crossing_k == pytest.approx(0.020)
    assert flow.flow_limit_met is True
    assert envelope.feasibility_status == "feasible"
    assert envelope.applicability == "applicable"
    assert envelope.feasible_lower_k == pytest.approx(0.020)
    assert envelope.feasible_upper_k == pytest.approx(0.02095, abs=0.00002)
    assert envelope.binding_constraint_ids == ("circulation", "qubit_population")
    device = run.study_results.device
    assert device is not None
    view = next(item for item in run_views(run) if item.view_id == "study-device")
    cells = {cell.source.path: cell for row in view.rows for cell in row.cells}
    for name in (
        "qubit_frequency_hz",
        "readout_frequency_hz",
        "max_excited_population",
        "max_readout_occupation",
    ):
        assert cells[f"/study_results/device/{name}"].raw_value == getattr(device, name)


def test_missing_applicability_remains_screening_only_after_reopening(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    project["scenarios"][0]["operating_case"] = {
        "case_id": "flow-case",
        "workload_id": "synthetic-load",
        "kind": "nominal",
        "required_for_design": True,
        "required_study_constraints": ["circulation"],
    }
    flow_request = project["scenarios"][0]["study"]["circulation"]
    del flow_request["model_applicability_domain"]
    del flow_request["applicability_source_note"]
    run = _run_and_reopen(project)
    flow = run.study_results.circulation
    envelope = run.study_results.envelope

    assert flow is not None and envelope is not None
    assert flow.outcome.state == "available"
    assert flow.applicability == "screening_only"
    assert envelope.feasibility_status == "feasible"
    assert envelope.applicability == "screening_only"
    case = run.study_results.operating_case
    assert case is not None
    assert case.study_constraints_met["circulation"] is None
    assert case.overall_requirements_met is None
    views = {item.view_id: item for item in run_views(run)}
    circulation = views["study-circulation"]
    envelope_view = views["study-envelope"]
    flow_cells = {
        cell.source.path: cell for row in circulation.rows for cell in row.cells
    }
    envelope_cells = {
        cell.source.path: cell for row in envelope_view.rows for cell in row.cells
    }
    assert flow_cells["/study_results/circulation/applicability"].raw_value == (
        "screening_only"
    )
    assert envelope_cells["/study_results/envelope/applicability"].raw_value == (
        "screening_only"
    )
    assert (
        envelope_cells["/study_results/envelope/upper_branch_unbounded"].raw_value
        == envelope.upper_branch_unbounded
    )


@pytest.mark.parametrize("measured_mk, expected", ((20.0, True), (30.0, False)))
def test_measured_device_check_does_not_certify_a_stage_interval(
    reference_bytes: bytes, measured_mk: float, expected: bool
) -> None:
    project = _project(reference_bytes)
    qubit = project["scenarios"][0]["study"]["device"]["qubit"]
    qubit["temperature"] = {
        "kind": "measured",
        "temperature": _quantity(measured_mk, "mK"),
        "source_note": "Synthetic separate device thermometer",
    }
    run = _run_and_reopen(project)
    envelope = run.study_results.envelope
    assert envelope is not None
    assert envelope.feasibility_status == "unavailable"
    assert envelope.feasible_lower_k is None
    check = next(
        item
        for item in envelope.constraints
        if item.constraint_id == "qubit_population"
    )
    assert check.limit_met_at_operating_point is expected


def test_model_domain_outside_study_is_reported_not_extrapolated(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    project["scenarios"][0]["study"]["circulation"]["model_applicability_domain"] = (
        _domain(60.0, 80.0)
    )
    run = _run_and_reopen(project)
    flow = run.study_results.circulation
    envelope = run.study_results.envelope

    assert flow is not None and envelope is not None
    assert flow.outcome.state == "out_of_domain"
    assert flow.applicability == "out_of_domain"
    assert flow.required_flow_mol_s is None
    assert envelope.feasibility_status == "out_of_domain"
    assert envelope.feasible_lower_k is envelope.feasible_upper_k is None


def test_reference_crossing_outside_model_domain_keeps_primary_case_result(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    scenario = project["scenarios"][0]
    flow_request = scenario["study"]["circulation"]
    flow_request["model_applicability_domain"] = _domain(10.0, 25.0)
    flow_request["reference_flow"] = _quantity(0.5, "mmol/s")
    scenario["operating_case"] = {
        "case_id": "flow-case",
        "workload_id": "synthetic-load",
        "kind": "nominal",
        "required_for_design": True,
        "required_study_constraints": ["circulation"],
    }
    run = _run_and_reopen(project)
    flow = run.study_results.circulation
    case = run.study_results.operating_case

    assert flow is not None and case is not None
    assert flow.outcome.state == "available"
    assert flow.required_flow_mol_s == pytest.approx(0.001)
    assert flow.flow_limit_met is True
    assert flow.reference_crossing_status == "out_of_domain"
    assert flow.reference_crossing_k is None
    assert case.study_constraints_met["circulation"] is True
    assert case.overall_requirements_met is True


def test_operating_case_ignores_a_stale_flow_flag_when_primary_result_fails(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    project["scenarios"][0]["operating_case"] = {
        "case_id": "flow-case",
        "workload_id": "synthetic-load",
        "kind": "nominal",
        "required_for_design": True,
        "required_study_constraints": ["circulation"],
    }
    run = _run_and_reopen(project)
    flow = run.study_results.circulation
    assert flow is not None and flow.flow_limit_met is True
    rejected_flow = flow.model_copy(
        update={"outcome": PackageOutcome(state="out_of_domain")}
    )
    studies = run.study_results.model_copy(update={"circulation": rejected_flow})
    case = evaluate_operating_case(
        run.input.calculation_scenario_snapshot, run.stage_balances, studies
    )

    assert case is not None
    assert case.study_constraints_met["circulation"] is None
    assert case.overall_requirements_met is None


def test_zero_physical_heat_is_zero_flow_not_missing_input(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    project["scenarios"][0]["system"]["heat_sources"][0]["power"] = _quantity(0.0, "W")
    run = _run_and_reopen(project)
    flow = run.study_results.circulation
    envelope = run.study_results.envelope

    assert flow is not None and envelope is not None
    assert flow.heat_load_w == 0.0
    assert flow.required_flow_mol_s == 0.0
    assert flow.reference_crossing_k is None
    assert flow.reference_crossing_status == "zero_load"
    assert flow.flow_limit_met is True
    assert envelope.feasibility_status == "feasible"


def test_reference_flow_is_never_inferred_as_available_capacity(
    reference_bytes: bytes,
) -> None:
    project = _project(reference_bytes)
    del project["scenarios"][0]["study"]["circulation"]["available_flow_limit"]
    run = _run_and_reopen(project)
    flow = run.study_results.circulation
    envelope = run.study_results.envelope

    assert flow is not None and envelope is not None
    assert flow.reference_flow_mol_s == pytest.approx(0.001)
    assert flow.reference_crossing_k == pytest.approx(0.020)
    assert flow.reference_crossing_status == "available"
    assert flow.available_flow_limit_mol_s is None
    assert flow.flow_limit_met is None
    assert envelope.feasibility_status == "unavailable"
    assert envelope.constraints[0].outcome.state == "unavailable"
