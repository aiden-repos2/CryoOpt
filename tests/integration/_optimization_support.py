"""Small synthetic inputs for optimization tests."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from cryoopt.contracts.optimization_problem import (
    AuthoredDesignOption,
    ConstructionOption,
    CountOption,
    GeneratedCableDomain,
    InputProjectRef,
    MetricTarget,
    OptimizationObjective,
    OptimizationProblem,
)
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.study_requests import OperatingCase
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.normalization.project import normalize_authored_project

ROOT = Path(__file__).resolve().parents[2]


def project(document: dict[str, Any]) -> SystemProjectV2:
    return SystemProjectV2.model_validate_json(json.dumps(document), strict=True)


def ref(source: SystemProjectV2) -> InputProjectRef:
    return InputProjectRef(
        project_id=source.project_id,
        project_fingerprint=input_fingerprint(normalize_authored_project(source)),
    )


def cable_document(*, two_cases: bool = False) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(
        (ROOT / "examples/golden/gld_002/project.json").read_text()
    )
    document["schema_version"] = 2
    scenario = document["scenarios"][0]
    scenario["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "fixed-readout",
        "kind": "nominal",
        "required_for_design": True,
        "required_channels": [
            {
                "channel_kind": "readout",
                "count": 2,
                "cable_assembly_ids": ["intercept-cable"],
            }
        ],
        "required_stage_ids": ["stage-50k"],
    }
    document["scenarios"] = [scenario]
    if two_cases:
        adverse = deepcopy(scenario)
        adverse["scenario_id"] = "adverse-scenario"
        adverse["operating_case"]["case_id"] = "adverse"
        adverse["operating_case"]["kind"] = "adverse"
        document["scenarios"].append(adverse)
    return document


def required_cases(source: SystemProjectV2) -> tuple[OperatingCase, ...]:
    cases = []
    for scenario in source.scenarios:
        assert scenario.operating_case is not None
        cases.append(scenario.operating_case)
    return tuple(cases)


def generated_problem(
    source: SystemProjectV2,
    *,
    constructions: tuple[ConstructionOption, ...] | None = None,
    counts: tuple[CountOption, ...] | None = None,
    metric: MetricTarget | None = None,
) -> OptimizationProblem:
    cable = source.scenarios[0].system.cable_assemblies[0]
    return OptimizationProblem(
        problem_id="generated-cable-test",
        mode="generated_cable",
        source_project=ref(source),
        generated_cable=GeneratedCableDomain(
            assembly_id=cable.cable_id,
            construction_options=constructions
            or (ConstructionOption(option_id="base", construction=cable.construction),),
            count_options=counts or (CountOption(option_id="two", count=2),),
        ),
        required_cases=required_cases(source),
        objectives=(
            OptimizationObjective(
                metric=metric
                or MetricTarget(
                    metric_id="stage_cooling_required_w",
                    case_id="nominal",
                    target_id="stage-50k",
                ),
                direction="min",
            ),
        ),
    )


def authored_document() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(
        (ROOT / "examples/first_slice/project.json").read_text()
    )
    document["schema_version"] = 2
    document["scenarios"][0]["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "fixed-payload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    return document


def authored_problem(sources: tuple[SystemProjectV2, ...]) -> OptimizationProblem:
    return OptimizationProblem(
        problem_id="authored-test",
        mode="authored",
        authored_designs=tuple(
            AuthoredDesignOption(option_id=f"design-{index}", project=ref(source))
            for index, source in enumerate(sources)
        ),
        required_cases=(required_cases(sources[0])[0],),
        objectives=(
            OptimizationObjective(
                metric=MetricTarget(
                    metric_id="stage_margin_w",
                    case_id="nominal",
                    target_id="stage-4k",
                ),
                direction="max",
            ),
        ),
    )


__all__ = [
    "authored_document",
    "authored_problem",
    "cable_document",
    "generated_problem",
    "project",
    "ref",
]
