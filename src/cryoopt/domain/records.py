"""Resolved inline scientific records in SI form."""

from dataclasses import dataclass
from enum import StrEnum

from cryoopt.domain.curves import CapacityCurve, ConductivityCurve, TemperatureRange


class CapacityBasis(StrEnum):
    INCREMENTAL_EXTERNAL_LOAD = "incremental_external_load"
    TOTAL_HEAT_LIFT = "total_heat_lift"


class AccountingClass(StrEnum):
    INCREMENTAL_EXTERNAL = "incremental_external"
    INCLUDED_IN_SOURCE_BASELINE = "included_in_source_baseline"


@dataclass(frozen=True, slots=True)
class CapacityRecord:
    record_id: str
    record_version: str
    source_conditions: tuple[str, ...]
    capacity_basis: CapacityBasis
    baseline_configuration_id: str
    held_constant_conditions: tuple[str, ...]
    curve: CapacityCurve
    content_hash: str = ""


@dataclass(frozen=True, slots=True)
class CapacitySelection:
    model_id: str
    model_version: str
    operating_configuration_id: str
    record: CapacityRecord
    contribution_accounting: tuple[tuple[str, AccountingClass], ...]


@dataclass(frozen=True, slots=True)
class MaterialRecord:
    record_id: str
    record_version: str
    source_conditions: tuple[str, ...]
    material_grade: str | None
    curve: ConductivityCurve
    content_hash: str = ""


@dataclass(frozen=True, slots=True)
class RadiationRecord:
    record_id: str
    record_version: str
    source_conditions: tuple[str, ...]
    temperature_range: TemperatureRange
    content_hash: str = ""
