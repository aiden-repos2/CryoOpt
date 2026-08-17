"""Fit measured plate and mixing-chamber temperatures within a declared domain."""

from math import isfinite, sqrt

import numpy as np

from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.response_fit_solver import (
    linear_temperature_fit,
    require_rank,
    square_root_temperature_fit,
)
from cryoopt.physics.response_fit_types import (
    ErrorScores,
    FittedCoefficient,
    MxcDomain,
    MxcFamily,
    MxcObservation,
    PlateDomain,
    PlateFamily,
    PlateObservation,
    PointPrediction,
    PointRole,
    ResponseContext,
    ResponseFit,
)


def fit_plate_response(
    points: tuple[PlateObservation, ...],
    family: PlateFamily,
    domain: PlateDomain,
    context: ResponseContext,
) -> ResponseFit:
    """Fit one plate family by least squares in measured temperature."""
    _validate_context(context)
    _validate_range(domain.q50_min_w, domain.q50_max_w)
    _validate_range(domain.q4_min_w, domain.q4_max_w)
    _validate_points(points)
    if family not in {"isolated_50", "isolated_4", "additive", "bilinear"}:
        raise ModelInputError("FIT_FAMILY_INVALID", "unknown plate response family")
    for point in points:
        _validate_temperature(point.temperature_k)
        if not _in_range(point.q50_w, domain.q50_min_w, domain.q50_max_w) or not (
            _in_range(point.q4_w, domain.q4_min_w, domain.q4_max_w)
        ):
            raise ModelInputError(
                "FIT_POINT_OUT_OF_DOMAIN", "plate point outside load domain"
            )
    calibration = tuple(point for point in points if point.role == "calibration")
    design = np.asarray(
        [_plate_terms(point.q50_w, point.q4_w, family) for point in calibration],
        dtype=float,
    )
    values = np.asarray([point.temperature_k for point in calibration], dtype=float)
    fitted = linear_temperature_fit(design, values)
    names = {
        "isolated_50": (("a", "K"), ("b", "K/W")),
        "isolated_4": (("a", "K"), ("c", "K/W")),
        "additive": (("a", "K"), ("b", "K/W"), ("c", "K/W")),
        "bilinear": (("a", "K"), ("b", "K/W"), ("c", "K/W"), ("d", "K/W^2")),
    }[family]
    coefficients = tuple(
        FittedCoefficient(name, float(value), unit)
        for (name, unit), value in zip(names, fitted, strict=True)
    )
    # A bilinear surface reaches its extrema at corners of the rectangular domain.
    for q50 in (domain.q50_min_w, domain.q50_max_w):
        for q4 in (domain.q4_min_w, domain.q4_max_w):
            _valid_prediction(float(np.dot(_plate_terms(q50, q4, family), fitted)))
    predicted = tuple(
        _prediction(
            point.point_id,
            point.role,
            point.temperature_k,
            float(np.dot(_plate_terms(point.q50_w, point.q4_w, family), fitted)),
        )
        for point in points
    )
    return _result(family, context, domain, coefficients, predicted)


def fit_mxc_response(
    points: tuple[MxcObservation, ...],
    family: MxcFamily,
    domain: MxcDomain,
    context: ResponseContext,
) -> ResponseFit:
    """Fit MXC affine or square-root response using temperature residuals."""
    _validate_context(context)
    _validate_range(domain.power_min_w, domain.power_max_w)
    _validate_points(points)
    if family not in {"affine", "square_root"}:
        raise ModelInputError("FIT_FAMILY_INVALID", "unknown MXC response family")
    for point in points:
        _validate_temperature(point.temperature_k)
        if not _in_range(point.heater_power_w, domain.power_min_w, domain.power_max_w):
            raise ModelInputError(
                "FIT_POINT_OUT_OF_DOMAIN", "MXC point outside load domain"
            )
    calibration = tuple(point for point in points if point.role == "calibration")
    power = np.asarray([point.heater_power_w for point in calibration], dtype=float)
    values = np.asarray([point.temperature_k for point in calibration], dtype=float)
    span = domain.power_max_w - domain.power_min_w
    if span <= 0.0:
        raise ModelInputError("FIT_RANK_DEFICIENT", "MXC fit needs a nonzero load span")
    fraction = (power - domain.power_min_w) / span
    design = np.column_stack((np.ones_like(fraction), fraction))
    require_rank(design)
    if family == "affine":
        intercept, rise = linear_temperature_fit(design, values)
        a = float(intercept - rise * domain.power_min_w / span)
        b = float(rise / span)
        units = ("K", "K/W")
    else:
        endpoint_squares = square_root_temperature_fit(fraction, values)
        rise = endpoint_squares[1] - endpoint_squares[0]
        a = float(endpoint_squares[0] - rise * domain.power_min_w / span)
        b = float(rise / span)
        units = ("K^2", "K^2/W")

    def predict(power_w: float) -> float:
        value = a + b * power_w
        return value if family == "affine" else _root_radicand(value)

    for bound in (domain.power_min_w, domain.power_max_w):
        _valid_prediction(float(predict(bound)))
    coefficients = (
        FittedCoefficient("a", a, units[0]),
        FittedCoefficient("b", b, units[1]),
    )
    predicted = tuple(
        _prediction(
            point.point_id,
            point.role,
            point.temperature_k,
            float(predict(point.heater_power_w)),
        )
        for point in points
    )
    return _result(family, context, domain, coefficients, predicted)


