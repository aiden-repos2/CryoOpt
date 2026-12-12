"""Edit only the study and its direct inputs, even in unfinished version-two drafts."""

import json
from copy import deepcopy
from typing import Any

from pydantic import TypeAdapter

from cryoopt.application.response_estimates import loads_w
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.identifiers import Identifier
from cryoopt.contracts.response_datasets import PlateResponseDataset, ResponseDataset
from cryoopt.contracts.study_fit import ResponseFitRequest
from cryoopt.io.measurement_csv import scenario
from cryoopt.io.project_json import load_project_json
from cryoopt.validation_limits import MAX_SCENARIOS

type Draft = dict[str, Any]
_CONTEXT = ("installation_id", "operating_configuration_id", "operating_state_id")
BASELINE_LINK = "cryoopt.response-baseline"


def initial_draft(dataset: ResponseDataset) -> Draft:
    """Seed the editable stage from a calibration point, never from a holdout."""
    loads = loads_w(dataset)

    def initial_power(point_id: str) -> float:
        first, second = loads[point_id]
        return first + (second or 0.0)

    initial = min(
        (p for p in dataset.points if p.role == "calibration"),
        key=lambda p: initial_power(p.point_id),
    )
    node = {
        "node_id": dataset.target_stage_id,
        "name": dataset.target_stage_id,
        "role": "refrigerated_stage",
        "temperature": {"value": initial.temperature, "unit": dataset.temperature_unit},
        "source_note": f"Starting temperature from {dataset.dataset_id}, "
        f"calibration reading {initial.point_id}. Check the intended operating point.",
    }
    return {
        "schema_version": 2,
        "project_id": dataset.dataset_id,
        "metadata": {"title": f"Measured response of {dataset.target_stage_id}"},
        "scenarios": [
            {
                "scenario_id": "measured",
                "name": "Measured response",
                "system": {"nodes": [node]},
            }
        ],
    }


def stage(target: Draft, dataset: ResponseDataset) -> Draft:
    system = target.get("system")
    nodes = system.get("nodes") if isinstance(system, dict) else None
    matches = [
        node
        for node in (nodes if isinstance(nodes, list) else [])
        if isinstance(node, dict) and node.get("node_id") == dataset.target_stage_id
    ]
    if len(matches) != 1 or matches[0].get("role") != "refrigerated_stage":
        raise ValueError(
            f"stage_id: expected one refrigerated stage '{dataset.target_stage_id}'."
        )
    return matches[0]


def copied_scenario(draft: Draft, target: Draft, suffix: str) -> Draft:
    entries = draft["scenarios"]
    if len(entries) >= MAX_SCENARIOS:
        raise ValueError("Cannot add another scenario. The project limit was reached.")
    source_id = TypeAdapter(Identifier).validate_python(target["scenario_id"])
    used = [item.get("scenario_id") for item in entries if isinstance(item, dict)]
    for index in range(1, len(entries) + 2):
        ending = f"-{suffix}" if index == 1 else f"-{suffix}-{index}"
        key = source_id[: 128 - len(ending)] + ending
        if key not in used:
            break
    result = deepcopy(target)
    name = str(result.get("name") or source_id)
    result.update(scenario_id=key, name=f"{name[:175]} ({ending[1:]})")
    entries.append(result)
    return result


def _object(draft: Draft, field: str) -> Draft:
    if draft.get(field) is None:
        draft[field] = {}
    value = draft[field]
    if not isinstance(value, dict):
        raise ValueError(f"Repair the draft's {field} object first.")
    return value


def _datasets(draft: Draft) -> list[Draft]:
    values = draft.get("response_datasets", [])
    if not isinstance(values, list):
        raise ValueError("Repair the draft's response_datasets list first.")
    return [value for value in values if isinstance(value, dict)]


def attach_sweep(
    draft: Draft, scenario_id: str, dataset: ResponseDataset, line: int
) -> str:
    if type(draft.get("schema_version")) is not int or draft["schema_version"] != 2:
        raise ValueError("Use a version 2 project. Convert version 1 to a copy first.")
    target = scenario(draft, scenario_id)
    if any(d.get("dataset_id") == dataset.dataset_id for d in _datasets(draft)):
        raise ValueError(f"Line {line}, dataset_id: '{dataset.dataset_id}' is in use.")
    try:
        stage(target, dataset)
    except ValueError as exc:
        raise ValueError(f"Line {line}, {exc}") from exc
    if _object(target, "study").get("fit") is not None:
        target = copied_scenario(draft, target, "sweep")
        _object(target, "extensions")[BASELINE_LINK] = {"scenario_id": scenario_id}
    for key in _CONTEXT:
        value = getattr(dataset, key)
        if target.get(key) not in (None, "", value):
            raise ValueError(
                f"Line {line}, {key}: '{value}' conflicts with the selected scenario."
            )
        target[key] = value
    request = ResponseFitRequest(
        dataset_id=dataset.dataset_id,
        candidate_families=(
            (
                "plate_additive",
                "plate_bilinear",
                "plate_isolated_50",
                "plate_isolated_4",
            )
            if isinstance(dataset, PlateResponseDataset)
            else ("mxc_affine", "mxc_sqrt")
        ),
    )
    target["study"]["fit"] = request.model_dump(mode="json", exclude_none=True)
    draft.setdefault("response_datasets", []).append(dataset.model_dump(mode="json"))
    policy = _object(draft, "model_policy")
    policy.setdefault("numerical_policy", {"policy_id": "NUM-001", "version": 1})
    policy["physical_constants_version"] = PHYSICAL_CONSTANTS_VERSION_V2
    versions = _object(policy, "model_versions")
    versions.setdefault("SM-NET-001", "1.0.0")
    versions.setdefault("SM-BAL-001", "1.0.0")
    if (
        versions.setdefault(request.model_id, request.model_version)
        != request.model_version
    ):
        raise ValueError("The model policy specifies a different response fit version.")
    check_draft(draft)
    return str(target["scenario_id"])


def fit_inputs(
    draft: Draft, target: Draft
) -> tuple[ResponseFitRequest, ResponseDataset]:
    study = target.get("study")
    if not isinstance(study, dict) or not study.get("fit"):
        raise ValueError("Import a heater sweep into this scenario first.")
    request = ResponseFitRequest.model_validate_json(json.dumps(study["fit"]))
    sources = [d for d in _datasets(draft) if d.get("dataset_id") == request.dataset_id]
    if len(sources) != 1:
        raise ValueError(f"Expected one response dataset '{request.dataset_id}'.")
    dataset: ResponseDataset = TypeAdapter(ResponseDataset).validate_json(
        json.dumps(sources[0])
    )
    if request.model_version != "1.0.0":
        raise ValueError("This response model version is not supported.")
    stage(target, dataset)
    for key in _CONTEXT:
        if target.get(key) != getattr(dataset, key):
            raise ValueError(f"The scenario's {key} differs from the measured sweep.")
    if dataset.load_reference != "applied_incremental":
        raise ValueError("Added heater loads require an incremental sweep.")
    if not dataset.held_constant_conditions:
        raise ValueError("Supply the measurement's held constant conditions first.")
    request.check_acceptance(dataset)
    return request, dataset


def check_draft(draft: Draft) -> None:
    """Require that the detached edit can round-trip through a local draft."""
    load_project_json(json.dumps(draft, ensure_ascii=False, allow_nan=False).encode())
