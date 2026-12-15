"""Exclude designs with unresolved requirements from the ranking."""

from copy import deepcopy
from typing import Any

import pytest
from pydantic import ValidationError
from tests.integration._optimization_support import (
    authored_document,
    authored_problem,
    cable_document,
    generated_problem,
    project,
    ref,
)

from cryoopt.application.optimization_candidates import OptimizationInputError
from cryoopt.application.optimization_evaluation import evaluate_optimization
from cryoopt.application.optimization_workflow import run_optimization
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.optimization_problem import (
    CountOption,
    MetricTarget,
    OptimizationObjective,
)


def _cost(currency: str) -> dict[str, Any]:
    return {
        "currency": currency,
        "price_year": 2026,
        "horizon_years": 5,
        "equipment_power": {"value": 100, "unit": "W"},
        "equipment_power_source": "engineering_assumption",
        "equipment_power_note": "Synthetic planning input",
        "operating_hours_per_year": 1000,
        "tariff_per_kwh": 0.1,
        "line_items": [
            {
                "item_id": name,
                "category": category,
                "amount": amount,
                "description": name,
                "source_kind": "engineering_assumption",
                "source_note": "Synthetic planning input",
            }
            for name, category, amount in (
                ("hardware", "capital", 100),
                ("service", "annual_maintenance", 5),
                ("helium", "annual_helium_loss", 2),
            )
        ],
    }


