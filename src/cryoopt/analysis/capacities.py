"""Evaluate prescribed-temperature stage capacity records."""

from cryoopt.analysis.model_failures import applicability_for, diagnostic_for
from cryoopt.analysis.provenance import data_reference
from cryoopt.analysis.results import StageCapacityEvaluation
from cryoopt.contracts.diagnostics import Diagnostic, Severity
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.contracts.status import ApplicabilityStatus, CalculationStatus
from cryoopt.domain.system import ThermalNode
from cryoopt.physics.capacity import evaluate_capacity_w
from cryoopt.physics.errors import ModelInputError


def evaluate_stage_capacity(
    stage: ThermalNode,
) -> tuple[StageCapacityEvaluation | None, tuple[Diagnostic, ...]]:
    selection = stage.capacity
    if selection is None:
        return None, ()
    record = selection.record
    reference = data_reference(record)
    try:
        capacity_w = evaluate_capacity_w(record.curve, stage.temperature_k)
    except ModelInputError as error:
        diagnostic = diagnostic_for(
            error, object_id=stage.node_id, path=f"/nodes/{stage.node_id}/capacity"
        )
        return StageCapacityEvaluation(
            stage_id=stage.node_id,
            model_id=selection.model_id,
            model_version=selection.model_version,
            operating_configuration_id=selection.operating_configuration_id,
            capacity_basis=record.capacity_basis,
            baseline_configuration_id=record.baseline_configuration_id,
            capacity_w=None,
            calculation_status=CalculationStatus.INCOMPLETE,
            applicability_status=applicability_for(error),
            evidence_status=EvidenceStatus.NOT_ASSESSED,
            data_reference=reference,
            diagnostic_codes=(error.code,),
        ), (diagnostic,)
    configurations_match = (
        selection.operating_configuration_id == record.baseline_configuration_id
    )
    applicability = (
        ApplicabilityStatus.APPLICABLE
        if configurations_match
        else ApplicabilityStatus.SCREENING_ONLY
    )
    diagnostic_codes = () if configurations_match else ("CAPACITY_SCREENING_ONLY",)
    result = StageCapacityEvaluation(
        stage_id=stage.node_id,
        model_id=selection.model_id,
        model_version=selection.model_version,
        operating_configuration_id=selection.operating_configuration_id,
        capacity_basis=record.capacity_basis,
        baseline_configuration_id=record.baseline_configuration_id,
        capacity_w=capacity_w,
        calculation_status=CalculationStatus.COMPLETE,
        applicability_status=applicability,
        evidence_status=EvidenceStatus.NOT_ASSESSED,
        data_reference=reference,
        diagnostic_codes=diagnostic_codes,
    )
    if configurations_match:
        return result, ()
    return result, (_screening_diagnostic(stage, selection.operating_configuration_id),)


def _screening_diagnostic(
    stage: ThermalNode, operating_configuration_id: str
) -> Diagnostic:
    assert stage.capacity is not None
    baseline_configuration_id = stage.capacity.record.baseline_configuration_id
    return Diagnostic(
        code="CAPACITY_SCREENING_ONLY",
        severity=Severity.WARNING,
        message=(
            "The selected capacity record describes a different operating "
            "configuration, so the result is limited to screening."
        ),
        path=f"/nodes/{stage.node_id}/capacity",
        object_id=stage.node_id,
        context={
            "operating_configuration_id": operating_configuration_id,
            "baseline_configuration_id": baseline_configuration_id,
        },
        remedy=(
            "Select a capacity record whose baseline configuration matches the "
            "modeled refrigerator configuration."
        ),
    )
