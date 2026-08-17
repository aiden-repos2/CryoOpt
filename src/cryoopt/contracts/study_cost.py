"""Itemized supplied costs and electricity inputs."""

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, StringConstraints, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.heat_sources import OriginKind
from cryoopt.contracts.identifiers import Identifier, Version, duplicate_values
from cryoopt.contracts.quantities import QuantityValue

CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
CostCategory = Literal["capital", "annual_maintenance", "annual_helium_loss"]


class CostLineItem(FrozenContract):
    item_id: Identifier
    category: CostCategory
    amount: FiniteFloat = Field(ge=0.0)
    description: str = Field(min_length=1, max_length=300)
    source_kind: OriginKind
    source_note: str = Field(min_length=1, max_length=1000)


class CostRequest(FrozenContract):
    model_id: Literal["SM-CST-001"] = "SM-CST-001"
    model_version: Version = "1.0.0"
    currency: CurrencyCode
    price_year: int = Field(ge=1900, le=2200)
    horizon_years: int = Field(ge=1, le=100)
    equipment_power: QuantityValue | None = None
    equipment_power_source: OriginKind | None = None
    equipment_power_note: str | None = Field(default=None, max_length=1000)
    operating_hours_per_year: FiniteFloat | None = Field(
        default=None, ge=0.0, le=8784.0
    )
    tariff_per_kwh: FiniteFloat | None = Field(default=None, ge=0.0)
    line_items: tuple[CostLineItem, ...] = ()

    @model_validator(mode="after")
    def validate_sources(self) -> "CostRequest":
        if self.equipment_power is not None:
            if self.equipment_power.to_si("W") < 0:
                raise ValueError("equipment power must be nonnegative")
            if self.equipment_power_source is None or not self.equipment_power_note:
                raise ValueError("equipment power requires its source and note")
        elif (
            self.equipment_power_source is not None
            or self.equipment_power_note is not None
        ):
            raise ValueError("equipment power source requires an equipment power")
        if duplicate_values(tuple(item.item_id for item in self.line_items)):
            raise ValueError("cost item IDs must be unique")
        return self