def test_differing_cost_bases_make_all_feasible_values_incomparable() -> None:
    base = authored_document()
    base["model_policy"]["physical_constants_version"] = PHYSICAL_CONSTANTS_VERSION_V2
    base["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
    base["scenarios"][0]["study"] = {"cost": _cost("USD")}
    other = authored_document()
    other["project_id"] = "cost-eur-design"
    other["model_policy"]["physical_constants_version"] = PHYSICAL_CONSTANTS_VERSION_V2
    other["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
    other["scenarios"][0]["study"] = {"cost": _cost("EUR")}
    first, second = project(base), project(other)
    problem = authored_problem((first, second)).model_copy(
        update={
            "objectives": (
                OptimizationObjective(
                    metric=MetricTarget(metric_id="ownership_total", case_id="nominal"),
                    direction="min",
                ),
            )
        }
    )

    evaluation = evaluate_optimization(
        problem,
        {
            ref(first).project_fingerprint: first,
            ref(second).project_fingerprint: second,
        },
    )

    assert [item.outcome for item in evaluation.candidates] == [
        "incomparable",
        "incomparable",
    ]
    assert all(item.objectives[0].value is not None for item in evaluation.candidates)
    assert all(item.case_runs for item in evaluation.candidates)


def test_missing_candidate_cost_cannot_win_against_complete_cost() -> None:
    priced = authored_document()
    priced["project_id"] = "priced-design"
    priced["model_policy"]["physical_constants_version"] = PHYSICAL_CONSTANTS_VERSION_V2
    priced["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
    priced["scenarios"][0]["study"] = {"cost": _cost("USD")}
    unpriced = authored_document()
    unpriced["project_id"] = "unpriced-design"
    unpriced["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    first, second = project(priced), project(unpriced)
    problem = authored_problem((first, second)).model_copy(
        update={
            "objectives": (
                OptimizationObjective(
                    metric=MetricTarget(metric_id="ownership_total", case_id="nominal"),
                    direction="min",
                ),
            )
        }
    )

    study = run_optimization(
        problem,
        {
            ref(first).project_fingerprint: first,
            ref(second).project_fingerprint: second,
        },
    )

    assert study.result.selected_candidate_id == "candidate-0001"
    assert [item.outcome for item in study.result.candidates] == ["feasible", "unknown"]
    assert study.result.candidates[0].objectives[0].value == 185.0
    missing = study.result.candidates[1]
    assert missing.objectives[0].value is None
    assert missing.objectives[0].missing_reason == (
        "complete supplied cost result is unavailable"
    )
    assert len(missing.case_runs) == 1


def test_cheaper_design_with_reduced_workload_is_incomparable() -> None:
    baseline = authored_document()
    cheaper = authored_document()
    baseline["project_id"] = "baseline-price"
    cheaper["project_id"] = "cheaper-reduced-workload"
    for document in (baseline, cheaper):
        document["model_policy"]["physical_constants_version"] = (
            PHYSICAL_CONSTANTS_VERSION_V2
        )
        document["model_policy"]["model_versions"]["SM-CST-001"] = "1.0.0"
        document["scenarios"][0]["study"] = {"cost": _cost("USD")}
    cheaper["scenarios"][0]["study"]["cost"]["line_items"][0]["amount"] = 50
    cheaper["scenarios"][0]["system"]["heat_sources"][0]["power"]["value"] = 0.0001
    first, second = project(baseline), project(cheaper)
    problem = authored_problem((first, second)).model_copy(
        update={
            "objectives": (
                OptimizationObjective(
                    metric=MetricTarget(metric_id="ownership_total", case_id="nominal"),
                    direction="min",
                ),
            )
        }
    )

    study = run_optimization(
        problem,
        {
            ref(first).project_fingerprint: first,
            ref(second).project_fingerprint: second,
        },
    )

    assert study.result.selected_candidate_id == "candidate-0001"
    assert study.result.candidates[0].objectives[0].value == 185.0
    rejected = study.result.candidates[1]
    assert rejected.outcome == "incomparable"
    assert rejected.reason == "non-decision heat loads differ"
    assert rejected.objectives[0].value is None
    assert rejected.case_runs == ()


def test_unproven_required_case_cannot_produce_a_winner() -> None:
    document = cable_document()
    document["scenarios"][0]["system"]["nodes"][1]["capacity"] = None
    source = project(document)
    problem = generated_problem(
        source,
        counts=(
            CountOption(option_id="two", count=2),
            CountOption(option_id="three", count=3),
        ),
    )

    study = run_optimization(problem, {ref(source).project_fingerprint: source})

    assert study.result.selected_candidate_id is None
    assert [item.outcome for item in study.result.candidates] == [
        "unknown",
        "unknown",
    ]
    assert len(study.runs) == 2
    assert all(
        item.case_runs[0].overall_requirements_met is None
        for item in study.result.candidates
    )


def test_duplicate_cable_owner_is_rejected_before_optimization() -> None:
    document = cable_document()
    cables = document["scenarios"][0]["system"]["cable_assemblies"]
    cables.append(cables[0])

    with pytest.raises(
        ValidationError, match="component owner IDs must be globally unique"
    ):
        project(document)


def test_out_of_domain_required_circulation_cannot_win() -> None:
    supported_document = cable_document()
    supported_document["project_id"] = "supported-design"
    supported_document["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    supported_document["model_policy"]["model_versions"]["SM-CIR-001"] = "1.0.0"
    scenario = supported_document["scenarios"][0]
    scenario["operating_case"]["required_study_constraints"] = ["circulation"]
    scenario["system"]["cable_assemblies"][0]["count"] = 3
    cold_stage = next(
        node for node in scenario["system"]["nodes"] if node["node_id"] == "stage-100mk"
    )
    cold_stage["capacity"]["record"]["capacity_model"]["temperature_domain"] = {
        "minimum": {"value": 0.05, "unit": "K"},
        "maximum": {"value": 0.25, "unit": "K"},
    }
    scenario["study"] = {
        "circulation": {
            "mxc_stage_id": "stage-100mk",
            "model_kind": "full_95_11",
            "inlet_temperature": {"value": 0.01, "unit": "K"},
            "heat_load_source": "selected_stage_total",
            "heat_load_basis": "total_heat",
            "study_domain": {
                "minimum": {"value": 0.05, "unit": "K"},
                "maximum": {"value": 0.25, "unit": "K"},
            },
            "model_applicability_domain": {
                "minimum": {"value": 0.09, "unit": "K"},
                "maximum": {"value": 0.11, "unit": "K"},
            },
            "applicability_source_note": "Synthetic restricted domain",
            "available_flow_limit": {"value": 1, "unit": "mol/s"},
        }
    }
    out_of_domain_document = deepcopy(supported_document)
    out_of_domain_document["project_id"] = "out-of-domain-design"
    out_of_domain_document["scenarios"][0]["system"]["cable_assemblies"][0]["count"] = 2
    next(
        node
        for node in out_of_domain_document["scenarios"][0]["system"]["nodes"]
        if node["node_id"] == "stage-100mk"
    )["temperature"] = {"value": 0.2, "unit": "K"}
    out_of_domain = project(out_of_domain_document)
    supported = project(supported_document)
    projects = {
        ref(out_of_domain).project_fingerprint: out_of_domain,
        ref(supported).project_fingerprint: supported,
    }
    cable_mass = OptimizationObjective(
        metric=MetricTarget(
            metric_id="cable_mass_kg",
            case_id="nominal",
            target_id="intercept-cable",
        ),
        direction="min",
    )
    problem = authored_problem((out_of_domain, supported)).model_copy(
        update={"objectives": (cable_mass,)}
    )

    selected = run_optimization(problem, projects)

    blocked, eligible = selected.result.candidates
    assert blocked.outcome == "out_of_domain"
    assert eligible.outcome == "feasible"
    assert blocked.case_runs
    left, right = blocked.objectives[0].value, eligible.objectives[0].value
    assert left is not None and right is not None and left < right
    assert selected.result.selected_candidate_id == eligible.candidate_id
    assert blocked.candidate_id != selected.result.selected_candidate_id

    pareto_problem = problem.model_copy(
        update={
            "objectives": (
                cable_mass,
                OptimizationObjective(
                    metric=MetricTarget(
                        metric_id="stage_cooling_required_w",
                        case_id="nominal",
                        target_id="stage-50k",
                    ),
                    direction="min",
                ),
            )
        }
    )
    pareto = run_optimization(pareto_problem, projects)

    left, right = (
        candidate.objectives[1].value for candidate in pareto.result.candidates
    )
    assert left is not None and right is not None and left < right
    assert pareto.result.pareto_candidate_ids == (eligible.candidate_id,)
    assert blocked.candidate_id not in pareto.result.pareto_candidate_ids


def test_later_case_resource_failure_leaves_no_partial_candidate_run() -> None:
    document = cable_document(two_cases=True)
    document["scenarios"][0]["operating_configuration_id"] = "gld-002-50k-config"
    second = document["scenarios"][1]
    second["operating_configuration_id"] = "unavailable-config"
    second["system"]["nodes"][1]["capacity"]["operating_configuration_id"] = (
        "unavailable-config"
    )
    capacity = second["system"]["nodes"][1]["capacity"]["record"]
    second["system"]["nodes"][1]["capacity"]["record"] = {
        "source_kind": "catalog",
        "catalog_id": "unavailable-capacity",
        "record_id": capacity["record_id"],
        "record_version": capacity["record_version"],
    }
    document["catalog_manifests"] = [
        {
            "catalog_id": "unavailable-capacity",
            "catalog_version": "1.0.0",
            "content_hash": "sha256:" + "a" * 64,
            "source_kind": "bundled",
            "expected_evidence_status": "verified",
            "expected_licensing_status": "approved",
        }
    ]
    source = project(document)
    problem = generated_problem(source)

    evaluation = evaluate_optimization(
        problem, {ref(source).project_fingerprint: source}
    )

    assert evaluation.candidates[0].outcome == "evaluation_failed"
    assert evaluation.candidates[0].case_runs == ()
    assert evaluation.runs == ()
    assert evaluation.candidates[0].diagnostics


def test_repeated_candidate_runs_keep_scientific_identity() -> None:
    source = project(cable_document())
    problem = generated_problem(source)
    projects = {ref(source).project_fingerprint: source}

    first = evaluate_optimization(problem, projects)
    repeated = evaluate_optimization(problem, projects)

    assert first.candidates[0].objectives == repeated.candidates[0].objectives
    assert first.runs[0].input.project_fingerprint == (
        repeated.runs[0].input.project_fingerprint
    )
    assert first.runs[0].result_fingerprint == repeated.runs[0].result_fingerprint


def test_hardware_cannot_change_between_required_cases() -> None:
    document = cable_document(two_cases=True)
    document["scenarios"][1]["system"]["cable_assemblies"][0]["count"] = 1
    source = project(document)
    problem = generated_problem(source)

    with pytest.raises(OptimizationInputError, match="different physical hardware"):
        evaluate_optimization(problem, {ref(source).project_fingerprint: source})


def test_capacity_cannot_change_without_distinct_documented_configuration() -> None:
    document = cable_document(two_cases=True)
    capacity = document["scenarios"][1]["system"]["nodes"][1]["capacity"]
    capacity["record"]["capacity_model"]["capacity"]["value"] *= 2
    source = project(document)
    problem = generated_problem(source)

    with pytest.raises(OptimizationInputError, match="different physical hardware"):
        evaluate_optimization(problem, {ref(source).project_fingerprint: source})
