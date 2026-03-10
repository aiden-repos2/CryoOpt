"""Immutable SI passive thermal-path inputs."""

from dataclasses import dataclass

from cryoopt.domain.records import MaterialRecord, RadiationRecord


@dataclass(frozen=True, slots=True)
class ConductiveSupport:
    path_id: str
    node_a: str
    node_b: str
    model_id: str
    model_version: str
    count: int
    length_m: float
    area_m2: float
    material: MaterialRecord


@dataclass(frozen=True, slots=True)
class RadiationSurface:
    surface_id: str
    area_m2: float
    emissivity: float


@dataclass(frozen=True, slots=True)
class RadiationEnclosure:
    path_id: str
    node_a: str
    node_b: str
    model_id: str
    model_version: str
    surface_a: RadiationSurface
    surface_b: RadiationSurface
    view_factor_a_to_b: float
    enclosure_id: str
    evidence: RadiationRecord


type ThermalPath = ConductiveSupport | RadiationEnclosure
