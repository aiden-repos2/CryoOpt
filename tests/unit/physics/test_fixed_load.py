import math

import pytest

from cryoopt.physics.errors import ModelInputError
from cryoopt.physics.fixed_load import fixed_heat_w


def test_fixed_load_preserves_declared_value_and_zero_limit() -> None:
    assert fixed_heat_w(0.00104) == 0.00104
    assert fixed_heat_w(0.0) == 0.0


@pytest.mark.parametrize(
    ("power_w", "expected_code"),
    [(-1.0, "FIX_POWER_NEGATIVE"), (math.nan, "FIX_POWER_NONFINITE")],
)
def test_invalid_fixed_load_is_rejected(
    power_w: float, expected_code: str
) -> None:
    with pytest.raises(ModelInputError) as exc_info:
        fixed_heat_w(power_w)

    assert exc_info.value.code == expected_code
