"""Conditional low-temperature He-3 circulation equations."""

import math
from dataclasses import dataclass
from typing import Literal

from cryoopt.physics.errors import ModelInputError

_OUTLET_J_MOL_K2 = 95.0
_INLET_J_MOL_K2 = 11.0


@dataclass(frozen=True, slots=True)
class CirculationApplicability:
    kind: Literal["bounded", "screening_only"]
    minimum_k: float | None = None
    maximum_k: float | None = None


def cooling_power_w(
    flow_mol_s: float,
    stage_temperature_k: float,
    inlet_temperature_k: float,
    applicability: CirculationApplicability,
) -> float:
    """Evaluate Q = n3(95 T_MXC² - 11 T_in²) in SI units."""
    _nonnegative(flow_mol_s, "circulation")
    factor = _enthalpy_factor(stage_temperature_k, inlet_temperature_k, applicability)
    return _result(flow_mol_s * factor)


def required_circulation_mol_s(
    heat_load_w: float,
    stage_temperature_k: float,
    inlet_temperature_k: float,
    applicability: CirculationApplicability,
) -> float:
    """Calculate the flow needed to carry the specified heat load."""
    _nonnegative(heat_load_w, "heat load")
    factor = _enthalpy_factor(stage_temperature_k, inlet_temperature_k, applicability)
    return _result(heat_load_w / factor)


def reference_flow_crossing_k(
    heat_load_w: float,
    reference_flow_mol_s: float,
    applicability: CirculationApplicability,
    *,
    inlet_ratio: float | None = None,
    fixed_inlet_temperature_k: float | None = None,
) -> float | None:
    """Find equality with a reference flow; it is not a pump-capacity claim."""
    _validate_applicability(applicability)
    _nonnegative(heat_load_w, "heat load")
    _positive(reference_flow_mol_s, "reference circulation")
    if (inlet_ratio is None) == (fixed_inlet_temperature_k is None):
        raise ModelInputError(
            "FLOW_INLET_INVALID", "choose one inlet-temperature assumption"
        )
    if inlet_ratio is not None:
        _nonnegative(inlet_ratio, "inlet-to-stage ratio")
        coefficient = _OUTLET_J_MOL_K2 - _INLET_J_MOL_K2 * inlet_ratio * inlet_ratio
        if not math.isfinite(coefficient) or coefficient <= 0.0:
            raise ModelInputError(
                "FLOW_NONCOOLING", "inlet ratio gives no positive cooling factor"
            )
        if heat_load_w == 0.0:
            return None
        radicand = (heat_load_w / reference_flow_mol_s) / coefficient
    else:
        assert fixed_inlet_temperature_k is not None
        _nonnegative(fixed_inlet_temperature_k, "inlet temperature")
        if heat_load_w == 0.0:
            return None
        radicand = (
            heat_load_w / reference_flow_mol_s
            + _INLET_J_MOL_K2 * fixed_inlet_temperature_k * fixed_inlet_temperature_k
        ) / _OUTLET_J_MOL_K2
    if not math.isfinite(radicand) or radicand <= 0.0:
        raise ModelInputError(
            "FLOW_RESULT_INVALID", "reference crossing exceeds finite range"
        )
    crossing_k = math.sqrt(radicand)
    if crossing_k == 0.0:
        raise ModelInputError(
            "FLOW_RESULT_INVALID", "reference crossing is below finite resolution"
        )
    # The caller clips the algebraic crossing to the declared study/model domain.
    return crossing_k


def positive_enthalpy_stage_minimum_k(fixed_inlet_temperature_k: float) -> float:
    """Return the first representable stage temperature with positive enthalpy."""
    _nonnegative(fixed_inlet_temperature_k, "inlet temperature")
    if fixed_inlet_temperature_k == 0.0:
        return 0.0
    threshold = fixed_inlet_temperature_k * math.sqrt(
        _INLET_J_MOL_K2 / _OUTLET_J_MOL_K2
    )
    candidate = math.nextafter(threshold, math.inf)
    for _ in range(16):
        factor = (
            _OUTLET_J_MOL_K2 * candidate * candidate
            - _INLET_J_MOL_K2 * fixed_inlet_temperature_k * fixed_inlet_temperature_k
        )
        if math.isfinite(factor) and factor > 0.0:
            return candidate
        if not math.isfinite(factor):
            break
        candidate = math.nextafter(candidate, math.inf)
    raise ModelInputError(
        "FLOW_RESULT_INVALID", "positive cooling threshold exceeds finite resolution"
    )