def _plate_terms(q50: float, q4: float, family: PlateFamily) -> tuple[float, ...]:
    if family == "isolated_50":
        return (1.0, q50)
    if family == "isolated_4":
        return (1.0, q4)
    if family == "additive":
        return (1.0, q50, q4)
    return (1.0, q50, q4, q50 * q4)


def _validate_context(context: ResponseContext) -> None:
    values = (
        context.dataset_id,
        context.dataset_version,
        context.installation_id,
        context.operating_configuration_id,
        context.operating_state_id,
        context.target_stage_id,
        context.load_reference,
        context.load_zero_reference,
    )
    if any(not value.strip() for value in values):
        raise ModelInputError(
            "FIT_CONTEXT_INVALID", "response source context is incomplete"
        )
    if context.load_reference not in {"applied_incremental", "absolute_total"}:
        raise ModelInputError("FIT_CONTEXT_INVALID", "unsupported load reference")


def _validate_range(low: float, high: float) -> None:
    if not isfinite(low) or not isfinite(high) or low < 0.0 or high < low:
        raise ModelInputError(
            "FIT_DOMAIN_INVALID", "load domain must be finite, ordered and nonnegative"
        )


def _validate_points(
    points: tuple[PlateObservation, ...] | tuple[MxcObservation, ...],
) -> None:
    ids = tuple(point.point_id for point in points)
    if not ids or any(not name.strip() for name in ids) or len(set(ids)) != len(ids):
        raise ModelInputError(
            "FIT_POINTS_INVALID", "point IDs must be present and unique"
        )
    if any(point.role not in {"calibration", "holdout"} for point in points):
        raise ModelInputError(
            "FIT_POINTS_INVALID", "point role must be calibration or holdout"
        )


def _validate_temperature(value: float) -> None:
    if not isfinite(value) or value <= 0.0:
        raise ModelInputError(
            "FIT_TEMPERATURE_INVALID",
            "measured temperature must be finite and positive",
        )


def _in_range(value: float, low: float, high: float) -> bool:
    return isfinite(value) and low <= value <= high


def _root_radicand(value: float) -> float:
    if not isfinite(value) or value < 0.0:
        raise ModelInputError(
            "FIT_RADICAND_INVALID", "square-root response has an invalid radicand"
        )
    return sqrt(value)


def _valid_prediction(value: float) -> None:
    if not isfinite(value) or value < 0.0:
        raise ModelInputError(
            "FIT_PREDICTION_INVALID", "fitted temperature is nonfinite or negative"
        )


def _prediction(
    point_id: str, role: PointRole, observed: float, predicted: float
) -> PointPrediction:
    _valid_prediction(predicted)
    return PointPrediction(point_id, role, observed, predicted, observed - predicted)


def _scores(points: tuple[PointPrediction, ...]) -> ErrorScores:
    residuals = np.asarray([point.residual_k for point in points], dtype=float)
    absolute = np.abs(residuals)
    scale = float(np.max(absolute))
    if scale == 0.0:
        return ErrorScores(0.0, 0.0, 0.0)
    normalized = absolute / scale
    return ErrorScores(
        scale * float(np.mean(normalized)),
        scale * float(np.sqrt(np.mean(normalized**2))),
        scale,
    )


def _result(
    family: PlateFamily | MxcFamily,
    context: ResponseContext,
    domain: PlateDomain | MxcDomain,
    coefficients: tuple[FittedCoefficient, ...],
    predictions: tuple[PointPrediction, ...],
) -> ResponseFit:
    calibration = tuple(point for point in predictions if point.role == "calibration")
    holdouts = tuple(point for point in predictions if point.role == "holdout")
    return ResponseFit(
        family,
        context,
        domain,
        coefficients,
        tuple(point.point_id for point in calibration),
        tuple(point.point_id for point in holdouts),
        predictions,
        _scores(calibration),
        _scores(holdouts) if holdouts else None,
    )
