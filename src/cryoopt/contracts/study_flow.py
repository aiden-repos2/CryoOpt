"""Frozen-load circulation and hard-constraint envelope requests."""

from typing import Literal

from pydantic import Field, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.identifiers import Identifier, Version
from cryoopt.contracts.material_records import TemperatureDomain
from cryoopt.contracts.quantities import QuantityValue

HeatLoadSource = Literal["selected_stage_total", "specified_heat"]
HeatLoadBasis = Literal["total_heat", "incremental_external"]
EnvelopeConstraint = Literal["qubit_population", "readout_occupation", "circulation"]


class CirculationRequest(FrozenContract):
    model_id: Literal["SM-CIR-001"] = "SM-CIR-001"
    model_version: Version = "1.0.0"
    mxc_stage_id: Identifier
    model_kind: Literal["full_95_11", "reduced_beta"]
    inlet_temperature: QuantityValue
    heat_load_source: HeatLoadSource
    heat_load_basis: HeatLoadBasis
    specified_heat: QuantityValue | None = None
    beta: QuantityValue | None = None
    study_domain: TemperatureDomain
    model_applicability_domain: TemperatureDomain | None = None
    applicability_source_note: str | None = Field(default=None, max_length=1000)
    reference_flow: QuantityValue | None = None
    available_flow_limit: QuantityValue | None = None

    @model_validator(mode="after")
    def validate_request(self) -> "CirculationRequest":
        if self.inlet_temperature.to_si("K") < 0:
            raise ValueError("inlet temperature must be nonnegative")
        if (self.specified_heat is None) == (self.heat_load_source == "specified_heat"):
            raise ValueError("specified heat must accompany only specified_heat source")
        if self.specified_heat is not None and self.specified_heat.to_si("W") < 0:
            raise ValueError("specified heat must be nonnegative")
        if (self.beta is None) == (self.model_kind == "reduced_beta"):
            raise ValueError("beta is required only for the reduced circulation model")
        if self.beta is not None and self.beta.to_si("J/(mol*K^2)") <= 0:
            raise ValueError("beta must be positive")
        for flow in (self.reference_flow, self.available_flow_limit):
            if flow is not None and flow.to_si("mol/s") <= 0:
                raise ValueError("reference and available flow must be positive")
        if (self.model_applicability_domain is None) != (
            self.applicability_source_note is None
        ):
            raise ValueError("model applicability domain requires a source note")
        if (
            self.applicability_source_note is not None
            and not self.applicability_source_note
        ):
            raise ValueError("model applicability source note cannot be empty")
        return self


class EnvelopeRequest(FrozenContract):
    model_id: Literal["SM-ENV-001"] = "SM-ENV-001"
    model_version: Version = "1.0.0"
    study_domain: TemperatureDomain
    load_mode: Literal["frozen"] = "frozen"
    enabled_constraints: tuple[EnvelopeConstraint, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_constraints(self) -> "EnvelopeRequest":
        if len(set(self.enabled_constraints)) != len(self.enabled_constraints):
            raise ValueError("envelope constraints must be unique")
        return self
