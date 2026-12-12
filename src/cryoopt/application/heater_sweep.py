"""Import, review and accept a temperature response without a whole-fridge solve."""

from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path

from cryoopt.application.heater_csv import read_heater_csv
from cryoopt.application.response_estimates import estimate_k, measured_range
from cryoopt.application.study_fit import evaluate_fit_study
from cryoopt.application.sweep_diff import describe_fit
from cryoopt.application.sweep_draft import (
    Draft,
    attach_sweep,
    check_draft,
    copied_scenario,
    fit_inputs,
    initial_draft,
    stage,
)
from cryoopt.contracts.response_datasets import PlateResponseDataset, ResponseDataset
from cryoopt.contracts.study_results import FitStudyResult
from cryoopt.io.measurement_csv import scenario


@dataclass(frozen=True, slots=True)
class SweepPreview:
    draft: Draft
    scenario_id: str
    dataset: ResponseDataset
    result: FitStudyResult
    summary: str
    applicability: str

    @property
    def families(self) -> tuple[str, ...]:
        return tuple(
            item.family
            for item in self.result.candidates
            if item.outcome.state == "available"
        )

    @property
    def is_plate(self) -> bool:
        return isinstance(self.dataset, PlateResponseDataset)

    @property
    def accepted_family(self) -> str | None:
        return self.result.accepted_family


def preview_sweep(
    path: Path,
    draft: Draft | None = None,
    scenario_id: str | None = None,
    *,
    project_path: str | Path | None = None,
) -> SweepPreview:
    """Propose a single, detached edit or start a new measurement-only draft."""
    line, data = read_heater_csv(path)
    if draft is None:
        edited = initial_draft(data)
        scenario_id = "measured"
    else:
        edited = deepcopy(draft)
    key = attach_sweep(edited, scenario_id or "", data, line)
    preview = inspect_sweep(edited, key, project_path=project_path)
    change = "Keep the prescribed stage temperatures and cooling curves."
    if draft is None:
        node = stage(scenario(edited, key), data)
        temperature = node["temperature"]
        change = (
            f"Set {data.target_stage_id} to "
            f"{temperature['value']:g} {temperature['unit']} from the "
            "lowest-power calibration reading."
        )
    proposal = (
        f"{change} Record the operating conditions and use the version 2 "
        "constants for the fit.\n\n"
    )
    return replace(preview, summary=proposal + preview.summary)


def inspect_sweep(
    draft: Draft,
    scenario_id: str,
    *,
    project_path: str | Path | None = None,
) -> SweepPreview:
    """Recreate the same review from a project or reopened local draft."""
    target = scenario(draft, scenario_id)
    request, data = fit_inputs(draft, target)
    result = evaluate_fit_study(request, data)
    applicability = (
        f"Stage {data.target_stage_id} on {data.installation_id} • "
        f"{data.operating_configuration_id} / {data.operating_state_id}\n"
        f"{measured_range(data).describe()}\n"
        f"Zero applied power means {data.load_zero_reference}.\n"
        f"Keep fixed — {', '.join(data.held_constant_conditions)}.\n"
        f"Source — {data.source_note}"
    )
    summary = describe_fit(draft, target, data, result, applicability, project_path)
    return SweepPreview(draft, scenario_id, data, result, summary, applicability)


def accept_fit(draft: Draft, scenario_id: str, family: str) -> Draft:
    """Preserve the original, pin a single successful family on an editable copy."""
    edited = deepcopy(draft)
    target = scenario(edited, scenario_id)
    request, data = fit_inputs(edited, target)
    if family not in request.candidate_families:
        raise ValueError("Choose one of the fitted response families.")
    selected = request.model_copy(
        update={"candidate_families": (family,), "accepted_input_hash": None}
    )
    result = evaluate_fit_study(selected, data)
    if result.outcome.state != "available":
        raise ValueError("Cannot accept a failed fit. Check the calibration readings.")
    selected = selected.model_copy(
        update={"accepted_input_hash": selected.input_hash(data)}
    )
    copy = copied_scenario(edited, target, "calibrated")
    copy["study"]["fit"] = selected.model_dump(mode="json", exclude_none=True)
    check_draft(edited)
    return edited


def predict_temperature(
    draft: Draft, scenario_id: str, power_w: float, q4_w: float | None = None
) -> float:
    """Return kelvin at the accepted context. For plates power_w is the 50 K load."""
    request, data = fit_inputs(draft, scenario(draft, scenario_id))
    if request.accepted_input_hash is None:
        raise ValueError("Accept a response on a scenario copy before predicting.")
    fitted = evaluate_fit_study(request, data).candidates[0]
    return estimate_k(fitted, measured_range(data), power_w, q4_w)
