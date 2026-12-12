"""Compare temperature errors at exactly the same held-out heater readings."""

from collections.abc import Iterator
from math import hypot, sqrt
from pathlib import Path

from cryoopt.application.response_estimates import estimate_k, loads_w, measured_range
from cryoopt.application.study_fit import evaluate_fit_study
from cryoopt.application.sweep_draft import (
    BASELINE_LINK,
    Draft,
    fit_inputs,
    stage,
)
from cryoopt.application.wiring_records import resolve_capacity
from cryoopt.contracts.capacity import CapacityBasis
from cryoopt.contracts.response_datasets import MxcResponseDataset, ResponseDataset
from cryoopt.contracts.study_results import FitStudyResult
from cryoopt.domain.curves import TabulatedCapacity
from cryoopt.io.measurement_csv import scenario
from cryoopt.normalization.curves import normalize_capacity_curve
from cryoopt.physics.capacity import invert_incremental_table_k
from cryoopt.units import absolute_temperature_k

type Predictions = dict[str, float]


def _matching_context(previous: ResponseDataset, current: ResponseDataset) -> bool:
    return (
        previous.kind == current.kind
        and previous.target_stage_id == current.target_stage_id
        and previous.installation_id == current.installation_id
        and previous.operating_configuration_id == current.operating_configuration_id
        and previous.operating_state_id == current.operating_state_id
        and previous.load_zero_reference == current.load_zero_reference
        and sorted(previous.held_constant_conditions)
        == sorted(current.held_constant_conditions)
    )


def _prior_response(
    draft: Draft, original_id: str, data: ResponseDataset, ids: tuple[str, ...]
) -> Iterator[tuple[str, Predictions]]:
    request, prior = fit_inputs(draft, scenario(draft, original_id))
    if not _matching_context(prior, data):
        return
    domain, loads = measured_range(prior), loads_w(data)
    # A reused reading cannot check the method that trained on it. Compare
    # both source IDs and the actual SI observations to catch renamed rows.
    held_out = set(ids)
    observations = {
        (
            loads[p.point_id],
            absolute_temperature_k(p.temperature, data.temperature_unit),
        )
        for p in data.points
        if p.point_id in held_out
    }
    original_loads = loads_w(prior)
    for point in prior.points:
        if point.role != "calibration":
            continue
        if prior.source_note == data.source_note and point.point_id in held_out:
            return
        value = absolute_temperature_k(point.temperature, prior.temperature_unit)
        if (original_loads[point.point_id], value) in observations:
            return
    for candidate in evaluate_fit_study(request, prior).candidates:
        if candidate.outcome.state == "available":
            values = {key: estimate_k(candidate, domain, *loads[key]) for key in ids}
            yield f"Original {candidate.family} ({prior.dataset_id})", values


def _original_table(
    draft: Draft,
    target: Draft,
    data: ResponseDataset,
    ids: tuple[str, ...],
    project_path: str | Path | None,
) -> tuple[str, Predictions] | None:
    if not isinstance(data, MxcResponseDataset):
        return None
    capacity = stage(target, data).get("capacity")
    if not isinstance(capacity, dict):
        return None
    record = capacity.get("record")
    if not isinstance(record, dict):
        return None
    source = resolve_capacity(draft, record, project_path)
    if (
        source.capacity_basis != CapacityBasis.INCREMENTAL_EXTERNAL_LOAD
        or capacity.get("operating_configuration_id") != data.operating_configuration_id
        or source.baseline_configuration_id != data.operating_configuration_id
        or sorted(source.held_constant_conditions)
        != sorted(data.held_constant_conditions)
        or data.load_zero_reference
        not in (source.baseline_configuration_id, *source.source_conditions)
    ):
        return None
    curve = normalize_capacity_curve(source.capacity_model)
    if not isinstance(curve, TabulatedCapacity):
        return None
    loads = loads_w(data)
    values = invert_incremental_table_k(curve, tuple(loads[key][0] for key in ids))
    return f"Original curve ({source.record_id})", dict(zip(ids, values, strict=True))


