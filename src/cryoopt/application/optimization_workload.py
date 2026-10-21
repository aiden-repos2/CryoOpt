"""Preflight fixed cases, physical design, and supported metric targets."""

from cryoopt.contracts.cables import CableAssembly
from cryoopt.contracts.optimization_problem import (
    CABLE_METRICS,
    STAGE_METRICS,
    OptimizationProblem,
)
from cryoopt.contracts.optimization_result import CandidateOutcome
from cryoopt.contracts.project_v2 import ScenarioV2, SystemProjectV2
from cryoopt.contracts.study_devices import DeviceStudyRequest
from cryoopt.contracts.thermal_nodes import NodeRole


class OptimizationInputError(ValueError):
    """A pinned input project or required case is missing or inconsistent."""


def required_scenarios(
    problem: OptimizationProblem, project: SystemProjectV2
) -> tuple[ScenarioV2, ...]:
    by_case: dict[str, ScenarioV2] = {}
    for scenario in project.scenarios:
        case = scenario.operating_case
        if case is None:
            continue
        if case.case_id in by_case:
            raise OptimizationInputError(f"duplicate operating case {case.case_id}")
        by_case[case.case_id] = scenario
    try:
        return tuple(by_case[case.case_id] for case in problem.required_cases)
    except KeyError as exc:
        raise OptimizationInputError(
            f"required operating case {exc.args[0]} is absent"
        ) from exc


def validate_required_cases(
    problem: OptimizationProblem, project: SystemProjectV2
) -> tuple[ScenarioV2, ...]:
    scenarios = required_scenarios(problem, project)
    for expected, scenario in zip(problem.required_cases, scenarios, strict=True):
        if scenario.operating_case != expected:
            raise OptimizationInputError(
                f"operating case {expected.case_id} changes the declared workload"
            )
    first_case = scenarios[0]
    first = first_case.system
    for scenario in scenarios[1:]:
        system = scenario.system
        if (
            not _same_physical_nodes(first_case, scenario)
            or system.thermal_paths != first.thermal_paths
            or (
                _physical_cables(system.cable_assemblies)
                != _physical_cables(first.cable_assemblies)
            )
        ):
            raise OptimizationInputError(
                "one candidate cannot use different physical hardware across cases"
            )
    return scenarios


def preflight_targets(problem: OptimizationProblem, project: SystemProjectV2) -> None:
    scenarios = required_scenarios(problem, project)
    by_case = dict(
        zip((case.case_id for case in problem.required_cases), scenarios, strict=True)
    )
    metrics = tuple(item.metric for item in problem.objectives) + tuple(
        item.metric for item in problem.constraints
    )
    for metric in metrics:
        scenario = by_case[metric.case_id]
        if metric.metric_id in STAGE_METRICS:
            ids = {
                item.node_id
                for item in scenario.system.nodes
                if item.role is NodeRole.REFRIGERATED_STAGE
            }
            if metric.target_id not in ids:
                raise OptimizationInputError(
                    f"stage target {metric.target_id} is absent from {metric.case_id}"
                )
        elif metric.metric_id in CABLE_METRICS:
            ids = {item.cable_id for item in scenario.system.cable_assemblies}
            if metric.target_id not in ids:
                raise OptimizationInputError(
                    f"cable target {metric.target_id} is absent from {metric.case_id}"
                )
        elif metric.metric_id == "smallest_stage_margin_w" and not (
            scenario.operating_case is not None
            and scenario.operating_case.required_stage_ids
        ):
            raise OptimizationInputError(
                f"case {metric.case_id} has no required stage margin"
            )


def authored_case_issue(
    problem: OptimizationProblem,
    project: SystemProjectV2,
    baseline: SystemProjectV2,
) -> tuple[CandidateOutcome | None, str | None]:
    try:
        scenarios = validate_required_cases(problem, project)
        baseline_cases = validate_required_cases(problem, baseline)
    except OptimizationInputError as exc:
        return "incomparable", str(exc)
    for scenario, reference in zip(scenarios, baseline_cases, strict=True):
        issue = _authored_scenario_issue(problem, scenario, reference)
        if issue is not None:
            return "incomparable", issue
    return None, None


