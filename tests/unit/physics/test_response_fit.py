"""Known-temperature fits and failure boundaries for measured response data."""

from dataclasses import replace

import numpy as np
import pytest

from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.response_fit import fit_mxc_response, fit_plate_response
from cryoopt.physics.response_fit_types import (
    MxcDomain,
    MxcObservation,
    PlateDomain,
    PlateFamily,
    PlateObservation,
    ResponseContext,
)

SOURCE = ResponseContext(
    "dataset-1",
    "1.0",
    "installation-1",
    "two-heads",
    "no-flow",
    "stage-under-test",
    "applied_incremental",
    "heater-off includes background load",
)
PLATE_DOMAIN = PlateDomain(0.0, 50.0, 0.0, 4.0)


@pytest.mark.parametrize(
    ("family", "expected"),
    [
        ("isolated_50", (0.08, 0.001)),
        ("isolated_4", (0.08, 0.02)),
        ("additive", (0.08, 0.001, 0.02)),
        ("bilinear", (0.08, 0.001, 0.02, 0.0002)),
    ],
)
def test_plate_families_recover_known_coefficients_and_score_holdout(
    family: PlateFamily, expected: tuple[float, ...]
) -> None:
    def temperature(q50: float, q4: float) -> float:
        a, *terms = expected
        if family == "isolated_50":
            return a + terms[0] * q50
        if family == "isolated_4":
            return a + terms[0] * q4
        if family == "additive":
            return a + terms[0] * q50 + terms[1] * q4
        return a + terms[0] * q50 + terms[1] * q4 + terms[2] * q50 * q4

    corners = ((0.0, 0.0), (50.0, 0.0), (0.0, 4.0), (50.0, 4.0))
    points = (
        *(
            PlateObservation(str(i), q50, q4, temperature(q50, q4), "calibration")
            for i, (q50, q4) in enumerate(corners)
        ),
        PlateObservation("held", 25.0, 2.0, temperature(25.0, 2.0) + 0.01, "holdout"),
    )

    result = fit_plate_response(points, family, PLATE_DOMAIN, SOURCE)

    assert tuple(item.value for item in result.coefficients) == pytest.approx(expected)
    assert result.context == SOURCE
    assert result.domain == PLATE_DOMAIN
    assert result.calibration_ids == ("0", "1", "2", "3")
    assert result.holdout_ids == ("held",)
    assert result.calibration_scores.rmse_k == pytest.approx(0, abs=1e-12)
    assert result.holdout_scores is not None
    assert result.holdout_scores.rmse_k == pytest.approx(0.01)
    assert result.predictions[-1].residual_k == pytest.approx(0.01)


def test_plate_rank_failure_and_negative_domain_corner_are_rejected() -> None:
    same_loads = tuple(
        PlateObservation(str(i), 10.0, 1.0, 0.1 + i * 0.01, "calibration")
        for i in range(4)
    )
    with pytest.raises(ModelInputError, match="identify") as rank_error:
        fit_plate_response(same_loads, "bilinear", PLATE_DOMAIN, SOURCE)
    assert rank_error.value.code == "FIT_RANK_DEFICIENT"

    negative_corner = (
        PlateObservation("a", 0.0, 0.0, 0.01, "calibration"),
        PlateObservation("b", 10.0, 0.0, 0.02, "calibration"),
        PlateObservation("c", 0.0, 1.0, 0.02, "calibration"),
        PlateObservation("d", 10.0, 1.0, 0.01, "calibration"),
    )
    with pytest.raises(ModelInputError) as corner_error:
        fit_plate_response(negative_corner, "bilinear", PLATE_DOMAIN, SOURCE)
    assert corner_error.value.code == "FIT_PREDICTION_INVALID"


def test_mxc_affine_fit_keeps_applied_load_reference_and_excludes_holdout() -> None:
    points = (
        MxcObservation("low", 0.0, 0.01, "calibration"),
        MxcObservation("high", 10e-6, 0.02, "calibration"),
        MxcObservation("held", 5e-6, 0.025, "holdout"),
    )

    result = fit_mxc_response(points, "affine", MxcDomain(0.0, 10e-6), SOURCE)

    assert tuple(item.value for item in result.coefficients) == pytest.approx(
        (0.01, 1000.0)
    )
    assert result.context.load_reference == "applied_incremental"
    assert result.context.load_zero_reference == "heater-off includes background load"
    assert result.holdout_scores is not None
    assert result.holdout_scores.mae_k == pytest.approx(0.01)


