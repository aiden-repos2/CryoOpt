"""Thermal-material record choices used by project paths."""

from itertools import pairwise
from typing import Annotated, Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.catalog import InlineRecordIdentity, RecordReference
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.validation_limits import MAX_CURVE_POINTS


class TemperatureDomain(FrozenContract):
    minimum: QuantityValue
    maximum: QuantityValue

    @model_validator(mode="after")
    def require_increasing_positive_domain(self) -> "TemperatureDomain":
        minimum_k = self.minimum.to_temperature_k()
        maximum_k = self.maximum.to_temperature_k()
        if maximum_k <= minimum_k:
            raise ValueError("temperature-domain maximum must exceed minimum")
        return self

    def contains_k(self, temperature_k: float) -> bool:
        minimum_k = self.minimum.to_temperature_k()
        maximum_k = self.maximum.to_temperature_k()
        return minimum_k <= temperature_k <= maximum_k


class ConstantConductivity(FrozenContract):
    model_kind: Literal["constant"] = "constant"
    conductivity: QuantityValue
    temperature_domain: TemperatureDomain

    @model_validator(mode="after")
    def require_positive_conductivity(self) -> "ConstantConductivity":
        value = self.conductivity.to_si("W/(m*K)")
        if value <= 0.0:
            raise ValueError("thermal conductivity must be positive")
        return self


class ConductivityKnot(FrozenContract):
    temperature: QuantityValue
    conductivity: QuantityValue


class TabulatedConductivity(FrozenContract):
    model_kind: Literal["log_log_table"] = "log_log_table"
    knots: tuple[ConductivityKnot, ...] = Field(
        min_length=2, max_length=MAX_CURVE_POINTS
    )

    @model_validator(mode="after")
    def validate_knots(self) -> "TabulatedConductivity":
        temperatures = [knot.temperature.to_temperature_k() for knot in self.knots]
        conductivities = [knot.conductivity.to_si("W/(m*K)") for knot in self.knots]
        if any(right <= left for left, right in pairwise(temperatures)):
            raise ValueError("conductivity temperatures must increase strictly")
        if any(value <= 0.0 for value in conductivities):
            raise ValueError("thermal conductivity knots must be positive")
        return self


ConductivityModel = Annotated[
    ConstantConductivity | TabulatedConductivity,
    Field(discriminator="model_kind"),
]


class InlineMaterialRecord(InlineRecordIdentity):
    subject: str = Field(min_length=1, max_length=300)
    material_grade: str | None = Field(default=None, max_length=200)
    conductivity_model: ConductivityModel


MaterialRecord = Annotated[
    RecordReference | InlineMaterialRecord,
    Field(discriminator="source_kind"),
]


def conductivity_domain_contains(
    record: InlineMaterialRecord, minimum_k: float, maximum_k: float
) -> bool:
    return conductivity_curve_contains(record.conductivity_model, minimum_k, maximum_k)


def conductivity_curve_contains(
    model: ConductivityModel, minimum_k: float, maximum_k: float
) -> bool:
    """Check a curve even when its material record is still being edited."""
    if isinstance(model, ConstantConductivity):
        return model.temperature_domain.contains_k(minimum_k) and (
            model.temperature_domain.contains_k(maximum_k)
        )
    lower = model.knots[0].temperature.to_temperature_k()
    upper = model.knots[-1].temperature.to_temperature_k()
    return lower <= minimum_k <= maximum_k <= upper
