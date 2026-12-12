"""Evaluate a fitted stage response only inside its own measured load ranges."""

from dataclasses import dataclass
from math import isfinite, sqrt

from cryoopt.contracts.response_datasets import PlateResponseDataset, ResponseDataset
from cryoopt.contracts.study_results import CandidateFitResult
from cryoopt.units import to_si


@dataclass(frozen=True, slots=True)
class MeasuredRange:
    first_w: tuple[float, float]
    second_w: tuple[float, float] | None = None

    def describe(self) -> str:
        x_low, x_high = self.first_w
        if self.second_w is None:
            return f"Added power {x_low * 1e6:g} to {x_high * 1e6:g} uW"
        y_low, y_high = self.second_w
        return (
            f"50 K load {x_low:g} to {x_high:g} W, 4 K load {y_low:g} to {y_high:g} W"
        )

    def check(self, first: float, second: float | None) -> None:
        if (self.second_w is None) != (second is None):
            raise ValueError(
                "Enter both 50 K and 4 K loads for a plate, "
                "or one heater load for the mixing chamber."
            )
        if not self.first_w[0] <= first <= self.first_w[1] or (
            self.second_w is not None
            and second is not None
            and not self.second_w[0] <= second <= self.second_w[1]
        ):
            raise ValueError(f"Outside the measured range. {self.describe()}.")


def loads_w(dataset: ResponseDataset) -> dict[str, tuple[float, float | None]]:
    """Read the observed loads, independent of any wider declared study domain."""
    if isinstance(dataset, PlateResponseDataset):
        return {
            p.point_id: (
                to_si(p.q50, dataset.q50_unit, "W"),
                to_si(p.q4, dataset.q4_unit, "W"),
            )
            for p in dataset.points
        }
    return {
        p.point_id: (to_si(p.applied_power, dataset.power_unit, "W"), None)
        for p in dataset.points
    }


def measured_range(dataset: ResponseDataset) -> MeasuredRange:
    readings = loads_w(dataset).values()
    first = [x for x, _ in readings]
    second = [y for _, y in readings if y is not None]
    return MeasuredRange(
        (min(first), max(first)), (min(second), max(second)) if second else None
    )


def estimate_k(
    fitted: CandidateFitResult,
    domain: MeasuredRange,
    first_w: float,
    second_w: float | None,
) -> float:
    """Use the same SI coefficient names and family equations as the fitter."""
    domain.check(first_w, second_w)
    if fitted.outcome.state != "available":
        raise ValueError("The selected model could not be fitted.")
    coefficients = fitted.coefficients
    value = coefficients["a"] + coefficients.get("b", 0.0) * first_w
    if second_w is not None:
        value += coefficients.get("c", 0.0) * second_w
        value += coefficients.get("d", 0.0) * first_w * second_w
    if not isfinite(value) or value <= 0:
        raise ValueError("The fitted response gives no positive, finite temperature.")
    return sqrt(value) if fitted.family == "mxc_sqrt" else value
