"""Passive conductive and radiative path contracts."""

from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, PositiveInt, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.catalog import InlineRecordIdentity, RecordReference
from cryoopt.contracts.identifiers import Identifier, Version
from cryoopt.contracts.material_records import MaterialRecord, TemperatureDomain
from cryoopt.contracts.quantities import QuantityValue


class ConductiveSupport(FrozenContract):
    kind: Literal["conductive_support"] = "conductive_support"
    path_id: Identifier
    node_a: Identifier
    node_b: Identifier
    model_id: Literal["SM-CND-001"] = "SM-CND-001"
    model_version: Version = "1.0.0"
    count: PositiveInt = 1
    length: QuantityValue
    area: QuantityValue
    material: MaterialRecord

    @model_validator(mode="after")
    def validate_geometry(self) -> "ConductiveSupport":
        if self.length.to_si("m") <= 0.0:
            raise ValueError("support length must be positive")
        if self.area.to_si("m^2") <= 0.0:
            raise ValueError("support area must be positive")
        return self


class RadiationSurface(FrozenContract):
    surface_id: Identifier
    area: QuantityValue
    emissivity: FiniteFloat = Field(gt=0.0, le=1.0)

    @model_validator(mode="after")
    def require_positive_area(self) -> "RadiationSurface":
        if self.area.to_si("m^2") <= 0.0:
            raise ValueError("radiating area must be positive")
        return self


class InlineRadiationRecord(InlineRecordIdentity):
    subject: str = Field(min_length=1, max_length=300)
    temperature_domain: TemperatureDomain
    geometry_description: str = Field(min_length=1, max_length=1000)


RadiationRecord = Annotated[
    RecordReference | InlineRadiationRecord,
    Field(discriminator="source_kind"),
]


class RadiationEnclosure(FrozenContract):
    kind: Literal["radiation_enclosure"] = "radiation_enclosure"
    path_id: Identifier
    node_a: Identifier
    node_b: Identifier
    model_id: Literal["SM-RAD-001"] = "SM-RAD-001"
    model_version: Version = "1.0.0"
    surface_a: RadiationSurface
    surface_b: RadiationSurface
    view_factor_a_to_b: FiniteFloat = Field(gt=0.0, le=1.0)
    enclosure_id: Identifier
    evidence: RadiationRecord

    @model_validator(mode="after")
    def validate_reciprocal_view_factor(self) -> "RadiationEnclosure":
        area_a = self.surface_a.area.to_si("m^2")
        area_b = self.surface_b.area.to_si("m^2")
        reciprocal = area_a * float(self.view_factor_a_to_b) / area_b
        if reciprocal > 1.0:
            raise ValueError("reciprocal view factor cannot exceed one")
        return self


ThermalPath = Annotated[
    ConductiveSupport | RadiationEnclosure,
    Field(discriminator="kind"),
]
