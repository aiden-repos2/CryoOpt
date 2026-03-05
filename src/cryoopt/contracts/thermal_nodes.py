"""Thermal-node boundary contracts."""

from enum import StrEnum

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.capacity import (
    CapacitySelection,
    InlineCapacityRecord,
    capacity_domain_contains,
)
from cryoopt.contracts.identifiers import Identifier
from cryoopt.contracts.quantities import QuantityValue


class NodeRole(StrEnum):
    BOUNDARY_RESERVOIR = "boundary_reservoir"
    REFRIGERATED_STAGE = "refrigerated_stage"


class ThermalNode(FrozenContract):
    node_id: Identifier
    name: str = Field(min_length=1, max_length=200)
    role: NodeRole
    temperature: QuantityValue
    capacity: CapacitySelection | None = None
    source_note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_role_and_temperature(self) -> "ThermalNode":
        temperature_k = self.temperature.to_temperature_k()
        if self.role is NodeRole.BOUNDARY_RESERVOIR and self.capacity is not None:
            raise ValueError("boundary reservoirs cannot define cooling capacity")
        if (
            self.capacity is not None
            and isinstance(self.capacity.record, InlineCapacityRecord)
            and not capacity_domain_contains(self.capacity.record, temperature_k)
        ):
            raise ValueError("stage temperature is outside the capacity data domain")
        return self
