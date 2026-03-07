import struct

from cryoopt.constants import (
    PHYSICAL_CONSTANTS_VERSION,
    SPEED_OF_LIGHT_M_S,
    STEFAN_BOLTZMANN_W_M2_K4,
)


def test_physical_constants_have_pinned_representations() -> None:
    assert SPEED_OF_LIGHT_M_S == 299_792_458
    assert STEFAN_BOLTZMANN_W_M2_K4.hex() == "0x1.e714da26d017ap-25"
    assert struct.pack(">d", STEFAN_BOLTZMANN_W_M2_K4).hex() == "3e6e714da26d017a"
    assert PHYSICAL_CONSTANTS_VERSION == "0.1.0-draft.1"
