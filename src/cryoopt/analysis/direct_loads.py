"""Map fixed and electrical inputs to local contribution records."""

import math

from cryoopt.analysis.capacity_accounting import capacity_accounting
from cryoopt.analysis.contribution_ids import contribution_id
from cryoopt.analysis.model_failures import diagnostic_for
from cryoopt.contracts.contributions import (
    AuthoredSourceReference,
    Contribution,
    LedgerEntry,
)
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.heat_sources import OriginKind as ContractOriginKind
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    ContributionStatus,
    RequirementClass,
)
from cryoopt.domain.sources import (
    CountedEmpiricalHeatSource,
    DcI2RSource,
    DcViSource,
    EmpiricalHeatSource,
    FixedHeatSource,
    HeatSource,
    MeasuredRealPowerSource,
)
from cryoopt.domain.system import ThermalNode
from cryoopt.physics.counted_load import counted_heat_w
from cryoopt.physics.electrical import electrical_power_w
from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.fixed_load import fixed_heat_w
from cryoopt.validation_limits import FRACTION_SUM_ABS_TOLERANCE

ElectricalSource = DcI2RSource | DcViSource | MeasuredRealPowerSource


def evaluate_direct_load(
    source: HeatSource, nodes: dict[str, ThermalNode]
) -> tuple[tuple[Contribution, ...], tuple[Diagnostic, ...]]:
    if isinstance(source, CountedEmpiricalHeatSource):
        return _evaluate_counted(source, nodes)
    if isinstance(source, (FixedHeatSource, EmpiricalHeatSource)):
        return _evaluate_fixed(source, nodes)
    return _evaluate_electrical(source, nodes)


def _evaluate_fixed(
    source: FixedHeatSource | EmpiricalHeatSource,
    nodes: dict[str, ThermalNode],
) -> tuple[tuple[Contribution, ...], tuple[Diagnostic, ...]]:
    try:
        heat_w = fixed_heat_w(source.power_w)
    except ModelInputError as error:
        diagnostic = diagnostic_for(
            error, object_id=source.source_id, path=f"/heat_sources/{source.source_id}"
        )
        return (
            _invalid_local(source, source.receiving_stage_id, error.code, nodes),
        ), (diagnostic,)
    return (
        _valid_local(
            source,
            source.receiving_stage_id,
            heat_w,
            contribution_id(source.source_id, "fixed"),
            nodes,
        ),
    ), ()


def _evaluate_counted(
    source: CountedEmpiricalHeatSource,
    nodes: dict[str, ThermalNode],
) -> tuple[tuple[Contribution, ...], tuple[Diagnostic, ...]]:
    try:
        heat_w = counted_heat_w(source.power_per_line_w, source.count)
    except ModelInputError as error:
        diagnostic = diagnostic_for(
            error, object_id=source.source_id, path=f"/heat_sources/{source.source_id}"
        )
        return (
            _invalid_local(source, source.receiving_stage_id, error.code, nodes),
        ), (diagnostic,)
    return (
        _valid_local(
            source,
            source.receiving_stage_id,
            heat_w,
            contribution_id(source.source_id, "counted"),
            nodes,
        ),
    ), ()


def _evaluate_electrical(
    source: ElectricalSource,
    nodes: dict[str, ThermalNode],
) -> tuple[tuple[Contribution, ...], tuple[Diagnostic, ...]]:
    try:
        _validate_deposition(source)
        total_w = electrical_power_w(source)
    except ModelInputError as error:
        diagnostic = diagnostic_for(
            error, object_id=source.source_id, path=f"/heat_sources/{source.source_id}"
        )
        contributions = tuple(
            _invalid_local(source, item.stage_id, error.code, nodes)
            for item in source.deposition
        )
        return contributions, (diagnostic,)
    contributions = tuple(
        _valid_local(
            source,
            item.stage_id,
            total_w * item.fraction,
            contribution_id(source.source_id, "electrical", item.stage_id),
            nodes,
        )
        for item in source.deposition
    )
    return contributions, ()


def _validate_deposition(source: ElectricalSource) -> None:
    fractions = tuple(item.fraction for item in source.deposition)
    if not fractions or any(
        not math.isfinite(item) or item < 0.0 for item in fractions
    ):
        raise ModelInputError(
            "ELC_DEPOSITION_SUM_INVALID", "deposition fractions are invalid"
        )
    if abs(math.fsum(fractions) - 1.0) > FRACTION_SUM_ABS_TOLERANCE:
        raise ModelInputError(
            "ELC_DEPOSITION_SUM_INVALID", "deposition fractions must sum to one"
        )


def _valid_local(
    source: HeatSource,
    stage_id: str,
    heat_w: float,
    contribution_id: str,
    nodes: dict[str, ThermalNode],
) -> Contribution:
    return Contribution(
        contribution_id=contribution_id,
        owner_id=source.source_id,
        requirement=RequirementClass.REQUIRED,
        status=ContributionStatus.VALID,
        model_id=source.model_id,
        model_version=source.model_version,
        authored_source=_source_reference(source),
        receiving_stage_id=stage_id,
        heat_current_w=heat_w,
        ledger_entries=(LedgerEntry(node_id=stage_id, signed_heat_w=heat_w),),
        capacity_accounting=capacity_accounting(source.source_id, (nodes[stage_id],)),
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.NOT_ASSESSED,
    )


def _invalid_local(
    source: HeatSource,
    stage_id: str,
    code: str,
    nodes: dict[str, ThermalNode],
) -> Contribution:
    if isinstance(source, CountedEmpiricalHeatSource):
        identifier = contribution_id(source.source_id, "counted")
    elif isinstance(source, (FixedHeatSource, EmpiricalHeatSource)):
        identifier = contribution_id(source.source_id, "fixed")
    else:
        identifier = contribution_id(source.source_id, "electrical", stage_id)
    return Contribution(
        contribution_id=identifier,
        owner_id=source.source_id,
        requirement=RequirementClass.REQUIRED,
        status=ContributionStatus.INVALID,
        model_id=source.model_id,
        model_version=source.model_version,
        authored_source=_source_reference(source),
        receiving_stage_id=stage_id,
        capacity_accounting=capacity_accounting(source.source_id, (nodes[stage_id],)),
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.NOT_ASSESSED,
        diagnostic_codes=(code,),
    )


def _source_reference(source: HeatSource) -> AuthoredSourceReference:
    conditions = (
        source.validity_conditions
        if isinstance(source, (EmpiricalHeatSource, CountedEmpiricalHeatSource))
        else ()
    )
    return AuthoredSourceReference(
        origin_kind=ContractOriginKind(source.origin_kind.value),
        source_note=source.source_note,
        validity_conditions=conditions,
    )
