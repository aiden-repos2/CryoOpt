"""Analyze refrigerator designs, compare scenarios and optimize cable choices."""

from cryoopt.analysis.stage_contributors import (
    StageContributorBreakdown,
    StageContributorRow,
    rank_stage_contributors,
)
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
    compare_project_execution_bytes,
    compare_project_file,
)
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.export_result import (
    ExportErrorKind,
    ExportManifest,
    ResultExportError,
    export_manifest_json,
    export_result_bytes,
    export_result_file,
)
from cryoopt.application.optimization_bundle import (
    OptimizationBundleError,
    expected_input_refs,
    load_optimization_study,
    save_optimization_study,
)
from cryoopt.application.optimization_catalogs import (
    OptimizationCatalogError,
    load_optimization_catalogs,
    load_pinned_bundled_catalogs,
)
from cryoopt.application.optimization_export import (
    export_optimization_study,
    verify_optimization_export,
)
from cryoopt.application.optimization_workflow import (
    OptimizationStudy,
    run_optimization,
)
from cryoopt.application.project_migration import convert_project_v1_to_v2
from cryoopt.application.reference_projects import (
    REFERENCE_PROJECT_IDS,
    ReferenceProjectId,
    load_reference_project,
    reference_project_bytes,
)
from cryoopt.application.reproduce_runs import (
    ReproducibilityContext,
    ReproducibilityInputError,
    compare_run_bytes,
    compare_run_files,
    compare_run_objects,
    default_reproducibility_context,
)
from cryoopt.application.validate_project import (
    validate_project_bytes,
    validate_project_file,
)
from cryoopt.contracts.catalog_file import CatalogCsvMetadata, CatalogFile
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.contracts.optimization_problem import (
    AuthoredDesignOption,
    ConstructionOption,
    CountOption,
    GeneratedCableDomain,
    InputProjectRef,
    MetricTarget,
    OptimizationConstraint,
    OptimizationObjective,
    OptimizationProblem,
)
from cryoopt.contracts.optimization_result import CandidateResult, OptimizationResult
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.reproducibility import (
    ObservationStatus,
    QuantityKind,
    ReproducibilityMismatch,
    ReproducibilityObservation,
    ReproducibilityReport,
    ReproducibilityStatus,
    ReproducibilityTolerancePolicy,
    ToleranceRule,
)
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.validation import ValidationReport
from cryoopt.domain.context import AnalysisContext
from cryoopt.io.catalog_csv import (
    CatalogCsvError,
    catalog_csv_files,
    catalog_csv_metadata_json,
    load_catalog_csv,
    read_catalog_csv,
)
from cryoopt.io.catalog_json import (
    CatalogJsonError,
    canonical_catalog_json,
    catalog_content_hash,
    load_catalog_file,
    read_catalog_file,
)
from cryoopt.io.csv_encoding import CsvFile
from cryoopt.io.diff_csv import diff_csv_files
from cryoopt.io.diff_json import (
    DiffJsonError,
    load_scenario_diff,
    read_diff_bytes,
    scenario_diff_json,
    write_scenario_diff,
)
from cryoopt.io.export_manifest import (
    ExportManifestError,
    load_export_manifest,
    read_export_manifest_bytes,
    verify_export_bundle,
)
from cryoopt.io.optimization_json import (
    OptimizationJsonError,
    optimization_problem_json,
    read_optimization_problem,
)
from cryoopt.io.project_json import (
    ProjectJsonError,
    canonical_project_json,
    load_system_project,
    read_system_project,
    write_system_project,
)
from cryoopt.io.reproducibility_json import (
    ReproducibilityJsonError,
    load_reproducibility_report,
    read_reproducibility_bytes,
    reproducibility_report_json,
    write_reproducibility_report,
)
from cryoopt.io.run_csv import run_csv_files
from cryoopt.io.run_json import (
    RunJsonError,
    analysis_run_json,
    load_analysis_run,
    read_run_bytes,
    write_analysis_run,
)
from cryoopt.io.validation_json import (
    ValidationJsonError,
    load_validation_report,
    read_validation_bytes,
    validation_report_json,
    write_validation_report,
)
from cryoopt.version import __version__

