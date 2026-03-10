"""Fixed and empirical local heat bookkeeping."""

import math

from cryoopt.physics.errors import ModelInputError


def fixed_heat_w(power_w: float) -> float:
    """Return a declared nonnegative local heat input unchanged."""
    if not math.isfinite(power_w):
        raise ModelInputError("FIX_POWER_NONFINITE", "power must be finite")
    if power_w < 0.0:
        raise ModelInputError(
            "FIX_POWER_NEGATIVE",
            "power cannot be negative",
            context={"supplied_power_w": power_w, "allowed_minimum_w": 0.0},
        )
    return power_w
