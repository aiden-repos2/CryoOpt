"""Cooling-capacity record and selection contracts."""

from enum import StrEnum
from itertools import pairwise
from typing import Annotated, Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.catalog import (
    ConditionText,
    InlineRecordIdentity,
    RecordReference,
)
from cryoopt.contracts.identifiers import Identifier, Version
from cryoopt.contracts.immutable_mapping import FrozenMapping
from cryoopt.contracts.material_records import TemperatureDomain
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.validation_limits import MAX_CURVE_POINTS


class CapacityBasis(StrEnum):
    INCREMENTAL_EXTERNAL_LOAD = "incremental_external_load"
    TOTAL_HEAT_LIFT = "total_heat_lift"


class AccountingClass(StrEnum):
    INCREMENTAL_EXTERNAL = "incremental_external"
    INCLUDED_IN_SOURCE_BASELINE = "included_in_source_baseline"


class ConstantCapacity(FrozenContract):
    model_kind: Literal["constant"] = "constant"
    capacity: QuantityValue
    temperature_domain: TemperatureDomain

    @model_validator(mode="after")
    def require_nonnegative_capacity(self) -> "ConstantCapacity":
        if self.capacity.to_si("W") < 0.0:
            raise ValueError("cooling capacity cannot be negative")
        return self


class CapacityKnot(FrozenContract):
    temperature: QuantityValue
    capacity: QuantityValue


class TabulatedCapacity(FrozenContract):
    model_kind: Literal["pchip_table"] = "pchip_table"
    knots: tuple[CapacityKnot, ...] = Field(
        min_length=2, max_length=MAX_CURVE_POINTS
    )

    @model_validator(mode="after")
    def validate_knots(self) -> "TabulatedCapacity":
        temperatures = [knot.temperature.to_temperature_k() for knot in self.knots]
        capacities = [knot.capacity.to_si("W") for knot in self.knots]
        if any(right <= left for left, right in pairwise(temperatures)):
            raise ValueError("capacity temperatures must increase strictly")
        if any(value < 0.0 for value in capacities):
            raise ValueError("capacity knots cannot be negative")
        return self


CapacityModel = Annotated[
    ConstantCapacity | TabulatedCapacity,
    Field(discriminator="model_kind"),
]


class InlineCapacityRecord(InlineRecordIdentity):
    capacity_basis: CapacityBasis
    baseline_configuration_id: Identifier
    held_constant_conditions: tuple[ConditionText, ...] = Field(min_length=1)
    capacity_model: CapacityModel


CapacityRecord = Annotated[
    RecordReference | InlineCapacityRecord,
    Field(discriminator="source_kind"),
]


class CapacitySelection(FrozenContract):
    model_id: Literal["SM-CAP-001"]
    model_version: Version
    operating_configuration_id: Identifier
    record: CapacityRecord
    contribution_accounting: FrozenMapping[Identifier, AccountingClass] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def require_basis_accounting_shape(self) -> "CapacitySelection":
        if isinstance(self.record, InlineCapacityRecord):
            is_incremental = (
                self.record.capacity_basis is CapacityBasis.INCREMENTAL_EXTERNAL_LOAD
            )
            if is_incremental and not self.contribution_accounting:
                raise ValueError(
                    "incremental capacity requires contribution accounting"
                )
            if not is_incremental and self.contribution_accounting:
                raise ValueError(
                    "total-heat-lift capacity cannot classify incremental loads"
                )
        return self


def capacity_domain_contains(
    record: InlineCapacityRecord, temperature_k: float
) -> bool:
    return capacity_curve_contains(record.capacity_model, temperature_k)


def capacity_curve_contains(model: CapacityModel, temperature_k: float) -> bool:
    """Check the domain even when other details of the record are incomplete."""
    if isinstance(model, ConstantCapacity):
        return model.temperature_domain.contains_k(temperature_k)
    lower = model.knots[0].temperature.to_temperature_k()
    upper = model.knots[-1].temperature.to_temperature_k()
    return lower <= temperature_k <= upper
