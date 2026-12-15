"""Authored preflight compares only selected workload and study meanings."""

from copy import deepcopy
from typing import Any

from tests.integration._optimization_support import (
    authored_document,
    authored_problem,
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


def _quantity(value: float, unit: str) -> dict[str, float | str]:
    return {"value": value, "unit": unit}


def _objective(metric_id: MetricId) -> OptimizationObjective:
    return OptimizationObjective(
        metric=MetricTarget(metric_id=metric_id, case_id="nominal"),
        direction="min",
    )


def _run_pair(
    first_document: dict[str, Any],
    second_document: dict[str, Any],
    *,
    objective: OptimizationObjective | None = None,
) -> OptimizationStudy:
    first = project(first_document)
    second = project(second_document)
    problem = authored_problem((first, second))
    if objective is not None:
        problem = problem.model_copy(update={"objectives": (objective,)})
    projects = {
        ref(first).project_fingerprint: first,
        ref(second).project_fingerprint: second,
    }
    return run_optimization(problem, projects)


def _device_document(
    project_id: str, qubit_mk: float, readout_mk: float
) -> dict[str, Any]:
    document = authored_document()
    document["project_id"] = project_id
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-QUB-001"] = "1.0.0"
    document["scenarios"][0]["study"] = {
        "device": {
            "qubit": {
                "stage_id": "stage-4k",
                "frequency": _quantity(5.0, "GHz"),
                "temperature": {
                    "kind": "measured",
                    "temperature": _quantity(qubit_mk, "mK"),
                    "source_note": "Synthetic analytical thermometer.",
                },
            },
            "readout": {
                "stage_id": "stage-4k",
                "frequency": _quantity(5.0, "GHz"),
                "temperature": {
                    "kind": "measured",
                    "temperature": _quantity(readout_mk, "mK"),
                    "source_note": "Synthetic analytical thermometer.",
                },
            },
        }
    }
    return document


def _circulation_document(project_id: str, inlet_k: float) -> dict[str, Any]:
    document = authored_document()
    document["project_id"] = project_id
    document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    document["model_policy"]["model_versions"]["SM-CIR-001"] = "1.0.0"
    domain = {
        "minimum": _quantity(3.5, "K"),
        "maximum": _quantity(4.5, "K"),
    }
    document["scenarios"][0]["study"] = {
        "circulation": {
            "mxc_stage_id": "stage-4k",
            "model_kind": "full_95_11",
            "inlet_temperature": _quantity(inlet_k, "K"),
            "heat_load_source": "selected_stage_total",
            "heat_load_basis": "total_heat",
            "study_domain": domain,
            "model_applicability_domain": domain,
            "applicability_source_note": "Synthetic analytical fixture.",
            "available_flow_limit": _quantity(1.0, "mol/s"),
        }
    }
    return document


def _capacity_for_configuration(
    document: dict[str, Any], configuration_id: str
) -> dict[str, Any]:
    scenario = document["scenarios"][0]
    scenario["operating_configuration_id"] = configuration_id
    capacity: dict[str, Any] = scenario["system"]["nodes"][1]["capacity"]
    capacity["operating_configuration_id"] = configuration_id
    capacity["record"]["baseline_configuration_id"] = configuration_id
    return capacity


def test_optional_device_branch_matters_only_when_selected() -> None:
    first = _device_document("readout-40mk", 20.0, 40.0)
    second = _device_document("readout-50mk", 20.0, 50.0)

    stage_only = _run_pair(first, second)

    assert [item.outcome for item in stage_only.result.candidates] == [
        "feasible",
        "feasible",
    ]
    assert len(stage_only.runs) == 2

    qubit_selected = _run_pair(
        first,
        second,
        objective=_objective("excited_population"),
    )

    assert [item.outcome for item in qubit_selected.result.candidates] == [
        "feasible",
        "feasible",
    ]
    assert len(qubit_selected.runs) == 2

    readout_selected = _run_pair(
        first,
        second,
        objective=_objective("readout_occupation"),
    )

    assert [item.outcome for item in readout_selected.result.candidates] == [
        "feasible",
        "incomparable",
    ]
    assert readout_selected.result.candidates[1].reason == (
        "device study limits or mapping differ"
    )


def test_optional_circulation_assumptions_matter_only_when_selected() -> None:
    first = _circulation_document("flow-1k", 1.0)
    second = _circulation_document("flow-2k", 2.0)

    stage_only = _run_pair(first, second)

    assert [item.outcome for item in stage_only.result.candidates] == [
        "feasible",
        "feasible",
    ]
    assert len(stage_only.runs) == 2

    selected = _run_pair(
        first,
        second,
        objective=_objective("required_circulation_mol_s"),
    )

    assert [item.outcome for item in selected.result.candidates] == [
        "feasible",
        "incomparable",
    ]
    assert selected.result.candidates[1].reason == (
        "circulation load or model assumptions differ"
    )


def test_documented_configuration_specific_capacities_can_compete() -> None:
    first = authored_document()
    first["project_id"] = "configuration-a"
    _capacity_for_configuration(first, "configuration-a")

    second = deepcopy(first)
    second["project_id"] = "configuration-b"
    second_capacity = _capacity_for_configuration(second, "configuration-b")
    second_capacity["record"]["record_id"] = "configuration-b-capacity"
    second_capacity["record"]["capacity_model"]["capacity"]["value"] = 0.006

    study = _run_pair(first, second)

    assert [item.outcome for item in study.result.candidates] == [
        "feasible",
        "feasible",
    ]
    assert [item.objectives[0].value for item in study.result.candidates] == [
        0.001,
        0.002,
    ]
    assert study.result.selected_candidate_id == "candidate-0002"
    assert len(study.runs) == 2


def test_different_capacity_bases_cannot_compete() -> None:
    first = authored_document()
    first["project_id"] = "total-lift-design"
    _capacity_for_configuration(first, "total-lift-config")

    second = deepcopy(first)
    second["project_id"] = "incremental-design"
    second_capacity = _capacity_for_configuration(second, "incremental-config")
    second_capacity["record"]["record_id"] = "incremental-capacity"
    second_capacity["record"]["capacity_basis"] = "incremental_external_load"
    second_capacity["record"]["held_constant_conditions"] = [
        "support load included in source baseline"
    ]
    second_capacity["contribution_accounting"] = {
        "support-1": "included_in_source_baseline",
        "payload-fixed-1": "incremental_external",
    }

    study = _run_pair(first, second)

    assert [item.outcome for item in study.result.candidates] == [
        "incomparable",
        "incomparable",
    ]
    assert all(
        item.reason == "candidate metric or cost bases differ across feasible designs"
        for item in study.result.candidates
    )
    assert study.result.selected_candidate_id is None
    assert len(study.runs) == 2


def test_different_cable_reference_conditions_cannot_compete(
    reference_bytes: bytes,
) -> None:
    first = variant_document(reference_bytes)
    first["schema_version"] = 2
    first["project_id"] = "cable-four-kelvin"
    first["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "fixed-readout",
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
    second = deepcopy(first)
    second["project_id"] = "cable-five-kelvin"
    construction = second["scenarios"][0]["system"]["cable_assemblies"][0]
    construction["electrical_metric"]["reference_temperature"] = _quantity(5, "K")
    construction["construction"]["attenuation_reference_temperature"] = _quantity(
        5, "K"
    )
    construction["construction"]["attenuation_conditions"] = [
        "synthetic 5 GHz at 5 K reference condition"
    ]
    objective = OptimizationObjective(
        metric=MetricTarget(
            metric_id="cable_attenuation_db",
            case_id="nominal",
            target_id="cable-1",
        ),
        direction="min",
    )

    study = _run_pair(first, second, objective=objective)

    assert [item.outcome for item in study.result.candidates] == [
        "incomparable",
        "incomparable",
    ]
    assert all(item.objectives[0].value is not None for item in study.result.candidates)
    assert study.result.selected_candidate_id is None
    assert len(study.runs) == 2
