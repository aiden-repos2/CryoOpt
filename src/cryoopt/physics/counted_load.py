"""Scale a supplied per-line heat leak for identical counted lines."""

import math

from cryoopt.physics.errors import ModelInputError


def counted_heat_w(power_per_line_w: float, count: int) -> float:
    if not math.isfinite(power_per_line_w):
        raise ModelInputError("CNT_POWER_NONFINITE", "power per line must be finite")
    if power_per_line_w < 0.0:
        raise ModelInputError("CNT_POWER_NEGATIVE", "power per line cannot be negative")
    if type(count) is not int or count <= 0:
        raise ModelInputError("CNT_COUNT_INVALID", "count must be a positive integer")
    if power_per_line_w == 0.0:
        return 0.0
    try:
        total_w = power_per_line_w * count
    except OverflowError as error:
        raise ModelInputError(
            "CNT_TOTAL_NONFINITE", "counted heat must be finite"
        ) from error
    if not math.isfinite(total_w):
        raise ModelInputError("CNT_TOTAL_NONFINITE", "counted heat must be finite")
    return total_w