def _authored_scenario_issue(
    problem: OptimizationProblem,
    scenario: ScenarioV2,
    reference: ScenarioV2,
) -> str | None:
    if scenario.system.heat_sources != reference.system.heat_sources:
        return "non-decision heat loads differ"
    if scenario.installation_id != reference.installation_id:
        return "installation context differs"
    if scenario.operating_state_id != reference.operating_state_id:
        return "operating-state context differs"
    if _required_reserve_thresholds(scenario) != _required_reserve_thresholds(
        reference
    ):
        return "mandatory reserve thresholds differ"
    # An authored configuration may carry its own applicable capacity record;
    # the saved run and shared metric-basis check decide whether it can compete.
    return _selected_study_issue(problem, scenario, reference)


def _required_reserve_thresholds(scenario: ScenarioV2) -> dict[str, float | None]:
    case = scenario.operating_case
    if case is None or "reserve" not in case.required_study_constraints:
        return {}
    settings = scenario.analysis_settings
    return {
        stage_id: settings.stage_reserve_overrides.get(
            stage_id, settings.reserve_threshold
        )
        for stage_id in case.required_stage_ids
    }


def _selected_study_issue(
    problem: OptimizationProblem,
    scenario: ScenarioV2,
    reference: ScenarioV2,
) -> str | None:
    case = scenario.operating_case
    assert case is not None
    selected = {
        item.metric.metric_id
        for item in problem.objectives
        if item.metric.case_id == case.case_id
    } | {
        item.metric.metric_id
        for item in problem.constraints
        if item.metric.case_id == case.case_id
    }
    required = set(case.required_study_constraints)
    source_study = scenario.study
    baseline_study = reference.study
    source_device = source_study.device if source_study is not None else None
    baseline_device = baseline_study.device if baseline_study is not None else None
    if (
        "excited_population" in selected or "qubit_population" in required
    ) and _device_component(source_device, qubit=True) != _device_component(
        baseline_device, qubit=True
    ):
        return "device study limits or mapping differ"
    if (
        "readout_occupation" in selected or "readout_occupation" in required
    ) and _device_component(source_device, qubit=False) != _device_component(
        baseline_device, qubit=False
    ):
        return "device study limits or mapping differ"
    if "required_circulation_mol_s" not in selected and "circulation" not in required:
        return None
    source_flow = source_study.circulation if source_study is not None else None
    baseline_flow = baseline_study.circulation if baseline_study is not None else None
    if (source_flow is None) != (baseline_flow is None):
        return "circulation study availability differs"
    if source_flow is not None and baseline_flow is not None:
        common_fields = {"available_flow_limit": None, "reference_flow": None}
        if source_flow.model_copy(update=common_fields) != baseline_flow.model_copy(
            update=common_fields
        ):
            return "circulation load or model assumptions differ"
    return None


def _device_component(
    request: DeviceStudyRequest | None,
    *,
    qubit: bool,
) -> tuple[object, ...] | None:
    if request is None:
        return None
    component = request.qubit if qubit else request.readout
    if component is None:
        return None
    return request.model_id, request.model_version, component


def _physical_cables(
    cables: tuple[CableAssembly, ...],
) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (item.cable_id, item.count, item.construction, item.anchors) for item in cables
    )


def _same_physical_nodes(first: ScenarioV2, other: ScenarioV2) -> bool:
    left = {node.node_id: node for node in first.system.nodes}
    right = {node.node_id: node for node in other.system.nodes}
    if left.keys() != right.keys():
        return False
    for node_id, original in left.items():
        current = right[node_id]
        if original.role != current.role:
            return False
        if original.capacity == current.capacity:
            continue
        # A different documented operating configuration may have its own curve.
        configs = (
            first.operating_configuration_id,
            other.operating_configuration_id,
        )
        if (
            None in configs
            or configs[0] == configs[1]
            or original.capacity is None
            or current.capacity is None
            or original.capacity.operating_configuration_id != configs[0]
            or current.capacity.operating_configuration_id != configs[1]
        ):
            return False
    return True


__all__ = [
    "OptimizationInputError",
    "authored_case_issue",
    "preflight_targets",
    "required_scenarios",
    "validate_required_cases",
]