__all__ = [
    *_alpha_names,
    "REFERENCE_PROJECT_IDS",
    "AnalysisContext",
    "AnalysisOutcome",
    "AnalysisRun",
    "AnalysisRunV2",
    "AuthoredDesignOption",
    "CandidateResult",
    "CatalogCsvError",
    "CatalogCsvMetadata",
    "CatalogFile",
    "CatalogJsonError",
    "DiffExecution",
    "DiffJsonError",
    "DiffSelectionError",
    "ConstructionOption",
    "CountOption",
    "CsvFile",
    "ResultExportError",
    "ExportErrorKind",
    "ExportManifest",
    "ExportManifestError",
    "GeneratedCableDomain",
    "InputProjectRef",
    "MetricTarget",
    "ObservationStatus",
    "OptimizationBundleError",
    "OptimizationCatalogError",
    "OptimizationConstraint",
    "OptimizationJsonError",
    "OptimizationObjective",
    "OptimizationProblem",
    "OptimizationResult",
    "OptimizationStudy",
    "ProjectDiffOutcome",
    "ProjectJsonError",
    "QuantityKind",
    "ReferenceProjectId",
    "ReproducibilityContext",
    "ReproducibilityInputError",
    "ReproducibilityJsonError",
    "ReproducibilityMismatch",
    "ReproducibilityObservation",
    "ReproducibilityReport",
    "ReproducibilityStatus",
    "ReproducibilityTolerancePolicy",
    "RunJsonError",
    "ScenarioDiff",
    "ScenarioDiffV2",
    "ScenarioSelectionError",
    "StageContributorBreakdown",
    "StageContributorRow",
    "SystemProject",
    "SystemProjectV2",
    "ToleranceRule",
    "ValidationJsonError",
    "ValidationReport",
    "__version__",
    "analysis_run_json",
    "analyze_project_bytes",
    "analyze_project_file",
    "canonical_catalog_json",
    "canonical_project_json",
    "catalog_content_hash",
    "catalog_csv_files",
    "catalog_csv_metadata_json",
    "compare_project_bytes",
    "compare_project_execution_bytes",
    "compare_project_file",
    "compare_run_bytes",
    "compare_run_files",
    "compare_run_objects",
    "diff_csv_files",
    "convert_project_v1_to_v2",
    "default_reproducibility_context",
    "expected_input_refs",
    "export_result_bytes",
    "export_result_file",
    "export_manifest_json",
    "export_optimization_study",
    "load_analysis_run",
    "load_catalog_csv",
    "load_catalog_file",
    "load_export_manifest",
    "load_optimization_catalogs",
    "load_optimization_study",
    "load_pinned_bundled_catalogs",
    "load_reference_project",
    "load_reproducibility_report",
    "load_scenario_diff",
    "load_system_project",
    "load_validation_report",
    "optimization_problem_json",
    "rank_stage_contributors",
    "read_catalog_csv",
    "read_catalog_file",
    "read_diff_bytes",
    "read_export_manifest_bytes",
    "read_optimization_problem",
    "read_reproducibility_bytes",
    "read_run_bytes",
    "read_system_project",
    "read_validation_bytes",
    "reference_project_bytes",
    "reproducibility_report_json",
    "run_csv_files",
    "run_optimization",
    "save_optimization_study",
    "scenario_diff_json",
    "validate_project_bytes",
    "validate_project_file",
    "validation_report_json",
    "verify_export_bundle",
    "verify_optimization_export",
    "write_analysis_run",
    "write_reproducibility_report",
    "write_scenario_diff",
    "write_system_project",
    "write_validation_report",
]
