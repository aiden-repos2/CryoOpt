"""Map cable segments and optional metrics to component outcomes."""

from cryoopt.analysis.capacity_accounting import capacity_accounting
from cryoopt.analysis.provenance import data_reference
from cryoopt.analysis.results import EvaluatedCable
from cryoopt.contracts.contributions import Contribution, LedgerEntry
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    ContributionStatus,
    RequirementClass,
)
from cryoopt.domain.cables import CableAssembly
from cryoopt.domain.system import ThermalNode
from cryoopt.physics.cables import evaluate_cable


def evaluate_cable_paths(
    cable: CableAssembly, nodes: dict[str, ThermalNode]
) -> tuple[tuple[Contribution, ...], EvaluatedCable, tuple[Diagnostic, ...]]:
    temperatures_k = {node_id: node.temperature_k for node_id, node in nodes.items()}
    result = evaluate_cable(cable, temperatures_k)
    data_references = (
        data_reference(cable.construction),
        *(
            data_reference(item.material)
            for item in cable.construction.constituents
        ),
    )
    contributions = tuple(
        Contribution(
            contribution_id=f"{cable.cable_id}-segment-{segment.segment_index:03d}",
            owner_id=cable.cable_id,
            requirement=RequirementClass.REQUIRED,
            status=ContributionStatus.VALID,
            model_id=cable.model_id,
            model_version=cable.model_version,
            data_references=data_references,
            endpoint_node_ids=(segment.warm_node_id, segment.cold_node_id),
            heat_current_w=segment.heat_current_w,
            ledger_entries=(
                LedgerEntry(
                    node_id=segment.warm_node_id,
                    signed_heat_w=-segment.heat_current_w,
                ),
                LedgerEntry(
                    node_id=segment.cold_node_id,
                    signed_heat_w=segment.heat_current_w,
                ),
            ),
            capacity_accounting=capacity_accounting(
                cable.cable_id,
                (nodes[segment.warm_node_id], nodes[segment.cold_node_id]),
            ),
            applicability_status=ApplicabilityStatus.APPLICABLE,
            evidence_status=EvidenceStatus.NOT_ASSESSED,
        )
        for segment in result.segments
    )
    diagnostics = tuple(
        Diagnostic(
            code=code,
            severity=Severity.WARNING,
            message="An optional cable trade metric is unavailable.",
            path=f"/cable_assemblies/{cable.cable_id}",
            object_id=cable.cable_id,
            remedy="Provide the missing condition-specific cable property.",
        )
        for code in result.diagnostic_codes
    )
    return contributions, EvaluatedCable(cable, result), diagnostics
