"""Arithmetic for costs supplied by the researcher."""

from math import isfinite


def _nonnegative(value: float, name: str) -> float:
    if not isfinite(value) or value < 0.0:
        raise ValueError(f"{name} must be finite and nonnegative")
    return value


def item_total(amounts: tuple[float, ...]) -> float:
    """Add known costs and keep missing categories separate."""
    for amount in amounts:
        _nonnegative(amount, "cost amount")
    total = sum(amounts)
    if not isfinite(total):
        raise ValueError("cost total is not finite")
    return total


def annual_electricity_cost(
    power_w: float, operating_hours: float, price_per_kwh: float
) -> float:
    """Convert supplied electrical power and annual hours to annual expense."""
    _nonnegative(power_w, "electrical power")
    _nonnegative(operating_hours, "annual operating hours")
    _nonnegative(price_per_kwh, "electricity price")
    if operating_hours > 366.0 * 24.0:
        raise ValueError("annual operating hours exceed one leap year")
    result = power_w * operating_hours * price_per_kwh / 1000.0
    if not isfinite(result):
        raise ValueError("annual electricity cost is not finite")
    return result


def ownership_cost(
    capital_cost: float, annual_operating_cost: float, years: float
) -> float:
    """Add undiscounted supplied costs over an explicit horizon."""
    _nonnegative(capital_cost, "capital cost")
    _nonnegative(annual_operating_cost, "annual operating cost")
    _nonnegative(years, "ownership horizon")
    result = capital_cost + annual_operating_cost * years
    if not isfinite(result):
        raise ValueError("ownership cost is not finite")
    return result