def _baseline(
    draft: Draft,
    target: Draft,
    data: ResponseDataset,
    ids: tuple[str, ...],
    project_path: str | Path | None,
) -> list[tuple[str, Predictions]]:
    extensions = target.get("extensions")
    link = extensions.get(BASELINE_LINK) if isinstance(extensions, dict) else None
    if isinstance(link, dict) and isinstance(link.get("scenario_id"), str):
        try:
            originals = list(_prior_response(draft, link["scenario_id"], data, ids))
            if originals:
                return originals
        except ValueError:
            # An absent, edited or out-of-domain prior must not block the new fit.
            pass
    try:
        curve = _original_table(draft, target, data, ids, project_path)
    except (ValueError, ArithmeticError, RuntimeError, OSError):
        return []
    return [curve] if curve is not None else []


def _scores(label: str, observed: Predictions, predicted: Predictions) -> Iterator[str]:
    errors = {key: value - predicted[key] for key, value in observed.items()}
    absolute = [abs(value) for value in errors.values()]
    size = len(errors)
    yield (
        f"{label} • holdout RMSE {hypot(*absolute) / sqrt(size):.6g} K, "
        f"MAE {sum(v / size for v in absolute):.6g} K, "
        f"max {max(absolute):.6g} K"
    )
    for key, value in observed.items():
        yield (
            f"  {key}    measured {value:.7g} K    predicted {predicted[key]:.7g} K"
            f"    error {errors[key]:+.6g} K"
        )


def describe_fit(
    draft: Draft,
    target: Draft,
    data: ResponseDataset,
    result: FitStudyResult,
    applicability: str,
    project_path: str | Path | None,
) -> str:
    observed = {
        point.point_id: absolute_temperature_k(point.temperature, data.temperature_unit)
        for point in data.points
        if point.role == "holdout"
    }
    lines = [
        f"Scenario {target['scenario_id']} • {data.dataset_id} • "
        f"{len(data.points) - len(observed)} calibration, {len(observed)} held out",
        applicability,
        "The fit models added heater power. Cooling capacity stays unchanged.",
    ]
    if result.accepted_family:
        lines.append(f"Accepted response on this copy — {result.accepted_family}")
    nodes = target["system"]["nodes"]
    if not any(
        isinstance(node, dict) and node.get("role") == "boundary_reservoir"
        for node in nodes
    ):
        lines.extend(
            (
                "",
                "Stage fit only. Save a local draft to keep working.",
                "Check the stage operating temperature. Add a boundary reservoir "
                "before whole-fridge analysis, then the other stages, cooling "
                "curves, wiring and heat sources needed for your model.",
            )
        )
    lines.append("")
    if observed:
        lines.append("Held-out error = measured - predicted.")
        baselines = _baseline(draft, target, data, tuple(observed), project_path)
        if not baselines:
            lines.append(
                "No comparable baseline covers every held-out load. Check the "
                "stage, operating conditions, power range and zero reference. "
                "A fixed temperature or total cooling curve cannot predict "
                "the effect of added heater power."
            )
        for name, baseline in baselines:
            lines.extend(_scores(name, observed, baseline))
    else:
        lines.append(
            "No held-out check. Add at least one independent row with role "
            "holdout to measure prediction error."
        )
    for candidate in result.candidates:
        lines.append("")
        if candidate.outcome.state != "available":
            reason = candidate.outcome.reason or "Fit unavailable."
            if "FIT_RANK_DEFICIENT" in reason:
                reason = (
                    "Vary each load independently. Additive fits need at least "
                    "three independent calibration combinations and bilinear "
                    "fits need four."
                )
            lines.append(f"{candidate.family} unavailable. {reason}")
            continue
        if observed:
            values = {
                item.point_id: item.predicted_temperature_k
                for item in candidate.predictions
                if item.role == "holdout"
            }
            lines.extend(_scores(f"Fitted {candidate.family}", observed, values))
        else:
            lines.append(f"Fitted {candidate.family}")
        lines.append(
            "  "
            + ", ".join(
                f"{key} = {value:.7g} {candidate.coefficient_units[key]}"
                for key, value in candidate.coefficients.items()
            )
        )
    return "\n".join(lines)
