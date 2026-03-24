"""Cable-scoped thermal and optional trade-study results."""

from typing import Literal

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.diagnostics import DiagnosticCode
from cryoopt.contracts.identifiers import Identifier, Version
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus


class CableTradeResult(FrozenContract):
    mass_kg: FiniteFloat | None = Field(default=None, ge=0.0)
    delay_s: FiniteFloat | None = Field(default=None, ge=0.0)
    attenuation_db: FiniteFloat | None = Field(default=None, ge=0.0)
    attenuation_basis: Literal["reference_condition_estimate"] | None = None
    input_power_w: FiniteFloat | None = Field(default=None, ge=0.0)
    output_power_w: FiniteFloat | None = Field(default=None, ge=0.0)
    lost_power_w: FiniteFloat | None = Field(default=None, ge=0.0)
    diagnostic_codes: tuple[DiagnosticCode, ...] = ()

    @model_validator(mode="after")
    def validate_optional_metrics(self) -> "CableTradeResult":
        if (self.attenuation_db is None) != (self.attenuation_basis is None):
            raise ValueError("attenuation value and basis must appear together")
        rf_values = (self.input_power_w, self.output_power_w, self.lost_power_w)
        if any(value is not None for value in rf_values) != all(
            value is not None for value in rf_values
        ):
            raise ValueError("RF power values must appear together")
        if self.diagnostic_codes != tuple(sorted(set(self.diagnostic_codes))):
            raise ValueError("cable trade diagnostics must be unique and ordered")
        return self


class CableAssemblyResult(FrozenContract):
    cable_id: Identifier
    model_id: Literal["SM-CBL-001"] = "SM-CBL-001"
    model_version: Version
    contribution_ids: tuple[Identifier, ...] = Field(min_length=1)
    calculation_status: CalculationStatus
    applicability_status: ApplicabilityStatus
    evidence_status: EvidenceStatus
    trade: CableTradeResult | None
    diagnostic_codes: tuple[DiagnosticCode, ...] = ()

    @model_validator(mode="after")
    def validate_result_state(self) -> "CableAssemblyResult":
        if self.contribution_ids != tuple(sorted(set(self.contribution_ids))):
            raise ValueError("cable contribution IDs must be unique and ordered")
        if self.diagnostic_codes != tuple(sorted(set(self.diagnostic_codes))):
            raise ValueError("cable diagnostics must be unique and ordered")
        is_complete = self.calculation_status is CalculationStatus.COMPLETE
        if is_complete != (self.trade is not None):
            raise ValueError("only complete cable results contain trade metrics")
        if not is_complete and not self.diagnostic_codes:
            raise ValueError("incomplete cable results require a diagnostic")
        if self.trade is not None and (
            self.trade.diagnostic_codes != self.diagnostic_codes
        ):
            raise ValueError("complete cable diagnostics must match trade diagnostics")
        return self
