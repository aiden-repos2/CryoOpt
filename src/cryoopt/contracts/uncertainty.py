"""Descriptive source uncertainty, independent of nominal calculations."""

from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.units import linear_magnitude_si, quantity_bounds_in_order


class UncertaintyStatement(FrozenContract):
    property_name: str = Field(min_length=1, max_length=300)
    kind: Literal[
        "standard", "expanded", "interval", "tolerance", "resolution", "unknown"
    ] = "unknown"
    value: QuantityValue | None = None
    lower_bound: QuantityValue | None = None
    upper_bound: QuantityValue | None = None
    relative: bool = False
    coverage_factor: FiniteFloat | None = Field(default=None, gt=0.0)
    confidence_level: FiniteFloat | None = Field(default=None, gt=0.0, lt=1.0)
    distribution: str | None = Field(default=None, min_length=1, max_length=1000)
    component: Literal["random", "systematic", "combined", "unknown"] = "unknown"
    correlation_group: str | None = Field(default=None, min_length=1, max_length=300)
    source_type: Literal[
        "measured", "published", "fitted", "manufacturer_tolerance",
        "engineering_judgment", "unknown",
    ] = "unknown"
    note: str | None = Field(default=None, min_length=1, max_length=3000)

    @model_validator(mode="after")
    def validate_statement(self) -> "UncertaintyStatement":
        if self.coverage_factor is not None and self.kind != "expanded":
            raise ValueError("coverage factor applies only to expanded uncertainty")
        if self.confidence_level is not None and self.kind not in {
            "expanded", "interval"
        }:
            raise ValueError("confidence level applies only to expanded or interval")
        if self.kind == "unknown":
            if self.relative or any(
                item is not None for item in (
                    self.value, self.lower_bound, self.upper_bound,
                    self.coverage_factor, self.confidence_level,
                )
            ):
                raise ValueError("unknown uncertainty cannot carry numerical claims")
        elif self.kind == "interval":
            self._validate_interval()
        else:
            self._validate_magnitude()
        return self

    def _validate_interval(self) -> None:
        if self.value is not None or self.relative:
            raise ValueError("interval requires absolute bounds, not a magnitude")
        if self.lower_bound is None or self.upper_bound is None:
            raise ValueError("interval requires both lower and upper bounds")
        if not quantity_bounds_in_order(
            float(self.lower_bound.value), self.lower_bound.unit,
            float(self.upper_bound.value), self.upper_bound.unit,
        ):
            raise ValueError("uncertainty lower bound must not exceed upper bound")

    def _validate_magnitude(self) -> None:
        if self.value is None:
            raise ValueError("uncertainty kind requires a magnitude")
        if self.lower_bound is not None or self.upper_bound is not None:
            raise ValueError("only interval uncertainty accepts bounds")
        if self.value.value < 0.0:
            raise ValueError("uncertainty magnitude must be nonnegative")
        magnitude = linear_magnitude_si(
            float(self.value.value), self.value.unit, relative=self.relative
        )
        if magnitude < 0.0:
            raise ValueError("uncertainty magnitude must be nonnegative")


__all__ = ["UncertaintyStatement"]
