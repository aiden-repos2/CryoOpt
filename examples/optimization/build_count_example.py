"""Build a synthetic, hand-checkable cable-count CLI example."""

import json
import sys
from pathlib import Path

from cryoopt import (
    ConstructionOption,
    CountOption,
    GeneratedCableDomain,
    InputProjectRef,
    MetricTarget,
    OptimizationObjective,
    OptimizationProblem,
    SystemProjectV2,
    optimization_problem_json,
    read_system_project,
    validate_project_file,
    write_system_project,
)


def build(destination: Path) -> tuple[Path, Path]:
    if destination.exists():
        raise FileExistsError(f"choose a new directory: {destination}")

    source_path = Path(__file__).resolve().parents[1] / "golden/gld_002/project.json"
    source = read_system_project(source_path)
    document = source.model_dump(mode="json")
    document["schema_version"] = 2
    document["scenarios"] = document["scenarios"][:1]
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
    project = SystemProjectV2.model_validate_json(json.dumps(document), strict=True)
    destination.mkdir(parents=True)
    project_path = destination / "project.json"
    write_system_project(project_path, project)

    validation = validate_project_file(project_path)
    if validation.status.value != "valid" or validation.input_fingerprint is None:
        raise ValueError(f"example project failed validation: {validation.diagnostics}")

    cable = project.scenarios[0].system.cable_assemblies[0]
    problem = OptimizationProblem(
        problem_id="synthetic-cable-count",
        mode="generated_cable",
        source_project=InputProjectRef(
            project_id=project.project_id,
            project_fingerprint=validation.input_fingerprint,
        ),
        generated_cable=GeneratedCableDomain(
            assembly_id=cable.cable_id,
            construction_options=(
                ConstructionOption(
                    option_id="same-cable", construction=cable.construction
                ),
            ),
            count_options=tuple(
                CountOption(option_id=label, count=count)
                for label, count in (
                    ("a-one", 1),
                    ("b-two", 2),
                    ("c-three", 3),
                    ("d-four", 4),
                )
            ),
        ),
        required_cases=(project.scenarios[0].operating_case,),
        objectives=(
            OptimizationObjective(
                metric=MetricTarget(
                    metric_id="stage_cooling_required_w",
                    case_id="nominal",
                    target_id="stage-50k",
                ),
                direction="min",
            ),
        ),
    )
    problem_path = destination / "problem.json"
    problem_path.write_bytes(optimization_problem_json(problem))
    return project_path, problem_path


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python build_count_example.py NEW_DIRECTORY")
    project_file, problem_file = build(Path(sys.argv[1]))
    print(f"project: {project_file}\nproblem: {problem_file}")
