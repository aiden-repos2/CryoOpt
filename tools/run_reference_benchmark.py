"""Time the supported-size calculation workflow."""

import argparse
import hashlib
import json
import statistics
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from cryoopt.application.analyze_project import analyze_project_file
from cryoopt.application.runtime_environment import current_environment
from cryoopt.contracts.run import AnalysisRun

ROOT = Path(__file__).parents[1]
DEFAULT_PROJECT = (
    ROOT / "examples/performance/reference_10_stage_200_paths/project.json"
)


def measure(project: Path, repetitions: int, threshold_s: float) -> dict[str, object]:
    durations: list[float] = []
    result_fingerprints: list[str] = []
    result: AnalysisRun | None = None
    for index in range(repetitions + 1):
        started = perf_counter()
        outcome = analyze_project_file(project, scenario_id="reference-200-paths")
        elapsed = perf_counter() - started
        if not isinstance(outcome, AnalysisRun):
            raise RuntimeError("performance fixture did not produce an analysis run")
        if outcome.diagnostics:
            raise RuntimeError("performance fixture produced unexplained diagnostics")
        result = outcome
        if index > 0:
            durations.append(elapsed)
            result_fingerprints.append(result.result_fingerprint)
    assert result is not None
    if len(result.stage_balances) != 10 or len(result.contributions) != 200:
        raise RuntimeError("performance fixture has an unexpected calculation size")
    median_s = statistics.median(durations)
    if len(set(result_fingerprints)) != 1:
        raise RuntimeError("performance repetitions changed result fingerprint")
    environment = current_environment()
    return {
        "benchmark_schema_version": 1,
        "project": project.name,
        "project_sha256": f"sha256:{hashlib.sha256(project.read_bytes()).hexdigest()}",
        "project_fingerprint": result.input.project_fingerprint,
        "scenario_id": result.input.scenario_id,
        "scenario_fingerprint": result.input.input_fingerprint,
        "result_fingerprint": result.result_fingerprint,
        "result_fingerprints": result_fingerprints,
        "stage_count": len(result.stage_balances),
        "load_path_count": len(result.contributions),
        "repetitions": repetitions,
        "durations_s": durations,
        "median_s": median_s,
        "threshold_s": threshold_s,
        "passed": median_s < threshold_s,
        "environment": {
            "cryoopt_version": version("cryoopt"),
            **environment.model_dump(mode="json", exclude_none=True),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=DEFAULT_PROJECT)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--threshold-seconds", type=float, default=5.0)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    if arguments.repetitions < 1 or arguments.threshold_seconds <= 0:
        parser.error("repetitions and threshold must be positive")
    report = measure(
        arguments.project,
        arguments.repetitions,
        arguments.threshold_seconds,
    )
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if arguments.output is not None:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
