"""Scenario-system contract to typed SI inputs."""

from cryoopt.contracts.project import AnalysisSettings as AnalysisSettingsContract
from cryoopt.contracts.system import SystemDefinition
from cryoopt.contracts.thermal_nodes import ThermalNode as ThermalNodeContract
from cryoopt.domain.system import (
    AnalysisSettings,
    NodeRole,
    SystemInputs,
    ThermalNode,
)
from cryoopt.normalization.cables import normalize_cable
from cryoopt.normalization.paths import normalize_thermal_path
from cryoopt.normalization.records import normalize_capacity_selection
from cryoopt.normalization.sources import normalize_heat_source


def normalize_system(system: SystemDefinition) -> SystemInputs:
    return SystemInputs(
        nodes=tuple(
            sorted(
                (normalize_node(node) for node in system.nodes),
                key=lambda item: item.node_id,
            )
        ),
        thermal_paths=tuple(
            sorted(
                (normalize_thermal_path(path) for path in system.thermal_paths),
                key=lambda item: item.path_id,
            )
        ),
        cable_assemblies=tuple(
            sorted(
                (normalize_cable(cable) for cable in system.cable_assemblies),
                key=lambda item: item.cable_id,
            )
        ),
        heat_sources=tuple(
            sorted(
                (normalize_heat_source(source) for source in system.heat_sources),
                key=lambda item: item.source_id,
            )
        ),
    )


def normalize_node(node: ThermalNodeContract) -> ThermalNode:
    return ThermalNode(
        node_id=node.node_id,
        role=NodeRole(node.role.value),
        temperature_k=node.temperature.to_temperature_k(),
        capacity=(
            normalize_capacity_selection(node.capacity)
            if node.capacity is not None
            else None
        ),
    )


def normalize_analysis_settings(
    settings: AnalysisSettingsContract,
) -> AnalysisSettings:
    return AnalysisSettings(
        reserve_threshold=(
            float(settings.reserve_threshold)
            if settings.reserve_threshold is not None
            else None
        ),
        stage_reserve_overrides=tuple(
            sorted(
                (stage_id, float(value))
                for stage_id, value in settings.stage_reserve_overrides.items()
            )
        ),
    )
