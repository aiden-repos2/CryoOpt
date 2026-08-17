"""Numerical least-squares solvers shared by measured response families."""

from typing import cast

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import least_squares

from cryoopt.physics.errors import ModelInputError


def linear_temperature_fit(
    design: np.ndarray, values: np.ndarray
) -> NDArray[np.float64]:
    require_rank(design)
    scales = np.linalg.norm(design, axis=0)
    try:
        coefficients = np.linalg.lstsq(design / scales, values, rcond=None)[0] / scales
    except (ArithmeticError, np.linalg.LinAlgError) as error:
        raise ModelInputError("FIT_NUMERICAL_FAILURE", "linear fit failed") from error
    if not np.all(np.isfinite(coefficients)):
        raise ModelInputError("FIT_NUMERICAL_FAILURE", "linear fit is not finite")
    return cast(NDArray[np.float64], coefficients)


def square_root_temperature_fit(
    fraction: np.ndarray, values: np.ndarray
) -> NDArray[np.float64]:
    design = np.column_stack((1.0 - fraction, fraction))
    try:
        with np.errstate(over="raise", invalid="raise"):
            squared_seed = np.linalg.lstsq(design, values * values, rcond=None)[0]
    except (ArithmeticError, np.linalg.LinAlgError) as error:
        raise ModelInputError(
            "FIT_NUMERICAL_FAILURE", "square-root seed failed"
        ) from error
    if not np.all(np.isfinite(squared_seed)):
        raise ModelInputError("FIT_NUMERICAL_FAILURE", "square-root seed is not finite")
    floor = max(float(np.min(values) ** 2) * 1e-4, np.finfo(float).tiny)
    seed = np.maximum(squared_seed, floor)
    scale = float(np.max(values))
    try:
        # Nonnegative endpoint radicands keep the full study interval real.
        solved = least_squares(
            lambda endpoints: (np.sqrt(design @ endpoints) - values) / scale,
            seed,
            bounds=(0.0, np.inf),
            max_nfev=10_000,
        )
    except (ArithmeticError, ValueError) as error:
        raise ModelInputError(
            "FIT_NUMERICAL_FAILURE", "square-root fit failed"
        ) from error
    if not solved.success or not np.all(np.isfinite(solved.x)):
        raise ModelInputError(
            "FIT_NUMERICAL_FAILURE", "square-root fit did not converge"
        )
    return cast(NDArray[np.float64], np.asarray(solved.x, dtype=float))


def require_rank(design: np.ndarray) -> None:
    if not np.all(np.isfinite(design)) or not design.size:
        raise ModelInputError("FIT_INPUT_INVALID", "fit design is empty or nonfinite")
    scales = np.linalg.norm(design, axis=0)
    if not np.all(np.isfinite(scales)):
        raise ModelInputError("FIT_NUMERICAL_FAILURE", "fit design scale is not finite")
    if (
        np.any(scales == 0.0)
        or np.linalg.matrix_rank(design / scales) < design.shape[1]
    ):
        raise ModelInputError(
            "FIT_RANK_DEFICIENT", "calibration points do not identify all coefficients"
        )
