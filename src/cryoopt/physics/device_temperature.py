"""Explicit stage-to-device temperature choices and invertible limits."""

import math
from dataclasses import dataclass
from typing import Literal

from cryoopt.physics.errors import ModelInputError


@dataclass(frozen=True, slots=True)
class DeviceTemperatureMapping:
    kind: Literal["identity", "offset_floor", "measured"]
    offset_k: float | None = None
    floor_k: float | None = None
    measured_k: float | None = None


def device_temperature_k(
    stage_temperature_k: float, mapping: DeviceTemperatureMapping
) -> float:
    """Use a measured device temperature directly when one is available."""
    _validate_mapping(mapping)
    _check_nonnegative(stage_temperature_k, "stage temperature")
    if mapping.kind == "identity":
        return stage_temperature_k
    if mapping.kind == "measured":
        assert mapping.measured_k is not None
        return mapping.measured_k
    assert mapping.offset_k is not None and mapping.floor_k is not None
    result = max(stage_temperature_k + mapping.offset_k, mapping.floor_k)
    if not math.isfinite(result):
        raise ModelInputError(
            "DEVICE_RESULT_INVALID", "mapped temperature exceeds finite range"
        )
    return result


def stage_temperature_limit_k(
    maximum_device_temperature_k: float, mapping: DeviceTemperatureMapping
) -> float | None:
    """Return the mapped stage ceiling, or None when a floor makes it impossible."""
    _validate_mapping(mapping)
    _check_nonnegative(maximum_device_temperature_k, "device temperature limit")
    if mapping.kind == "measured":
        raise ModelInputError(
            "DEVICE_MEASURED_NOT_INVERTIBLE",
            "a measured device temperature cannot bound a changed stage temperature",
        )
    if mapping.kind == "identity":
        return maximum_device_temperature_k
    assert mapping.offset_k is not None and mapping.floor_k is not None
    if mapping.floor_k > maximum_device_temperature_k:
        return None
    ceiling = maximum_device_temperature_k - mapping.offset_k
    return ceiling if ceiling >= 0.0 else None


def _validate_mapping(mapping: DeviceTemperatureMapping) -> None:
    if mapping.kind == "identity":
        valid = mapping.offset_k is mapping.floor_k is mapping.measured_k is None
    elif mapping.kind == "offset_floor":
        offset_k, floor_k = mapping.offset_k, mapping.floor_k
        valid = (
            offset_k is not None and floor_k is not None and mapping.measured_k is None
        )
        if offset_k is not None and floor_k is not None:
            _check_nonnegative(offset_k, "device offset")
            _check_nonnegative(floor_k, "device floor")
    elif mapping.kind == "measured":
        measured_k = mapping.measured_k
        valid = measured_k is not None and mapping.offset_k is mapping.floor_k is None
        if measured_k is not None:
            _check_nonnegative(measured_k, "measured device temperature")
    else:
        valid = False
    if not valid:
        raise ModelInputError(
            "DEVICE_MAPPING_INVALID", "device mapping fields do not match its kind"
        )


def _check_nonnegative(value: float, label: str) -> None:
    if not math.isfinite(value) or value < 0.0:
        raise ModelInputError(
            "DEVICE_TEMPERATURE_INVALID", f"{label} must be finite and nonnegative"
        )
