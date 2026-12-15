"""Mandatory reserve changes case eligibility, not capacity feasibility."""

import json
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

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.optimization_evaluation import evaluate_optimization
from cryoopt.application.run_context import default_run_context
from cryoopt.contracts.optimization_problem import CountOption
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.status import FeasibilityStatus
from cryoopt.io.run_json import analysis_run_json, load_analysis_run


def _document(*, count: int = 3, mandatory: bool = True) -> dict[str, Any]:
    document = cable_document()
    scenario = document["scenarios"][0]
    scenario["system"]["cable_assemblies"][0]["count"] = count
    scenario["analysis_settings"]["reserve_threshold"] = 0.25
    if mandatory:
        scenario["operating_case"]["required_study_constraints"] = ["reserve"]
    return document


def _run(document: dict[str, Any]) -> AnalysisRunV2:
    result = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(result, AnalysisRunV2)
    return result


@pytest.mark.parametrize("count,passed", [(2, True), (3, False)])
def test_mandatory_reserve_controls_overall_case(count: int, passed: bool) -> None:
    run = _run(_document(count=count))
    case = run.study_results.operating_case
    assert case is not None
    assert case.thermal_limits_met is True
    assert case.study_constraints_met["reserve"] is passed
    assert case.overall_requirements_met is passed
    assert case.required_reserve_thresholds is not None
    assert dict(case.required_reserve_thresholds) == {"stage-50k": 0.25}
    balance = next(item for item in run.stage_balances if item.stage_id == "stage-50k")
    assert balance.feasibility_status is FeasibilityStatus.FEASIBLE
    restored = load_analysis_run(analysis_run_json(run))
    assert restored == run


def test_informational_reserve_does_not_reject_case() -> None:
    run = _run(_document(mandatory=False))
    case = run.study_results.operating_case
    assert case is not None and case.overall_requirements_met is True
    assert "reserve" not in case.study_constraints_met
    assert case.required_reserve_thresholds is None
    payload = json.loads(analysis_run_json(run))
    assert (
        "required_reserve_thresholds" not in payload["study_results"]["operating_case"]
    )


def test_missing_required_threshold_is_unknown_not_zero() -> None:
    document = _document()
    document["scenarios"][0]["analysis_settings"]["reserve_threshold"] = None
    case = _run(document).study_results.operating_case
    assert case is not None
    assert case.study_constraints_met["reserve"] is None
    assert case.overall_requirements_met is None
    assert case.required_reserve_thresholds is not None
    assert dict(case.required_reserve_thresholds) == {"stage-50k": None}


def test_per_stage_override_is_the_mandatory_threshold() -> None:
    document = _document()
    document["scenarios"][0]["analysis_settings"]["stage_reserve_overrides"] = {
        "stage-50k": 0.05
    }
    case = _run(document).study_results.operating_case
    assert case is not None and case.overall_requirements_met is True
    assert case.required_reserve_thresholds is not None
    assert dict(case.required_reserve_thresholds) == {"stage-50k": 0.05}


def test_required_reserve_needs_a_selected_stage() -> None:
    document = _document()
    document["scenarios"][0]["operating_case"]["required_stage_ids"] = []
    with pytest.raises(ValidationError, match="required reserve needs"):
        project(document)


def test_optimizer_excludes_below_reserve_choice() -> None:
    source = project(_document(count=2))
    problem = generated_problem(
        source,
        counts=(
            CountOption(option_id="two", count=2),
            CountOption(option_id="three", count=3),
        ),
    )
    result = evaluate_optimization(
        problem,
        {ref(source).project_fingerprint: source},
        context=default_run_context(),
    )
    by_count = {
        next(
            item.option_id
            for item in candidate.assignment
            if item.decision_id == "count"
        ): candidate
        for candidate in result.candidates
    }
    assert by_count["two"].outcome == "feasible"
    assert by_count["three"].outcome == "infeasible"
    assert by_count["three"].case_runs[0].overall_requirements_met is False


def test_authored_optimizer_cannot_weaken_mandatory_reserve() -> None:
    document = authored_document()
    scenario = document["scenarios"][0]
    scenario["analysis_settings"]["reserve_threshold"] = 0.25
    scenario["operating_case"]["required_study_constraints"] = ["reserve"]
    changed = deepcopy(document)
    changed["scenarios"][0]["analysis_settings"]["reserve_threshold"] = 0.05
    sources = (project(document), project(changed))
    result = evaluate_optimization(
        authored_problem(sources),
        {ref(source).project_fingerprint: source for source in sources},
        context=default_run_context(),
    )
    assert result.candidates[1].outcome == "incomparable"
    assert result.candidates[1].reason == "mandatory reserve thresholds differ"
