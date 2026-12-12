"""Evaluate declared response families against one system-specific dataset."""

from typing import Literal

from cryoopt.contracts.response_datasets import (
    MxcResponseDataset,
    PlateResponseDataset,
)
from cryoopt.contracts.study_fit import FitCriterion, FitFamily, ResponseFitRequest
from cryoopt.contracts.study_results import (
    CandidateFitResult,
    FitPrediction,
    FitStudyResult,
    PackageOutcome,
)
from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.response_fit import fit_mxc_response, fit_plate_response
from cryoopt.physics.response_fit_types import (
    MxcDomain,
    MxcFamily,
    MxcObservation,
    PlateDomain,
    PlateFamily,
    PlateObservation,
    ResponseContext,
    ResponseFit,
)
from cryoopt.units import UnitConversionError, absolute_temperature_k, to_si

_PLATE_FAMILIES: dict[str, PlateFamily] = {
    "plate_isolated_50": "isolated_50",
    "plate_isolated_4": "isolated_4",
    "plate_additive": "additive",
    "plate_bilinear": "bilinear",
}
_MXC_FAMILIES: dict[str, MxcFamily] = {
    "mxc_affine": "affine",
    "mxc_sqrt": "square_root",
}


def evaluate_fit_study(
    request: ResponseFitRequest,
    dataset: PlateResponseDataset | MxcResponseDataset,
) -> FitStudyResult:
    """Fit calibration points once per family; score holdouts without refitting."""
    if request.dataset_id != dataset.dataset_id:
        raise ValueError("fit request and supplied dataset IDs differ")
    request.check_acceptance(dataset)
    context = ResponseContext(
        dataset_id=dataset.dataset_id,
        dataset_version=dataset.dataset_version,
        installation_id=dataset.installation_id,
        operating_configuration_id=dataset.operating_configuration_id,
        operating_state_id=dataset.operating_state_id,
        target_stage_id=dataset.target_stage_id,
        load_reference=dataset.load_reference,
        load_zero_reference=dataset.load_zero_reference,
        held_constant_conditions=dataset.held_constant_conditions,
    )
    try:
        domain_si = _domain_si(dataset)
        candidates = tuple(
            _fit_family(family, dataset, context)
            for family in request.candidate_families
        )
    except UnitConversionError as error:
        domain_si = {}
        candidates = tuple(
            CandidateFitResult(
                family=family,
                outcome=PackageOutcome(
                    state="failed", reason=f"FIT_UNIT_INVALID: {error.reason}"
                ),
            )
            for family in request.candidate_families
        )
    succeeded = tuple(item for item in candidates if item.outcome.state == "available")
    outcome = PackageOutcome(
        state="available" if succeeded else "failed",
        reason=(
            "Some candidate models could not be fitted."
            if succeeded and len(succeeded) != len(candidates)
            else "No candidate model could be fitted."
            if not succeeded
            else None
        ),
    )
    return FitStudyResult(
        outcome=outcome,
        model_id=request.model_id,
        model_version=request.model_version,
        dataset_id=dataset.dataset_id,
        dataset_version=dataset.dataset_version,
        installation_id=dataset.installation_id,
        operating_configuration_id=dataset.operating_configuration_id,
        operating_state_id=dataset.operating_state_id,
        target_stage_id=dataset.target_stage_id,
        load_reference=dataset.load_reference,
        load_zero_reference=dataset.load_zero_reference,
        declared_domain_si=domain_si,
        candidates=candidates,
        accepted_family=(
            request.candidate_families[0] if request.accepted_input_hash else None
        ),
        intended_use=request.criterion.intended_use if request.criterion else None,
        predeclared_holdout_threshold_status=_holdout_threshold_status(
            request.criterion, candidates
        ),
    )


def _domain_si(
    dataset: PlateResponseDataset | MxcResponseDataset,
) -> dict[str, float]:
    if isinstance(dataset, PlateResponseDataset):
        return {
            "q50_min_w": to_si(float(dataset.domain.q50_min), dataset.q50_unit, "W"),
            "q50_max_w": to_si(float(dataset.domain.q50_max), dataset.q50_unit, "W"),
            "q4_min_w": to_si(float(dataset.domain.q4_min), dataset.q4_unit, "W"),
            "q4_max_w": to_si(float(dataset.domain.q4_max), dataset.q4_unit, "W"),
        }
    return {
        "power_min_w": to_si(float(dataset.domain.power_min), dataset.power_unit, "W"),
        "power_max_w": to_si(float(dataset.domain.power_max), dataset.power_unit, "W"),
    }


