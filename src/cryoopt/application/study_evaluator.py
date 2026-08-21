"""Evaluate optional studies using a single thermal run."""

from cryoopt.analysis.results import ThermalBudgetEvaluation
from cryoopt.application.study_cost import evaluate_cost_study
from cryoopt.application.study_device import evaluate_device_study
from cryoopt.application.study_envelope import evaluate_envelope_study
from cryoopt.application.study_fit import evaluate_fit_study
from cryoopt.application.study_flow import evaluate_circulation_study
from cryoopt.application.study_operating_case import evaluate_operating_case
from cryoopt.contracts.project_v2 import ScenarioV2, SystemProjectV2
from cryoopt.contracts.study_results import StudyResults


def evaluate_studies(
    project: SystemProjectV2,
    scenario: ScenarioV2,
    evaluation: ThermalBudgetEvaluation,
) -> StudyResults:
    request = scenario.study
    stage_temperatures_k = {
        node.node_id: node.temperature.to_temperature_k()
        for node in scenario.system.nodes
    }
    stage_heat_w = {
        balance.stage_id: balance.cooling_required_w
        for balance in evaluation.balances.stage_balances
    }
    device = (
        evaluate_device_study(request.device, stage_temperatures_k)
        if request is not None and request.device is not None
        else None
    )
    fit = None
    if request is not None and request.fit is not None:
        dataset = next(
            item
            for item in project.response_datasets
            if item.dataset_id == request.fit.dataset_id
        )
        fit = evaluate_fit_study(request.fit, dataset)
    circulation = (
        evaluate_circulation_study(
            request.circulation,
            mxc_temperature_k=stage_temperatures_k[request.circulation.mxc_stage_id],
            selected_stage_heat_w=stage_heat_w[request.circulation.mxc_stage_id],
        )
        if request is not None and request.circulation is not None
        else None
    )
    envelope = (
        evaluate_envelope_study(
            request.envelope,
            device_request=request.device,
            circulation_request=request.circulation,
            stage_temperatures_k=stage_temperatures_k,
            selected_stage_heat_w=stage_heat_w.get(request.circulation.mxc_stage_id)
            if request.circulation is not None
            else None,
            device_result=device,
            circulation_result=circulation,
        )
        if request is not None and request.envelope is not None
        else None
    )
    cost = (
        evaluate_cost_study(request.cost)
        if request is not None and request.cost is not None
        else None
    )
    provisional = StudyResults(
        device=device,
        fit=fit,
        circulation=circulation,
        envelope=envelope,
        cost=cost,
    )
    operating_case = evaluate_operating_case(
        scenario, evaluation.balances.stage_balances, provisional
    )
    return StudyResults(
        device=device,
        fit=fit,
        circulation=circulation,
        envelope=envelope,
        cost=cost,
        operating_case=operating_case,
    )
