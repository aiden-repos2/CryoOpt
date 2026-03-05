"""Immutable normalized scenario and system inputs."""

from dataclasses import dataclass
from enum import StrEnum

from cryoopt.domain.cables import CableAssembly
from cryoopt.domain.paths import ThermalPath
from cryoopt.domain.records import CapacitySelection
from cryoopt.domain.sources import HeatSource


class NodeRole(StrEnum):
    BOUNDARY_RESERVOIR = "boundary_reservoir"
    REFRIGERATED_STAGE = "refrigerated_stage"


@dataclass(frozen=True, slots=True)
class ThermalNode:
    node_id: str
    role: NodeRole
    temperature_k: float
    capacity: CapacitySelection | None


@dataclass(frozen=True, slots=True)
class SystemInputs:
    nodes: tuple[ThermalNode, ...]
    thermal_paths: tuple[ThermalPath, ...]
    cable_assemblies: tuple[CableAssembly, ...]
    heat_sources: tuple[HeatSource, ...]


@dataclass(frozen=True, slots=True)
class ModelPolicyInputs:
    numerical_policy_id: str
    numerical_policy_version: int
    physical_constants_version: str
    model_versions: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class AnalysisSettings:
    reserve_threshold: float | None
    stage_reserve_overrides: tuple[tuple[str, float], ...]


@dataclass(frozen=True, slots=True)
class ScenarioInputs:
    scenario_id: str
    system: SystemInputs
    analysis_settings: AnalysisSettings
    model_policy: ModelPolicyInputs


@dataclass(frozen=True, slots=True)
class NormalizedProjectInputs:
    project_id: str
    scenarios: tuple[ScenarioInputs, ...]