def _fit_family(
    family: FitFamily,
    dataset: PlateResponseDataset | MxcResponseDataset,
    context: ResponseContext,
) -> CandidateFitResult:
    try:
        if isinstance(dataset, PlateResponseDataset):
            selected = _PLATE_FAMILIES.get(family)
            if selected is None:
                raise ModelInputError(
                    "FIT_FAMILY_INVALID", "plate dataset needs plate family"
                )
            result = fit_plate_response(
                tuple(
                    PlateObservation(
                        point.point_id,
                        to_si(float(point.q50), dataset.q50_unit, "W"),
                        to_si(float(point.q4), dataset.q4_unit, "W"),
                        absolute_temperature_k(
                            float(point.temperature), dataset.temperature_unit
                        ),
                        point.role,
                    )
                    for point in dataset.points
                ),
                selected,
                PlateDomain(
                    to_si(float(dataset.domain.q50_min), dataset.q50_unit, "W"),
                    to_si(float(dataset.domain.q50_max), dataset.q50_unit, "W"),
                    to_si(float(dataset.domain.q4_min), dataset.q4_unit, "W"),
                    to_si(float(dataset.domain.q4_max), dataset.q4_unit, "W"),
                ),
                context,
            )
        else:
            selected_mxc = _MXC_FAMILIES.get(family)
            if selected_mxc is None:
                raise ModelInputError(
                    "FIT_FAMILY_INVALID", "MXC dataset needs MXC family"
                )
            result = fit_mxc_response(
                tuple(
                    MxcObservation(
                        point.point_id,
                        to_si(float(point.applied_power), dataset.power_unit, "W"),
                        absolute_temperature_k(
                            float(point.temperature), dataset.temperature_unit
                        ),
                        point.role,
                    )
                    for point in dataset.points
                ),
                selected_mxc,
                MxcDomain(
                    to_si(float(dataset.domain.power_min), dataset.power_unit, "W"),
                    to_si(float(dataset.domain.power_max), dataset.power_unit, "W"),
                ),
                context,
            )
    except ModelInputError as error:
        return CandidateFitResult(
            family=family,
            outcome=PackageOutcome(state="failed", reason=f"{error.code}: {error}"),
        )
    return _record_candidate(family, result)


def _record_candidate(family: FitFamily, result: ResponseFit) -> CandidateFitResult:
    holdout = result.holdout_scores
    return CandidateFitResult(
        family=family,
        outcome=PackageOutcome(state="available"),
        coefficients={item.name: item.value for item in result.coefficients},
        coefficient_units={item.name: item.unit for item in result.coefficients},
        calibration_ids=result.calibration_ids,
        holdout_ids=result.holdout_ids,
        predictions=tuple(
            FitPrediction(
                point_id=item.point_id,
                observed_temperature_k=item.observed_k,
                predicted_temperature_k=item.predicted_k,
                residual_k=item.residual_k,
                role=item.role,
            )
            for item in result.predictions
        ),
        calibration_rmse_k=result.calibration_scores.rmse_k,
        holdout_mae_k=holdout.mae_k if holdout else None,
        holdout_rmse_k=holdout.rmse_k if holdout else None,
        holdout_max_error_k=holdout.max_error_k if holdout else None,
    )


def _holdout_threshold_status(
    criterion: FitCriterion | None,
    candidates: tuple[CandidateFitResult, ...],
) -> Literal["met", "not_met", "indeterminate"] | None:
    if criterion is None:
        return None
    if not criterion.declared_before_evaluation:
        return "indeterminate"
    tolerance_k = criterion.tolerance.to_si("K")
    scores = tuple(_heldout_metric(item, criterion.metric) for item in candidates)
    if any(score is not None and score <= tolerance_k for score in scores):
        return "met"
    if all(score is not None and score > tolerance_k for score in scores):
        return "not_met"
    return "indeterminate"


def _heldout_metric(candidate: CandidateFitResult, metric: str) -> float | None:
    if candidate.outcome.state != "available":
        return None
    if metric == "mae":
        return candidate.holdout_mae_k
    if metric == "rmse":
        return candidate.holdout_rmse_k
    return candidate.holdout_max_error_k


__all__ = ["evaluate_fit_study"]
