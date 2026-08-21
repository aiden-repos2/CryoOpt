"""System-specific response fit conversion, holdout checks and status."""

import pytest

from cryoopt.application.study_fit import evaluate_fit_study
from cryoopt.contracts.quantities import QuantityValue
from cryoopt.contracts.response_datasets import (
    MxcLoadDomain,
    MxcResponseDataset,
    MxcResponsePoint,
    PlateLoadDomain,
    PlateResponseDataset,
    PlateResponsePoint,
)
from cryoopt.contracts.study_fit import FitCriterion, ResponseFitRequest


def _plate_dataset(*, holdout_temperature: float = 4.035) -> PlateResponseDataset:
    points = (
        PlateResponsePoint(
            point_id="p0", role="calibration", q50=0.0, q4=0.0, temperature=4.0
        ),
        PlateResponsePoint(
            point_id="p1", role="calibration", q50=2.0, q4=0.0, temperature=4.02
        ),
        PlateResponsePoint(
            point_id="p2", role="calibration", q50=0.0, q4=1.0, temperature=4.03
        ),
        PlateResponsePoint(
            point_id="p3", role="calibration", q50=2.0, q4=1.0, temperature=4.05
        ),
        PlateResponsePoint(
            point_id="held",
            role="holdout",
            q50=0.5,
            q4=1.0,
            temperature=holdout_temperature,
        ),
    )
    return PlateResponseDataset(
        dataset_id="plate-data",
        dataset_version="1.0.0",
        installation_id="fridge-a",
        operating_configuration_id="two-pt",
        operating_state_id="circulation-off",
        target_stage_id="stage-4k",
        load_reference="applied_incremental",
        load_zero_reference="heater-off with background already present",
        temperature_unit="K",
        source_note="Synthetic data",
        q50_unit="W",
        q4_unit="W",
        domain=PlateLoadDomain(q50_min=0.0, q50_max=2.0, q4_min=0.0, q4_max=1.0),
        points=points,
    )


def _mxc_dataset() -> MxcResponseDataset:
    return MxcResponseDataset(
        dataset_id="mxc-data",
        dataset_version="2.0.0",
        installation_id="fridge-b",
        operating_configuration_id="flow-set",
        operating_state_id="still-on",
        target_stage_id="mxc",
        load_reference="applied_incremental",
        load_zero_reference="heater-off baseline includes all parasitic loads",
        temperature_unit="mK",
        source_note="Synthetic data",
        power_unit="uW",
        domain=MxcLoadDomain(power_min=0.0, power_max=10.0),
        points=(
            MxcResponsePoint(
                point_id="m0", role="calibration", applied_power=0.0, temperature=10.0
            ),
            MxcResponsePoint(
                point_id="m1", role="calibration", applied_power=10.0, temperature=20.0
            ),
            MxcResponsePoint(
                point_id="held", role="holdout", applied_power=5.0, temperature=15.5
            ),
        ),
    )


def _criterion(tolerance_k: float, *, prior: bool = True) -> FitCriterion:
    return FitCriterion(
        intended_use="Predict source installation within the measured load domain.",
        metric="rmse",
        tolerance=QuantityValue(value=tolerance_k, unit="K"),
        declared_before_evaluation=prior,
        source_note="Declared test fixture",
    )


def test_plate_result_preserves_point_roles_and_declared_criterion() -> None:
    dataset = _plate_dataset()
    request = ResponseFitRequest(
        dataset_id=dataset.dataset_id,
        candidate_families=("plate_additive", "plate_bilinear"),
        criterion=_criterion(1e-9),
    )

    result = evaluate_fit_study(request, dataset)

    assert result.outcome.state == "available"
    assert result.predeclared_holdout_threshold_status == "met"
    assert result.dataset_id == dataset.dataset_id
    assert result.dataset_version == dataset.dataset_version
    assert result.operating_configuration_id == "two-pt"
    assert result.load_reference == "applied_incremental"
    assert result.load_zero_reference == dataset.load_zero_reference
    assert result.declared_domain_si["q50_max_w"] == 2.0
    for candidate in result.candidates:
        assert candidate.outcome.state == "available"
        assert candidate.calibration_ids == ("p0", "p1", "p2", "p3")
        assert candidate.holdout_ids == ("held",)
        assert candidate.holdout_rmse_k == pytest.approx(0.0, abs=1e-12)
        assert candidate.predictions[-1].role == "holdout"
        assert candidate.coefficient_units["a"] == "K"


def test_mxc_units_are_normalized_before_fitting_and_holdout_remains_independent() -> (
    None
):
    dataset = _mxc_dataset()
    request = ResponseFitRequest(
        dataset_id=dataset.dataset_id,
        candidate_families=("mxc_affine",),
        criterion=_criterion(0.0001),
    )

    result = evaluate_fit_study(request, dataset)

    candidate = result.candidates[0]
    assert candidate.coefficients["a"] == pytest.approx(0.01)
    assert candidate.coefficients["b"] == pytest.approx(1000.0)
    assert candidate.holdout_rmse_k == pytest.approx(0.0005)
    assert candidate.predictions[-1].observed_temperature_k == pytest.approx(0.0155)
    assert result.declared_domain_si["power_max_w"] == pytest.approx(10e-6)
    assert result.predeclared_holdout_threshold_status == "not_met"


def test_post_hoc_or_unavailable_holdout_is_indeterminate() -> None:
    dataset = _plate_dataset()
    exploratory = ResponseFitRequest(
        dataset_id=dataset.dataset_id,
        candidate_families=("plate_additive",),
    )
    assert (
        evaluate_fit_study(exploratory, dataset).predeclared_holdout_threshold_status
        is None
    )
    post_hoc = ResponseFitRequest(
        dataset_id=dataset.dataset_id,
        candidate_families=("plate_additive",),
        criterion=_criterion(0.001, prior=False),
    )
    assert (
        evaluate_fit_study(post_hoc, dataset).predeclared_holdout_threshold_status
        == "indeterminate"
    )

    no_holdout = dataset.model_copy(
        update={
            "points": tuple(
                point for point in dataset.points if point.role == "calibration"
            )
        }
    )
    declared = ResponseFitRequest(
        dataset_id=dataset.dataset_id,
        candidate_families=("plate_additive",),
        criterion=_criterion(0.001),
    )
    result = evaluate_fit_study(declared, no_holdout)
    assert result.candidates[0].holdout_rmse_k is None
    assert result.predeclared_holdout_threshold_status == "indeterminate"


def test_rank_failure_is_per_candidate_and_does_not_invent_a_score() -> None:
    dataset = _plate_dataset().model_copy(
        update={"points": _plate_dataset().points[:3] + _plate_dataset().points[-1:]}
    )
    request = ResponseFitRequest(
        dataset_id=dataset.dataset_id,
        candidate_families=("plate_isolated_50", "plate_bilinear"),
        criterion=_criterion(0.001),
    )

    result = evaluate_fit_study(request, dataset)

    assert result.outcome.state == "available"
    assert result.candidates[0].outcome.state == "available"
    assert result.candidates[1].outcome.state == "failed"
    assert result.candidates[1].holdout_rmse_k is None
    assert result.predeclared_holdout_threshold_status == "indeterminate"
