"""Typed contribution and optional cable-trade result records."""

from pydantic import Field, FiniteFloat, model_validator

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.capacity import AccountingClass
from cryoopt.contracts.catalog import ConditionText
from cryoopt.contracts.diagnostics import DiagnosticCode
from cryoopt.contracts.heat_sources import OriginKind
from cryoopt.contracts.identifiers import Identifier, ModelId, Sha256Digest, Version
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    ContributionStatus,
    RequirementClass,
)


class ResolvedDataReference(FrozenContract):
    catalog_id: Identifier | None = None
    record_id: Identifier
    record_version: Version
    content_hash: Sha256Digest


class AuthoredSourceReference(FrozenContract):
    origin_kind: OriginKind
    source_note: str = Field(min_length=1, max_length=1000)
    validity_conditions: tuple[ConditionText, ...] = ()


class LedgerEntry(FrozenContract):
    node_id: Identifier
    signed_heat_w: FiniteFloat


class CapacityAccountingEntry(FrozenContract):
    stage_id: Identifier
    accounting_class: AccountingClass


class CableTradeMetrics(FrozenContract):
    mass_kg: FiniteFloat | None = Field(default=None, ge=0.0)
    delay_s: FiniteFloat | None = Field(default=None, ge=0.0)
    attenuation_db: FiniteFloat | None = Field(default=None, ge=0.0)
    input_power_w: FiniteFloat | None = Field(default=None, ge=0.0)
    output_power_w: FiniteFloat | None = Field(default=None, ge=0.0)
    lost_power_w: FiniteFloat | None = Field(default=None, ge=0.0)
    diagnostic_codes: tuple[DiagnosticCode, ...] = ()


class Contribution(FrozenContract):
    contribution_id: Identifier
    owner_id: Identifier
    requirement: RequirementClass
    status: ContributionStatus
    model_id: ModelId
    model_version: Version
    data_references: tuple[ResolvedDataReference, ...] = ()
    authored_source: AuthoredSourceReference | None = None
    endpoint_node_ids: tuple[Identifier, ...] = Field(default=(), max_length=2)
    receiving_stage_id: Identifier | None = None
    heat_current_w: FiniteFloat | None = Field(default=None, ge=0.0)
    ledger_entries: tuple[LedgerEntry, ...] = ()
    capacity_accounting: tuple[CapacityAccountingEntry, ...] = ()
    cable_metrics: CableTradeMetrics | None = None
    applicability_status: ApplicabilityStatus
    evidence_status: EvidenceStatus
    diagnostic_codes: tuple[DiagnosticCode, ...] = ()

    @model_validator(mode="after")
    def validate_status_payload(self) -> "Contribution":
        if not self.data_references and self.authored_source is None:
            raise ValueError("contribution requires data or authored-source provenance")
        has_value = self.heat_current_w is not None and bool(self.ledger_entries)
        if (self.status is ContributionStatus.VALID) != has_value:
            raise ValueError("only valid contributions contain heat and ledger values")
        if (
            self.status is ContributionStatus.UNAVAILABLE_OPTIONAL
            and self.requirement is not RequirementClass.OPTIONAL
        ):
            raise ValueError("unavailable-optional contributions must be optional")
        if self.status is not ContributionStatus.VALID and not self.diagnostic_codes:
            raise ValueError("non-valid contributions require a diagnostic code")
        has_endpoints = bool(self.endpoint_node_ids)
        has_receiver = self.receiving_stage_id is not None
        if has_endpoints == has_receiver or (
            has_endpoints and len(self.endpoint_node_ids) != 2
        ):
            raise ValueError("contribution must identify one path or receiving stage")
        if len(set(self.endpoint_node_ids)) != len(self.endpoint_node_ids):
            raise ValueError("contribution path endpoints must be distinct")
        ledger_nodes = [entry.node_id for entry in self.ledger_entries]
        if len(set(ledger_nodes)) != len(ledger_nodes):
            raise ValueError("contribution ledger nodes must be unique")
        if self.status is ContributionStatus.VALID:
            expected_nodes = (
                set(self.endpoint_node_ids)
                if self.endpoint_node_ids
                else {self.receiving_stage_id}
            )
            if set(ledger_nodes) != expected_nodes:
                raise ValueError("valid ledger nodes must match contribution location")
            assert self.heat_current_w is not None
            ledger = {
                entry.node_id: entry.signed_heat_w for entry in self.ledger_entries
            }
            if self.endpoint_node_ids:
                hot_id, cold_id = self.endpoint_node_ids
                expected_ledger = {
                    hot_id: -self.heat_current_w,
                    cold_id: self.heat_current_w,
                }
            else:
                assert self.receiving_stage_id is not None
                expected_ledger = {self.receiving_stage_id: self.heat_current_w}
            if ledger != expected_ledger:
                raise ValueError("ledger values must match the contribution heat")
        return self