def test_mxc_square_root_recovers_coefficients_and_minimizes_temperature_error() -> (
    None
):
    exact = tuple(
        MxcObservation(
            str(i), float(i), float(np.sqrt(0.0001 + 0.0002 * i)), "calibration"
        )
        for i in range(3)
    )
    fitted = fit_mxc_response(exact, "square_root", MxcDomain(0.0, 2.0), SOURCE)
    assert tuple(item.value for item in fitted.coefficients) == pytest.approx(
        (0.0001, 0.0002), rel=1e-6
    )
    assert fitted.calibration_scores.rmse_k == pytest.approx(0.0, abs=1e-9)

    noisy = (
        MxcObservation("a", 0.0, 0.01, "calibration"),
        MxcObservation("b", 1.0, 0.018, "calibration"),
        MxcObservation("c", 2.0, 0.019, "calibration"),
    )
    fitted = fit_mxc_response(noisy, "square_root", MxcDomain(0.0, 2.0), SOURCE)
    squared_fit = np.linalg.lstsq(
        np.asarray([[1.0, point.heater_power_w] for point in noisy]),
        np.asarray([point.temperature_k**2 for point in noisy]),
        rcond=None,
    )[0]
    squared_predictions = np.sqrt(
        squared_fit[0] + squared_fit[1] * np.asarray([0.0, 1.0, 2.0])
    )
    squared_rmse = float(
        np.sqrt(np.mean((squared_predictions - [0.01, 0.018, 0.019]) ** 2))
    )
    assert fitted.calibration_scores.rmse_k < squared_rmse


def test_mxc_rejects_rank_failure_outside_domain_and_duplicate_ids() -> None:
    duplicate_load = (
        MxcObservation("a", 1e-6, 0.01, "calibration"),
        MxcObservation("b", 1e-6, 0.02, "calibration"),
    )
    with pytest.raises(ModelInputError) as rank_error:
        fit_mxc_response(duplicate_load, "square_root", MxcDomain(0.0, 2e-6), SOURCE)
    assert rank_error.value.code == "FIT_RANK_DEFICIENT"

    outside = (
        MxcObservation("a", 0.0, 0.01, "calibration"),
        MxcObservation("b", 3e-6, 0.02, "calibration"),
    )
    with pytest.raises(ModelInputError) as domain_error:
        fit_mxc_response(outside, "affine", MxcDomain(0.0, 2e-6), SOURCE)
    assert domain_error.value.code == "FIT_POINT_OUT_OF_DOMAIN"

    duplicated = (
        MxcObservation("a", 0.0, 0.01, "calibration"),
        MxcObservation("a", 1e-6, 0.02, "holdout"),
    )
    with pytest.raises(ModelInputError) as ids_error:
        fit_mxc_response(duplicated, "affine", MxcDomain(0.0, 2e-6), SOURCE)
    assert ids_error.value.code == "FIT_POINTS_INVALID"


def test_mxc_no_holdout_is_missing_and_invalid_context_is_rejected() -> None:
    points = (
        MxcObservation("a", 0.0, 0.01, "calibration"),
        MxcObservation("b", 1e-6, 0.02, "calibration"),
    )
    result = fit_mxc_response(points, "affine", MxcDomain(0.0, 1e-6), SOURCE)
    assert result.holdout_ids == ()
    assert result.holdout_scores is None

    with pytest.raises(ModelInputError) as context_error:
        fit_mxc_response(
            points,
            "affine",
            MxcDomain(0.0, 1e-6),
            replace(SOURCE, load_reference="unspecified"),
        )
    assert context_error.value.code == "FIT_CONTEXT_INVALID"


def test_mxc_square_root_reports_numeric_overflow() -> None:
    points = (
        MxcObservation("a", 0.0, 1e200, "calibration"),
        MxcObservation("b", 1.0, 2e200, "calibration"),
    )
    with pytest.raises(ModelInputError) as numeric_error:
        fit_mxc_response(points, "square_root", MxcDomain(0.0, 1.0), SOURCE)
    assert numeric_error.value.code == "FIT_NUMERICAL_FAILURE"
