"""Map passive-path kernels to signed contribution records."""

from cryoopt.analysis.capacity_accounting import capacity_accounting
from cryoopt.analysis.contribution_ids import contribution_id
from cryoopt.analysis.model_failures import applicability_for, diagnostic_for
from cryoopt.analysis.provenance import data_reference
from cryoopt.contracts.contributions import (
    Contribution,
    LedgerEntry,
)
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import (
    ApplicabilityStatus,
    ContributionStatus,
    RequirementClass,
)
from cryoopt.domain.paths import ConductiveSupport, ThermalPath
from cryoopt.domain.system import ThermalNode
from cryoopt.physics.conduction import conductive_heat_w
from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.radiation import radiative_heat_w


def evaluate_passive_path(
    path: ThermalPath,
    nodes: dict[str, ThermalNode],
) -> tuple[Contribution, tuple[Diagnostic, ...]]:
    node_a = nodes[path.node_a]
    node_b = nodes[path.node_b]
    hot, cold = (
        (node_a, node_b)
        if node_a.temperature_k > node_b.temperature_k
        else (node_b, node_a)
    )
    data = (
        data_reference(path.material)
        if isinstance(path, ConductiveSupport)
        else data_reference(path.evidence)
    )
    try:
        heat_w = _heat_w(path, node_a.temperature_k, node_b.temperature_k)
    except ModelInputError as error:
        diagnostic = diagnostic_for(
            error, object_id=path.path_id, path=f"/thermal_paths/{path.path_id}"
        )
        return (
            Contribution(
                contribution_id=_contribution_id(path),
                owner_id=path.path_id,
                requirement=RequirementClass.REQUIRED,
                status=ContributionStatus.INVALID,
                model_id=path.model_id,
                model_version=path.model_version,
                data_references=(data,),
                endpoint_node_ids=(hot.node_id, cold.node_id),
                applicability_status=applicability_for(error),
                evidence_status=EvidenceStatus.NOT_ASSESSED,
                diagnostic_codes=(error.code,),
            ),
            (diagnostic,),
        )
    contribution = Contribution(
        contribution_id=_contribution_id(path),
        owner_id=path.path_id,
        requirement=RequirementClass.REQUIRED,
        status=ContributionStatus.VALID,
        model_id=path.model_id,
        model_version=path.model_version,
        data_references=(data,),
        endpoint_node_ids=(hot.node_id, cold.node_id),
        heat_current_w=heat_w,
        ledger_entries=(
            LedgerEntry(node_id=hot.node_id, signed_heat_w=-heat_w),
            LedgerEntry(node_id=cold.node_id, signed_heat_w=heat_w),
        ),
        capacity_accounting=capacity_accounting(path.path_id, (hot, cold)),
        applicability_status=ApplicabilityStatus.APPLICABLE,
        evidence_status=EvidenceStatus.NOT_ASSESSED,
    )
    return contribution, ()


def _heat_w(path: ThermalPath, temperature_a_k: float, temperature_b_k: float) -> float:
    if isinstance(path, ConductiveSupport):
        return conductive_heat_w(
            temperature_a_k,
            temperature_b_k,
            path.length_m,
            path.area_m2,
            path.count,
            path.material.curve,
        )
    return radiative_heat_w(
        temperature_a_k,
        temperature_b_k,
        path.surface_a.area_m2,
        path.surface_b.area_m2,
        path.surface_a.emissivity,
        path.surface_b.emissivity,
        path.view_factor_a_to_b,
    )


def _contribution_id(path: ThermalPath) -> str:
    suffix = "conduction" if isinstance(path, ConductiveSupport) else "radiation"
    return contribution_id(path.path_id, suffix)