def reduced_cooling_power_w(
    flow_mol_s: float,
    stage_temperature_k: float,
    beta_j_mol_k2: float,
    applicability: CirculationApplicability,
) -> float:
    """Calculate cooling power from flow using the reduced beta model."""
    _nonnegative(flow_mol_s, "circulation")
    _positive(beta_j_mol_k2, "reduced-model beta")
    _stage_temperature(stage_temperature_k, applicability)
    if flow_mol_s == 0.0:
        return 0.0
    return _result(
        beta_j_mol_k2 * flow_mol_s * stage_temperature_k * stage_temperature_k
    )


def required_reduced_circulation_mol_s(
    heat_load_w: float,
    stage_temperature_k: float,
    beta_j_mol_k2: float,
    applicability: CirculationApplicability,
) -> float:
    """Solve the reduced beta model for flow."""
    _nonnegative(heat_load_w, "heat load")
    _positive(beta_j_mol_k2, "reduced-model beta")
    _stage_temperature(stage_temperature_k, applicability)
    denominator = beta_j_mol_k2 * stage_temperature_k * stage_temperature_k
    if not math.isfinite(denominator) or denominator <= 0.0:
        raise ModelInputError(
            "FLOW_RESULT_INVALID", "reduced cooling factor exceeds finite range"
        )
    return _result(heat_load_w / denominator)


def _enthalpy_factor(
    stage_temperature_k: float,
    inlet_temperature_k: float,
    applicability: CirculationApplicability,
) -> float:
    _stage_temperature(stage_temperature_k, applicability)
    _nonnegative(inlet_temperature_k, "inlet temperature")
    factor = (
        _OUTLET_J_MOL_K2 * stage_temperature_k * stage_temperature_k
        - _INLET_J_MOL_K2 * inlet_temperature_k * inlet_temperature_k
    )
    if not math.isfinite(factor):
        raise ModelInputError(
            "FLOW_RESULT_INVALID", "cooling factor exceeds finite range"
        )
    if factor <= 0.0:
        raise ModelInputError(
            "FLOW_NONCOOLING", "inlet conditions give no positive cooling factor"
        )
    return factor


def _stage_temperature(
    stage_temperature_k: float, applicability: CirculationApplicability
) -> None:
    _validate_applicability(applicability)
    _positive(stage_temperature_k, "mixing-chamber temperature")
    if applicability.kind == "bounded":
        assert (
            applicability.minimum_k is not None and applicability.maximum_k is not None
        )
        if (
            not applicability.minimum_k
            <= stage_temperature_k
            <= applicability.maximum_k
        ):
            raise ModelInputError(
                "FLOW_OUT_OF_DOMAIN",
                "temperature is outside the declared circulation domain",
            )


def _validate_applicability(applicability: CirculationApplicability) -> None:
    if applicability.kind == "screening_only":
        if applicability.minimum_k is applicability.maximum_k is None:
            return
    elif applicability.kind == "bounded":
        minimum_k, maximum_k = applicability.minimum_k, applicability.maximum_k
        if minimum_k is not None and maximum_k is not None:
            _positive(minimum_k, "applicability minimum")
            _positive(maximum_k, "applicability maximum")
            if minimum_k <= maximum_k:
                return
    raise ModelInputError(
        "FLOW_DOMAIN_INVALID", "circulation applicability is incomplete or invalid"
    )


def _nonnegative(value: float, label: str) -> None:
    if not math.isfinite(value) or value < 0.0:
        raise ModelInputError(
            "FLOW_INPUT_INVALID", f"{label} must be finite and nonnegative"
        )


def _positive(value: float, label: str) -> None:
    if not math.isfinite(value) or value <= 0.0:
        raise ModelInputError(
            "FLOW_INPUT_INVALID", f"{label} must be finite and positive"
        )


def _result(value: float) -> float:
    if not math.isfinite(value) or value < 0.0:
        raise ModelInputError(
            "FLOW_RESULT_INVALID", "circulation result exceeds finite range"
        )
    return value
