"""Segmented cable-assembly boundary contracts."""

from itertools import pairwise
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, PositiveInt, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.catalog import (
    ConditionText,
    InlineRecordIdentity,
    RecordReference,
)
from cryoopt.contracts.identifiers import Identifier, Version
from cryoopt.contracts.material_records import MaterialRecord
from cryoopt.contracts.quantities import QuantityValue


class CableConstituent(FrozenContract):
    constituent_id: Identifier
    multiplicity: PositiveInt = 1
    cross_section: QuantityValue
    material: MaterialRecord
    density: QuantityValue | None = None

    @model_validator(mode="after")
    def validate_dimensions(self) -> "CableConstituent":
        if self.cross_section.to_si("m^2") <= 0.0:
            raise ValueError("cable constituent area must be positive")
        if self.density is not None and self.density.to_si("kg/m^3") <= 0.0:
            raise ValueError("cable constituent density must be positive")
        return self


class InlineCableRecord(InlineRecordIdentity):
    subject: str = Field(min_length=1, max_length=300)
    constituents: tuple[CableConstituent, ...] = Field(min_length=1)
    phase_velocity: QuantityValue | None = None
    velocity_factor: FiniteFloat | None = Field(default=None, gt=0.0, le=1.0)
    attenuation_rate: QuantityValue | None = None
    attenuation_reference_frequency: QuantityValue | None = None
    attenuation_reference_temperature: QuantityValue | None = None
    attenuation_conditions: tuple[ConditionText, ...] = ()

    @model_validator(mode="after")
    def validate_optional_metrics(self) -> "InlineCableRecord":
        if self.phase_velocity is not None and self.phase_velocity.to_si("m/s") <= 0.0:
            raise ValueError("phase velocity must be positive")
        if self.phase_velocity is not None and self.velocity_factor is not None:
            raise ValueError("phase velocity and velocity factor are exclusive")
        if (
            self.attenuation_rate is not None
            and self.attenuation_rate.to_si("dB/m") < 0.0
        ):
            raise ValueError("attenuation rate cannot be negative")
        if (self.attenuation_rate is not None) != bool(self.attenuation_conditions):
            raise ValueError(
                "attenuation value and source conditions must appear together"
            )
        attenuation_fields = (
            self.attenuation_rate,
            self.attenuation_reference_frequency,
            self.attenuation_reference_temperature,
        )
        if any(item is not None for item in attenuation_fields) != all(
            item is not None for item in attenuation_fields
        ):
            raise ValueError(
                "attenuation value and numeric conditions must appear together"
            )
        reference_frequency = self.attenuation_reference_frequency
        reference_temperature = self.attenuation_reference_temperature
        if reference_frequency is not None and reference_temperature is not None:
            if reference_frequency.to_si("Hz") <= 0.0:
                raise ValueError("attenuation reference frequency must be positive")
            reference_temperature.to_temperature_k()
        constituent_ids = [item.constituent_id for item in self.constituents]
        if len(constituent_ids) != len(set(constituent_ids)):
            raise ValueError("cable constituent IDs must be unique")
        return self


CableRecord = Annotated[
    RecordReference | InlineCableRecord,
    Field(discriminator="source_kind"),
]


class CableAnchor(FrozenContract):
    node_id: Identifier
    path_position: QuantityValue

    @model_validator(mode="after")
    def require_nonnegative_position(self) -> "CableAnchor":
        if self.path_position.to_si("m") < 0.0:
            raise ValueError("cable anchor position cannot be negative")
        return self


class ElectricalMetricSelection(FrozenContract):
    frequency: QuantityValue
    reference_temperature: QuantityValue

    @model_validator(mode="after")
    def validate_reference_conditions(self) -> "ElectricalMetricSelection":
        if self.frequency.to_si("Hz") <= 0.0:
            raise ValueError("reference frequency must be positive")
        self.reference_temperature.to_temperature_k()
        return self


class RfTradeCase(FrozenContract):
    frequency: QuantityValue
    input_power: QuantityValue | None = None

    @model_validator(mode="after")
    def validate_trade_case(self) -> "RfTradeCase":
        if self.frequency.to_si("Hz") <= 0.0:
            raise ValueError("RF trade frequency must be positive")
        if self.input_power is not None and self.input_power.to_si("W") < 0.0:
            raise ValueError("RF input power cannot be negative")
        return self


class CableAssembly(FrozenContract):
    cable_id: Identifier
    model_id: Literal["SM-CBL-001"] = "SM-CBL-001"
    model_version: Version = "1.0.0"
    count: PositiveInt
    construction: CableRecord
    anchors: tuple[CableAnchor, ...] = Field(min_length=2)
    electrical_metric: ElectricalMetricSelection | None = None
    rf_trade_case: RfTradeCase | None = None
    connector_notes: tuple[ConditionText, ...] = ()
    omissions: tuple[ConditionText, ...] = ()
    thermalization_assumptions: tuple[ConditionText, ...] = ()

    @model_validator(mode="after")
    def require_increasing_anchor_positions(self) -> "CableAssembly":
        positions = [anchor.path_position.to_si("m") for anchor in self.anchors]
        if any(right <= left for left, right in pairwise(positions)):
            raise ValueError("cable anchor positions must increase strictly")
        if self.rf_trade_case is not None and self.electrical_metric is None:
            raise ValueError("RF trade case requires an electrical metric selection")
        if (
            self.rf_trade_case is not None
            and self.electrical_metric is not None
            and self.rf_trade_case.frequency.to_si("Hz")
            != self.electrical_metric.frequency.to_si("Hz")
        ):
            raise ValueError(
                "RF trade and electrical metric frequencies must match"
            )
        if (
            self.electrical_metric is not None
            and isinstance(self.construction, InlineCableRecord)
        ):
            record = self.construction
            if record.attenuation_rate is None:
                raise ValueError("electrical metric requires attenuation data")
            if record.attenuation_reference_frequency is None or (
                record.attenuation_reference_temperature is None
            ):
                raise ValueError("attenuation numeric conditions are required")
            selected_frequency = self.electrical_metric.frequency.to_si("Hz")
            selected_temperature = (
                self.electrical_metric.reference_temperature.to_temperature_k()
            )
            if selected_frequency != record.attenuation_reference_frequency.to_si(
                "Hz"
            ) or selected_temperature != (
                record.attenuation_reference_temperature.to_temperature_k()
            ):
                raise ValueError("electrical metric conditions must match the record")
        return self
