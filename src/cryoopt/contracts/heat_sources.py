"""Local fixed and electrical heat-source contracts."""

import math
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, PositiveInt, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.catalog import ConditionText
from cryoopt.contracts.identifiers import Identifier, Version
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.validation_limits import FRACTION_SUM_ABS_TOLERANCE


class DepositionFraction(FrozenContract):
    stage_id: Identifier
    fraction: FiniteFloat = Field(ge=0.0, le=1.0)


class OriginKind(StrEnum):
    MEASURED = "measured"
    SOURCED_ESTIMATE = "sourced_estimate"
    ENGINEERING_ASSUMPTION = "engineering_assumption"


def _validate_deposition(fractions: tuple[DepositionFraction, ...]) -> None:
    if not fractions:
        raise ValueError("at least one deposition fraction is required")
    stage_ids = [item.stage_id for item in fractions]
    if len(stage_ids) != len(set(stage_ids)):
        raise ValueError("deposition stage IDs must be unique")
    if (
        abs(math.fsum(float(item.fraction) for item in fractions) - 1.0)
        > FRACTION_SUM_ABS_TOLERANCE
    ):
        raise ValueError("deposition fractions must sum to one")


class LocalHeatSourceBase(FrozenContract):
    source_id: Identifier
    model_id: Literal["SM-FIX-001"] = "SM-FIX-001"
    model_version: Version = "1.0.0"
    receiving_stage_id: Identifier
    power: QuantityValue
    category: Identifier
    origin_kind: OriginKind
    source_note: str = Field(min_length=1, max_length=1000)


class FixedHeatSource(LocalHeatSourceBase):
    kind: Literal["fixed"] = "fixed"

    @model_validator(mode="after")
    def require_nonnegative_power(self) -> "FixedHeatSource":
        if self.power.to_si("W") < 0.0:
            raise ValueError("fixed heat power cannot be negative")
        return self


class EmpiricalHeatSource(LocalHeatSourceBase):
    kind: Literal["empirical"] = "empirical"
    validity_conditions: tuple[ConditionText, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_nonnegative_power(self) -> "EmpiricalHeatSource":
        if self.power.to_si("W") < 0.0:
            raise ValueError("empirical heat power cannot be negative")
        return self


class CountedEmpiricalHeatSource(FrozenContract):
    kind: Literal["counted_empirical"] = "counted_empirical"
    source_id: Identifier
    model_id: Literal["SM-CNT-001"] = "SM-CNT-001"
    model_version: Version = "1.0.0"
    receiving_stage_id: Identifier
    power_per_line: QuantityValue
    count: PositiveInt
    category: Identifier
    origin_kind: OriginKind
    source_note: str = Field(min_length=1, max_length=1000)
    validity_conditions: tuple[ConditionText, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def require_nonnegative_power(self) -> "CountedEmpiricalHeatSource":
        if self.power_per_line.to_si("W") < 0.0:
            raise ValueError("empirical power per line cannot be negative")
        return self


class ElectricalSourceBase(FrozenContract):
    source_id: Identifier
    model_id: Literal["SM-ELC-001"] = "SM-ELC-001"
    model_version: Version = "1.0.0"
    deposition: tuple[DepositionFraction, ...]
    origin_kind: OriginKind
    source_note: str = Field(min_length=1, max_length=1000)


class DcI2RSource(ElectricalSourceBase):
    kind: Literal["dc_i2r"] = "dc_i2r"
    current: QuantityValue
    resistance: QuantityValue
    duty_factor: FiniteFloat = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_inputs(self) -> "DcI2RSource":
        if self.current.to_si("A") < 0.0 or self.resistance.to_si("ohm") < 0.0:
            raise ValueError("current and resistance must be nonnegative")
        _validate_deposition(self.deposition)
        return self


class DcViSource(ElectricalSourceBase):
    kind: Literal["dc_vi"] = "dc_vi"
    voltage: QuantityValue
    current: QuantityValue
    duty_factor: FiniteFloat = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_inputs(self) -> "DcViSource":
        if self.voltage.to_si("V") < 0.0 or self.current.to_si("A") < 0.0:
            raise ValueError("voltage and current must be nonnegative")
        _validate_deposition(self.deposition)
        return self


class MeasuredRealPowerSource(ElectricalSourceBase):
    kind: Literal["measured_real_power"] = "measured_real_power"
    average_power: QuantityValue

    @model_validator(mode="after")
    def validate_inputs(self) -> "MeasuredRealPowerSource":
        if self.average_power.to_si("W") < 0.0:
            raise ValueError("measured real power cannot be negative")
        _validate_deposition(self.deposition)
        return self


HeatSource = Annotated[
    FixedHeatSource
    | EmpiricalHeatSource
    | CountedEmpiricalHeatSource
    | DcI2RSource
    | DcViSource
    | MeasuredRealPowerSource,
    Field(discriminator="kind"),
]
