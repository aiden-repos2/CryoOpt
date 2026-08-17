"""System-scoped plate and mixing-chamber response measurements."""

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import Identifier, Version, duplicate_values
from cryoopt.contracts.quantities import UnitText
from cryoopt.units import to_si

PointRole = Literal["calibration", "holdout"]
LoadReference = Literal["applied_incremental", "absolute_total"]


class ResponsePoint(FrozenContract):
    point_id: Identifier
    role: PointRole
    temperature: FiniteFloat


class PlateResponsePoint(ResponsePoint):
    q50: FiniteFloat
    q4: FiniteFloat


class MxcResponsePoint(ResponsePoint):
    applied_power: FiniteFloat


class PlateLoadDomain(FrozenContract):
    q50_min: FiniteFloat = Field(ge=0.0)
    q50_max: FiniteFloat = Field(gt=0.0)
    q4_min: FiniteFloat = Field(ge=0.0)
    q4_max: FiniteFloat = Field(gt=0.0)

    @model_validator(mode="after")
    def ordered(self) -> "PlateLoadDomain":
        if self.q50_min >= self.q50_max or self.q4_min >= self.q4_max:
            raise ValueError("plate load-domain maxima must exceed minima")
        return self


class MxcLoadDomain(FrozenContract):
    power_min: FiniteFloat = Field(ge=0.0)
    power_max: FiniteFloat = Field(gt=0.0)

    @model_validator(mode="after")
    def ordered(self) -> "MxcLoadDomain":
        if self.power_min >= self.power_max:
            raise ValueError("MXC load-domain maximum must exceed minimum")
        return self


class ResponseDatasetBase(FrozenContract):
    dataset_id: Identifier
    dataset_version: Version
    installation_id: Identifier
    operating_configuration_id: Identifier
    operating_state_id: Identifier
    target_stage_id: Identifier
    load_reference: LoadReference
    load_zero_reference: str = Field(min_length=1, max_length=1000)
    temperature_unit: UnitText
    source_note: str = Field(min_length=1, max_length=2000)
    held_constant_conditions: tuple[str, ...] = ()

    def validate_points(self, points: tuple[ResponsePoint, ...]) -> None:
        if duplicate_values(tuple(point.point_id for point in points)):
            raise ValueError("response point IDs must be unique within a dataset")
        if not any(point.role == "calibration" for point in points):
            raise ValueError("response dataset requires calibration points")
        if any(
            to_si(float(point.temperature), self.temperature_unit, "K") <= 0
            for point in points
        ):
            raise ValueError("measured response temperatures must be positive")


class PlateResponseDataset(ResponseDatasetBase):
    kind: Literal["plate"] = "plate"
    q50_unit: UnitText
    q4_unit: UnitText
    domain: PlateLoadDomain
    points: tuple[PlateResponsePoint, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_dataset(self) -> "PlateResponseDataset":
        self.validate_points(self.points)
        for point in self.points:
            q50 = to_si(float(point.q50), self.q50_unit, "W")
            q4 = to_si(float(point.q4), self.q4_unit, "W")
            if q50 < 0 or q4 < 0:
                raise ValueError("plate response loads must be nonnegative")
            if not (
                to_si(float(self.domain.q50_min), self.q50_unit, "W")
                <= q50
                <= to_si(float(self.domain.q50_max), self.q50_unit, "W")
                and to_si(float(self.domain.q4_min), self.q4_unit, "W")
                <= q4
                <= to_si(float(self.domain.q4_max), self.q4_unit, "W")
            ):
                raise ValueError("plate response point lies outside its load domain")
        return self


class MxcResponseDataset(ResponseDatasetBase):
    kind: Literal["mxc"] = "mxc"
    power_unit: UnitText
    domain: MxcLoadDomain
    points: tuple[MxcResponsePoint, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_dataset(self) -> "MxcResponseDataset":
        self.validate_points(self.points)
        for point in self.points:
            power = to_si(float(point.applied_power), self.power_unit, "W")
            if power < 0:
                raise ValueError("MXC response loads must be nonnegative")
            if not (
                to_si(float(self.domain.power_min), self.power_unit, "W")
                <= power
                <= to_si(float(self.domain.power_max), self.power_unit, "W")
            ):
                raise ValueError("MXC response point lies outside its load domain")
        return self


ResponseDataset = Annotated[
    PlateResponseDataset | MxcResponseDataset, Field(discriminator="kind")
]
