import json
from typing import Any

import pytest
from pydantic import ValidationError

from cryoopt.contracts.uncertainty import UncertaintyStatement


def _q(value: float, unit: str = "W") -> dict[str, Any]:
    return {"value": value, "unit": unit}


def _statement(**values: Any) -> UncertaintyStatement:
    payload = {"property_name": "Source property label", **values}
    return UncertaintyStatement.model_validate_json(json.dumps(payload), strict=True)


def test_omitted_uncertainty_is_unknown_and_has_no_numeric_claim() -> None:
    statement = _statement()

    assert statement.kind == "unknown"
    assert statement.value is None
    assert statement.lower_bound is None
    assert statement.upper_bound is None
    assert not statement.relative


@pytest.mark.parametrize("kind", ["standard", "expanded", "tolerance", "resolution"])
@pytest.mark.parametrize("unit", ["mW", "K", "delta_degC", "delta_degF"])
def test_nonnegative_linear_magnitudes_keep_authored_units(
    kind: str, unit: str,
) -> None:
    statement = _statement(kind=kind, value=_q(0.0, unit))

    assert statement.value is not None
    assert statement.value.value == 0.0
    assert statement.value.unit == unit


def test_expanded_relative_uncertainty_may_exceed_one_hundred_percent() -> None:
    statement = _statement(
        kind="expanded", value=_q(150.0, "%"), relative=True,
        coverage_factor=2.0, confidence_level=0.95,
        component="combined", correlation_group="shared-calibration",
        source_type="published", distribution="Normal approximation",
    )

    assert statement.value is not None
    assert statement.value.to_si("dimensionless") == 1.5


@pytest.mark.parametrize(
    ("lower", "upper"),
    [
        (_q(1.0, "mW"), _q(0.001, "W")),
        (_q(-10.0, "degC"), _q(280.0, "K")),
        (_q(-2.0, "A"), _q(3.0, "mA")),
        (_q(-10.0, "dBm"), _q(0.0, "dBm")),
        (_q(1e-323, "mm"), _q(2e-323, "mm")),
        (_q(1e-323, "um"), _q(2e-323, "mm")),
    ],
)
def test_interval_bounds_convert_compatibly_without_changing_authored_values(
    lower: dict[str, Any], upper: dict[str, Any],
) -> None:
    statement = _statement(
        kind="interval", lower_bound=lower, upper_bound=upper, confidence_level=0.95
    )

    assert statement.model_dump(mode="json")["lower_bound"] == lower
    assert statement.model_dump(mode="json")["upper_bound"] == upper


@pytest.mark.parametrize(
    "fields",
    [
        {"value": _q(0.0)},
        {"lower_bound": _q(0.0)},
        {"upper_bound": _q(0.0)},
        {"relative": True},
        {"coverage_factor": 2.0},
        {"confidence_level": 0.95},
        {"kind": "standard"},
        {"kind": "standard", "value": _q(-1.0)},
        {"kind": "standard", "value": _q(-5e-324, "%"), "relative": True},
        {"kind": "standard", "value": _q(1.0, "degC")},
        {"kind": "standard", "value": _q(1.0, "degF")},
        {"kind": "standard", "value": _q(1.0, "dBm")},
        {"kind": "standard", "value": _q(1.0, "dB/m")},
        {"kind": "standard", "value": _q(1.0, "not_a_unit")},
        {"kind": "standard", "value": _q(1e308, "km")},
        {"kind": "standard", "value": _q(1.0), "relative": True},
        {"kind": "standard", "value": _q(1.0), "coverage_factor": 2.0},
        {"kind": "standard", "value": _q(1.0), "confidence_level": 0.95},
        {"kind": "standard", "value": _q(1.0), "lower_bound": _q(0.0)},
        {"kind": "expanded", "value": _q(1.0), "coverage_factor": 0.0},
        {"kind": "expanded", "value": _q(1.0), "confidence_level": 1.0},
        {"kind": "expanded", "value": _q(1.0), "confidence_level": 0.0},
        {"kind": "interval", "lower_bound": _q(0.0)},
        {"kind": "interval", "upper_bound": _q(0.0)},
        {"kind": "interval", "lower_bound": _q(2.0), "upper_bound": _q(1.0)},
        {"kind": "interval", "lower_bound": _q(2e-323, "mm"),
         "upper_bound": _q(1e-323, "mm")},
        {"kind": "interval", "lower_bound": _q(2e-323, "mm"),
         "upper_bound": _q(1e-323, "um")},
        {"kind": "interval", "lower_bound": _q(1.0), "upper_bound": _q(2.0, "m")},
        {"kind": "interval", "lower_bound": _q(0.0), "upper_bound": _q(1e308, "kW")},
        {"kind": "interval", "lower_bound": _q(0.0), "upper_bound": _q(1.0),
         "value": _q(1.0)},
        {"kind": "interval", "lower_bound": _q(0.0), "upper_bound": _q(1.0),
         "relative": True},
        {"kind": "interval", "lower_bound": _q(0.0), "upper_bound": _q(1.0),
         "coverage_factor": 2.0},
        {"kind": "unknown", "unsupported": True},
        {"kind": "invented-kind"},
    ],
)
def test_inconsistent_or_unsupported_uncertainty_is_rejected(
    fields: dict[str, Any],
) -> None:
    with pytest.raises(ValidationError):
        _statement(**fields)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("field", ["magnitude", "bound", "coverage", "confidence"])
def test_nonfinite_uncertainty_claims_are_rejected(value: float, field: str) -> None:
    fields: dict[str, Any] = {"kind": "expanded", "value": _q(1.0)}
    if field == "magnitude":
        fields["value"] = _q(value)
    elif field == "bound":
        fields = {"kind": "interval", "lower_bound": _q(value), "upper_bound": _q(1.0)}
    else:
        fields["coverage_factor" if field == "coverage" else "confidence_level"] = value

    with pytest.raises(ValidationError):
        _statement(**fields)
