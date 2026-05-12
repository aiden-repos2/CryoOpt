"""Map cable segments and optional metrics to component outcomes."""

from itertools import pairwise

from cryoopt.analysis.capacity_accounting import capacity_accounting
from cryoopt.analysis.contribution_ids import contribution_id
from cryoopt.analysis.model_failures import applicability_for, diagnostic_for
from cryoopt.analysis.provenance import data_reference
from cryoopt.analysis.results import EvaluatedCable
from cryoopt.contracts.contributions import (
    Contribution,
    LedgerEntry,
    ResolvedDataReference,
)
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
from cryoopt.physics.errors import ModelInputError


def evaluate_cable_paths(
    cable: CableAssembly, nodes: dict[str, ThermalNode]
) -> tuple[tuple[Contribution, ...], EvaluatedCable, tuple[Diagnostic, ...]]:
    temperatures_k = {node_id: node.temperature_k for node_id, node in nodes.items()}
    data_references = (
        data_reference(cable.construction),
        *(
            data_reference(item.material)
            for item in cable.construction.constituents
        ),
    )
    try:
        result = evaluate_cable(cable, temperatures_k)
    except ModelInputError as error:
        diagnostic = diagnostic_for(
            error,
            object_id=cable.cable_id,
            path=f"/cable_assemblies/{cable.cable_id}",
        )
        contributions = _invalid_segments(cable, nodes, data_references, error)
        return contributions, EvaluatedCable(cable, None), (diagnostic,)
    contributions = tuple(
        Contribution(
            contribution_id=contribution_id(
                cable.cable_id, "segment", f"{segment.segment_index:03d}"
            ),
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


def _invalid_segments(
    cable: CableAssembly,
    nodes: dict[str, ThermalNode],
    data_references: tuple[ResolvedDataReference, ...],
    error: ModelInputError,
) -> tuple[Contribution, ...]:
    contributions: list[Contribution] = []
    for index, (left, right) in enumerate(pairwise(cable.anchors), start=1):
        endpoints: tuple[str, ...] = (left.node_id, right.node_id)
        if left.node_id in nodes and right.node_id in nodes:
            endpoints = tuple(
                node_id
                for _, node_id in sorted(
                    (
                        (nodes[left.node_id].temperature_k, left.node_id),
                        (nodes[right.node_id].temperature_k, right.node_id),
                    ),
                    reverse=True,
                )
            )
        accounting_nodes = tuple(
            nodes[node_id] for node_id in endpoints if node_id in nodes
        )
        contributions.append(
            Contribution(
                contribution_id=contribution_id(
                    cable.cable_id, "segment", f"{index:03d}"
                ),
                owner_id=cable.cable_id,
                requirement=RequirementClass.REQUIRED,
                status=ContributionStatus.INVALID,
                model_id=cable.model_id,
                model_version=cable.model_version,
                data_references=data_references,
                endpoint_node_ids=endpoints,
                capacity_accounting=capacity_accounting(
                    cable.cable_id, accounting_nodes
                ),
                applicability_status=applicability_for(error),
                evidence_status=EvidenceStatus.NOT_ASSESSED,
                diagnostic_codes=(error.code,),
            )
        )
    return tuple(contributions)
