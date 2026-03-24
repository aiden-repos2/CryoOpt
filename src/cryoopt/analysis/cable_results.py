"""Convert evaluated cables into durable cable-scoped results."""

from cryoopt.analysis.results import EvaluatedCable
from cryoopt.contracts.cable_results import CableAssemblyResult, CableTradeResult
from cryoopt.contracts.contributions import Contribution
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus

_APPLICABILITY_ORDER = {
    ApplicabilityStatus.APPLICABLE: 0,
    ApplicabilityStatus.SCREENING_ONLY: 1,
    ApplicabilityStatus.OUT_OF_DOMAIN: 2,
}
_EVIDENCE_ORDER = {
    EvidenceStatus.NOT_ASSESSED: 0,
    EvidenceStatus.UNREVIEWED: 1,
    EvidenceStatus.VERIFIED: 2,
    EvidenceStatus.VALIDATED: 3,
}


def build_cable_result(
    evaluated: EvaluatedCable,
    contributions: tuple[Contribution, ...],
) -> CableAssemblyResult:
    cable = evaluated.inputs
    owned = tuple(item for item in contributions if item.owner_id == cable.cable_id)
    if not owned:
        raise ValueError("evaluated cable requires its segment contributions")
    contribution_ids = tuple(sorted(item.contribution_id for item in owned))
    applicability = max(
        (item.applicability_status for item in owned),
        key=lambda value: _APPLICABILITY_ORDER[value],
    )
    evidence = min(
        (item.evidence_status for item in owned),
        key=lambda value: _EVIDENCE_ORDER[value],
    )
    if evaluated.result is None:
        codes = tuple(
            sorted({code for item in owned for code in item.diagnostic_codes})
        )
        return CableAssemblyResult(
            cable_id=cable.cable_id,
            model_version=cable.model_version,
            contribution_ids=contribution_ids,
            calculation_status=CalculationStatus.INCOMPLETE,
            applicability_status=applicability,
            evidence_status=evidence,
            trade=None,
            diagnostic_codes=codes,
        )

    result = evaluated.result
    rf_power = result.rf_power
    codes = tuple(sorted(set(result.diagnostic_codes)))
    return CableAssemblyResult(
        cable_id=cable.cable_id,
        model_version=cable.model_version,
        contribution_ids=contribution_ids,
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=applicability,
        evidence_status=evidence,
        trade=CableTradeResult(
            mass_kg=result.mass_kg,
            delay_s=result.delay_s,
            attenuation_db=result.attenuation_db,
            attenuation_basis=result.attenuation_basis,
            input_power_w=rf_power.input_power_w if rf_power is not None else None,
            output_power_w=rf_power.output_power_w if rf_power is not None else None,
            lost_power_w=rf_power.lost_power_w if rf_power is not None else None,
            diagnostic_codes=codes,
        ),
        diagnostic_codes=codes,
    )


def build_cable_results(
    evaluated: tuple[EvaluatedCable, ...],
    contributions: tuple[Contribution, ...],
) -> tuple[CableAssemblyResult, ...]:
    return tuple(
        build_cable_result(item, contributions)
        for item in sorted(evaluated, key=lambda value: value.inputs.cable_id)
    )
