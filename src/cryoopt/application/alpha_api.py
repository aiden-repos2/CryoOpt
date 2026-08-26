"""Original alpha imports and keyword arguments for saved results."""

from pathlib import Path as _Path

from cryoopt.application.compare_project import DiffSelectionError, ProjectDiffOutcome
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.export_result import (
    ExportManifest,
    ResultExportError,
    export_result_bytes,
    export_result_file,
)
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.io.csv_encoding import CsvFile
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
    read_diff_bytes,
    scenario_diff_json,
    write_scenario_diff,
)

ComparisonExecution = DiffExecution
ComparisonJsonError = DiffJsonError
ComparisonSelectionError = DiffSelectionError
ExportArtifactError = ResultExportError
ProjectComparisonOutcome = ProjectDiffOutcome
ScenarioComparisonArtifact = ScenarioDiff
ScenarioComparisonArtifactV2 = ScenarioDiffV2
export_artifact_bytes = export_result_bytes
load_scenario_comparison = load_scenario_diff
read_comparison_bytes = read_diff_bytes


def export_artifact_file(
    artifact_path: str | _Path,
    output_directory: str | _Path,
    *,
    figure_formats: tuple[str, ...] = (),
) -> ExportManifest:
    return export_result_file(
        artifact_path, output_directory, figure_formats=figure_formats
    )


def scenario_comparison_json(
    comparison: ScenarioDiff, *, indent: int | None = 2
) -> bytes:
    return scenario_diff_json(comparison, indent=indent)


def write_scenario_comparison(path: str | _Path, comparison: ScenarioDiff) -> None:
    write_scenario_diff(path, comparison)


def comparison_csv_files(comparison: ScenarioDiff) -> tuple[CsvFile, ...]:
    return diff_csv_files(comparison)


__all__ = [
    "ComparisonExecution",
    "ComparisonJsonError",
    "ComparisonSelectionError",
    "ExportArtifactError",
    "ProjectComparisonOutcome",
    "ScenarioComparisonArtifact",
    "ScenarioComparisonArtifactV2",
    "comparison_csv_files",
    "export_artifact_bytes",
    "export_artifact_file",
    "load_scenario_comparison",
    "read_comparison_bytes",
    "scenario_comparison_json",
    "write_scenario_comparison",
]
