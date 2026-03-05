"""Immutable SI cable inputs."""

from dataclasses import dataclass

from cryoopt.domain.records import MaterialRecord


@dataclass(frozen=True, slots=True)
class CableConstituent:
    constituent_id: str
    multiplicity: int
    cross_section_m2: float
    material: MaterialRecord
    density_kg_m3: float | None


@dataclass(frozen=True, slots=True)
class CableRecord:
    record_id: str
    record_version: str
    source_conditions: tuple[str, ...]
    constituents: tuple[CableConstituent, ...]
    phase_velocity_m_s: float | None
    velocity_factor: float | None
    attenuation_db_m: float | None
    attenuation_reference_frequency_hz: float | None
    attenuation_reference_temperature_k: float | None
    attenuation_conditions: tuple[str, ...]
    content_hash: str = ""


@dataclass(frozen=True, slots=True)
class CableAnchor:
    node_id: str
    path_position_m: float


@dataclass(frozen=True, slots=True)
class ElectricalMetric:
    frequency_hz: float
    reference_temperature_k: float


@dataclass(frozen=True, slots=True)
class RfTradeCase:
    frequency_hz: float
    input_power_w: float | None


@dataclass(frozen=True, slots=True)
class CableAssembly:
    cable_id: str
    model_id: str
    model_version: str
    count: int
    construction: CableRecord
    anchors: tuple[CableAnchor, ...]
    electrical_metric: ElectricalMetric | None
    rf_trade_case: RfTradeCase | None
    connector_notes: tuple[str, ...]
    omissions: tuple[str, ...]
    thermalization_assumptions: tuple[str, ...]
