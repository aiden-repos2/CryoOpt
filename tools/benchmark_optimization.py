"""Time an exhaustive search over synthetic support designs."""

import argparse
import json
import platform
import statistics
import time

from cryoopt.application.optimization_workflow import run_optimization
from cryoopt.application.reference_projects import reference_project_bytes
from cryoopt.constants import PHYSICAL_CONSTANTS_VERSION_V2
from cryoopt.contracts.optimization_problem import (
    AuthoredDesignOption,
    InputProjectRef,
    MetricTarget,
    OptimizationObjective,
    OptimizationProblem,
)
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.io.fingerprints import input_fingerprint
from cryoopt.normalization.project import normalize_authored_project


def _study(size: int) -> tuple[OptimizationProblem, dict[str, SystemProjectV2]]:
    if not 1 <= size <= 500:
        raise ValueError("benchmark size must be between 1 and 500")
    template = json.loads(reference_project_bytes())
    template["schema_version"] = 2
    template["model_policy"]["physical_constants_version"] = (
        PHYSICAL_CONSTANTS_VERSION_V2
    )
    scenario = template["scenarios"][0]
    scenario["operating_case"] = {
        "case_id": "nominal",
        "workload_id": "fixed-synthetic-payload",
        "kind": "nominal",
        "required_for_design": True,
        "required_stage_ids": ["stage-4k"],
    }
    inputs: dict[str, SystemProjectV2] = {}
    options: list[AuthoredDesignOption] = []
    for index in range(size):
        document = json.loads(json.dumps(template))
        document["project_id"] = f"benchmark-{index:04d}"
        document["scenarios"][0]["system"]["thermal_paths"][0]["area"]["value"] = (
            0.00005 + index * 0.00005 / size
        )
        project = SystemProjectV2.model_validate_json(json.dumps(document), strict=True)
        fingerprint = input_fingerprint(normalize_authored_project(project))
        inputs[fingerprint] = project
        options.append(
            AuthoredDesignOption(
                option_id=f"choice-{index:04d}",
                project=InputProjectRef(
                    project_id=project.project_id,
                    project_fingerprint=fingerprint,
                ),
            )
        )
    required_case = next(iter(inputs.values())).scenarios[0].operating_case
    assert required_case is not None
    problem = OptimizationProblem(
        problem_id=f"benchmark-{size}",
        mode="authored",
        authored_designs=tuple(options),
        required_cases=(required_case,),
        objectives=(
            OptimizationObjective(
                metric=MetricTarget(
                    metric_id="stage_cooling_required_w",
                    case_id="nominal",
                    target_id="stage-4k",
                ),
                direction="min",
            ),
        ),
    )
    return problem, inputs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sizes", type=int, nargs="*", default=[1, 10, 50, 100])
    parser.add_argument("--repeat", type=int, default=2)
    arguments = parser.parse_args()
    if arguments.repeat < 1:
        parser.error("repeat must be positive")
    results = []
    for size in arguments.sizes:
        problem, inputs = _study(size)
        elapsed = []
        for _ in range(arguments.repeat):
            start = time.perf_counter()
            study = run_optimization(problem, inputs)
            elapsed.append(time.perf_counter() - start)
            if study.result.completion_status != "complete":
                raise RuntimeError("benchmark search was not complete")
        results.append(
            {
                "candidates": size,
                "seconds_median": round(statistics.median(elapsed), 3),
                "seconds_each": [round(value, 3) for value in elapsed],
            }
        )
    print(
        json.dumps(
            {
                "system": platform.platform(),
                "python": platform.python_version(),
                "repeats": arguments.repeat,
                "results": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
