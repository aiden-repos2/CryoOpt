"""Input quantities and their units."""

from typing import Annotated

from pydantic import FiniteFloat, StringConstraints

from cryoopt.contracts.base import FrozenContract
from cryoopt.units import absolute_temperature_k, to_si

UnitText = Annotated[str, StringConstraints(min_length=1, max_length=64)]


class QuantityValue(FrozenContract):
    value: FiniteFloat
    unit: UnitText

    def to_si(self, target_unit: str) -> float:
        return to_si(float(self.value), self.unit, target_unit)

    def to_temperature_k(self) -> float:
        return absolute_temperature_k(float(self.value), self.unit)
