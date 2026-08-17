"""Explicit device temperatures and equilibrium study requests."""

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import Identifier, Version
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.units import linear_magnitude_si


class IdentityTemperature(FrozenContract):
    kind: Literal["identity"] = "identity"


class OffsetFloorTemperature(FrozenContract):
    kind: Literal["offset_floor"] = "offset_floor"
    offset: QuantityValue
    floor: QuantityValue

    @model_validator(mode="after")
    def validate_temperatures(self) -> "OffsetFloorTemperature":
        offset_k = self.offset.to_si("K")
        linear_magnitude_si(float(self.offset.value), self.offset.unit)
        if offset_k < 0:
            raise ValueError("device temperature offset must be nonnegative")
        if self.floor.to_si("K") < 0:
            raise ValueError("device temperature floor must be nonnegative")
        return self


class MeasuredTemperature(FrozenContract):
    kind: Literal["measured"] = "measured"
    temperature: QuantityValue
    source_note: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_temperature(self) -> "MeasuredTemperature":
        if self.temperature.to_si("K") < 0:
            raise ValueError("measured device temperature must be nonnegative")
        return self


DeviceTemperature = Annotated[
    IdentityTemperature | OffsetFloorTemperature | MeasuredTemperature,
    Field(discriminator="kind"),
]


class QubitEquilibriumRequest(FrozenContract):
    stage_id: Identifier
    frequency: QuantityValue
    temperature: DeviceTemperature
    max_excited_population: FiniteFloat | None = Field(default=None, gt=0.0, lt=0.5)

    @model_validator(mode="after")
    def validate_frequency(self) -> "QubitEquilibriumRequest":
        if self.frequency.to_si("Hz") <= 0:
            raise ValueError("qubit frequency must be positive")
        return self


class ReadoutOccupationRequest(FrozenContract):
    stage_id: Identifier
    frequency: QuantityValue
    temperature: DeviceTemperature
    max_occupation: FiniteFloat | None = Field(default=None, gt=0.0)

    @model_validator(mode="after")
    def validate_frequency(self) -> "ReadoutOccupationRequest":
        if self.frequency.to_si("Hz") <= 0:
            raise ValueError("readout frequency must be positive")
        return self


class DeviceStudyRequest(FrozenContract):
    model_id: Literal["SM-QUB-001"] = "SM-QUB-001"
    model_version: Version = "1.0.0"
    qubit: QubitEquilibriumRequest | None = None
    readout: ReadoutOccupationRequest | None = None

    @model_validator(mode="after")
    def require_device(self) -> "DeviceStudyRequest":
        if self.qubit is None and self.readout is None:
            raise ValueError("device study requires a qubit or readout request")
        return self
