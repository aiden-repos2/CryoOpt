"""Original alpha imports and keyword arguments for saved results."""

from pathlib import Path as _Path

from cryoopt.application.compare_project import DiffSelectionError, ProjectDiffOutcome
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.io.csv_encoding import CsvFile
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
    read_diff_bytes,
    scenario_diff_json,
    write_scenario_diff,
)

ComparisonJsonError = DiffJsonError
ComparisonSelectionError = DiffSelectionError
ProjectComparisonOutcome = ProjectDiffOutcome
ScenarioComparisonArtifact = ScenarioDiff
load_scenario_comparison = load_scenario_diff
read_comparison_bytes = read_diff_bytes


def scenario_comparison_json(
    comparison: ScenarioDiff, *, indent: int | None = 2
) -> bytes:
    return scenario_diff_json(comparison, indent=indent)


def write_scenario_comparison(path: str | _Path, comparison: ScenarioDiff) -> None:
    write_scenario_diff(path, comparison)


def comparison_csv_files(comparison: ScenarioDiff) -> tuple[CsvFile, ...]:
    return diff_csv_files(comparison)


__all__ = [
    "ComparisonJsonError",
    "ComparisonSelectionError",
    "ProjectComparisonOutcome",
    "ScenarioComparisonArtifact",
    "comparison_csv_files",
    "load_scenario_comparison",
    "read_comparison_bytes",
    "scenario_comparison_json",
    "write_scenario_comparison",
]
