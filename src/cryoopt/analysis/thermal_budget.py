"""Evaluate every independent component in one normalized scenario."""

from cryoopt.analysis.balances import evaluate_balances
from cryoopt.analysis.cable_paths import evaluate_cable_paths
from cryoopt.analysis.capacities import evaluate_stage_capacity
from cryoopt.analysis.direct_loads import evaluate_direct_load
from cryoopt.analysis.passive_paths import evaluate_passive_path
from cryoopt.analysis.results import (
    ComponentEvaluation,
    EvaluatedCable,
    StageCapacityEvaluation,
    ThermalBudgetEvaluation,
    ordered_diagnostics,
)
from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.domain.system import ScenarioInputs


def evaluate_components(scenario: ScenarioInputs) -> ComponentEvaluation:
    """Evaluate the individual heat sources before balancing the stages."""
    nodes = {node.node_id: node for node in scenario.system.nodes}
    contributions: list[Contribution] = []
    capacities: list[StageCapacityEvaluation] = []
    cables: list[EvaluatedCable] = []
    diagnostics: list[Diagnostic] = []

    for path in scenario.system.thermal_paths:
        contribution, issues = evaluate_passive_path(path, nodes)
        contributions.append(contribution)
        diagnostics.extend(issues)
    for cable in scenario.system.cable_assemblies:
        cable_contributions, evaluated, issues = evaluate_cable_paths(cable, nodes)
        contributions.extend(cable_contributions)
        cables.append(evaluated)
        diagnostics.extend(issues)
    for source in scenario.system.heat_sources:
        source_contributions, issues = evaluate_direct_load(source, nodes)
        contributions.extend(source_contributions)
        diagnostics.extend(issues)
    for node in scenario.system.nodes:
        capacity, issues = evaluate_stage_capacity(node)
        if capacity is not None:
            capacities.append(capacity)
        diagnostics.extend(issues)

    return ComponentEvaluation(
        contributions=tuple(
            sorted(contributions, key=lambda item: item.contribution_id)
        ),
        capacities=tuple(sorted(capacities, key=lambda item: item.stage_id)),
        cables=tuple(sorted(cables, key=lambda item: item.inputs.cable_id)),
        diagnostics=tuple(
            sorted(
                diagnostics,
                key=lambda item: (item.path, item.code, item.object_id or ""),
            )
        ),
    )


def evaluate_thermal_budget(scenario: ScenarioInputs) -> ThermalBudgetEvaluation:
    """Evaluate components and their complete stage and system balances."""
    components = evaluate_components(scenario)
    balances = evaluate_balances(scenario, components)
    return ThermalBudgetEvaluation(
        components=components,
        balances=balances,
        diagnostics=ordered_diagnostics(
            components.diagnostics,
            balances.diagnostics,
        ),
    )
