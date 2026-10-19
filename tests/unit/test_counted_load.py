import math

import pytest

from cryoopt.physics.counted_load import counted_heat_w
from cryoopt.physics.errors import ModelInputError


def test_counted_heat_is_multiplied_once_and_zero_is_retained() -> None:
    assert counted_heat_w(2.5e-6, 24) == pytest.approx(60e-6)
    assert counted_heat_w(0.0, 24) == 0.0
    assert counted_heat_w(0.0, 10**400) == 0.0


@pytest.mark.parametrize(
    ("power", "count", "code"),
    (
        (math.nan, 1, "CNT_POWER_NONFINITE"),
        (math.inf, 1, "CNT_POWER_NONFINITE"),
        (-1.0, 1, "CNT_POWER_NEGATIVE"),
        (1.0, 0, "CNT_COUNT_INVALID"),
        (1.0, -1, "CNT_COUNT_INVALID"),
        (1.0, True, "CNT_COUNT_INVALID"),
        (1.0, 1.5, "CNT_COUNT_INVALID"),
        (1e308, 2, "CNT_TOTAL_NONFINITE"),
        (1.0, 10**400, "CNT_TOTAL_NONFINITE"),
    ),
)
def test_invalid_counted_heat_has_no_value(power: float, count: int, code: str) -> None:
    with pytest.raises(ModelInputError) as raised:
        counted_heat_w(power, count)
    assert raised.value.code == code
