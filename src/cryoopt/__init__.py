"""Public CryoOpt validation, analysis, and scenario diff API."""

from cryoopt.application.alpha_api import *  # noqa: F403
from cryoopt.application.alpha_api import __all__ as _alpha_names
from cryoopt.application.analyze_project import (
    AnalysisOutcome,
    ScenarioSelectionError,
    analyze_project_bytes,
    analyze_project_file,
)
from cryoopt.application.compare_project import (
    DiffSelectionError,
    ProjectDiffOutcome,
    compare_project_bytes,
    compare_project_file,
)
from cryoopt.application.export_result import (
    ExportErrorKind,
    ExportManifest,
    ResultExportError,
    export_manifest_json,
    export_result_file,
)
from cryoopt.application.validate_project import (
    validate_project_bytes,
    validate_project_file,
)
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport
from cryoopt.domain.context import AnalysisContext
from cryoopt.io.csv_encoding import CsvFile
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
    read_diff_bytes,
    scenario_diff_json,
    write_scenario_diff,
)
from cryoopt.io.run_csv import run_csv_files
from cryoopt.io.run_json import (
    RunJsonError,
    analysis_run_json,
    load_analysis_run,
    read_run_bytes,
    write_analysis_run,
)
from cryoopt.version import __version__

__all__ = [
    *_alpha_names,
    "AnalysisContext",
    "AnalysisOutcome",
    "AnalysisRun",
    "DiffJsonError",
    "DiffSelectionError",
    "CsvFile",
    "ResultExportError",
    "ExportErrorKind",
    "ExportManifest",
    "ProjectDiffOutcome",
    "RunJsonError",
    "ScenarioDiff",
    "ScenarioSelectionError",
    "SystemProject",
    "ValidationReport",
    "__version__",
    "analysis_run_json",
    "analyze_project_bytes",
    "analyze_project_file",
    "compare_project_bytes",
    "compare_project_file",
    "diff_csv_files",
    "export_result_file",
    "export_manifest_json",
    "load_analysis_run",
    "load_scenario_diff",
    "read_diff_bytes",
    "read_run_bytes",
    "run_csv_files",
    "scenario_diff_json",
    "validate_project_bytes",
    "validate_project_file",
    "write_analysis_run",
    "write_scenario_diff",
]
