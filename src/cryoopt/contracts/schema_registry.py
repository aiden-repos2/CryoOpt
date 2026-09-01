"""Authoritative registry of CryoOpt's published JSON Schemas."""

from pydantic import BaseModel

from cryoopt.contracts.catalog_file import CatalogFile
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.contracts.export import ExportManifest
from cryoopt.contracts.optimization_export import OptimizationExportManifest
from cryoopt.contracts.optimization_problem import OptimizationProblem
from cryoopt.contracts.optimization_result import OptimizationResult
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.project_v2 import SystemProjectV2
from cryoopt.contracts.reproducibility import ReproducibilityReport
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.contracts.validation import ValidationReport
from cryoopt.contracts.validation_v2 import ValidationReportV2

SCHEMA_CONTRACTS: tuple[tuple[str, type[BaseModel]], ...] = (
    ("schemas/catalog/v1.schema.json", CatalogFile),
    ("schemas/diff/v1.schema.json", ScenarioDiff),
    ("schemas/diff/v2.schema.json", ScenarioDiffV2),
    ("schemas/export/v1.schema.json", ExportManifest),
    ("schemas/optimization/export/v1.schema.json", OptimizationExportManifest),
    ("schemas/optimization/problem/v1.schema.json", OptimizationProblem),
    ("schemas/optimization/result/v1.schema.json", OptimizationResult),
    ("schemas/project/v1.schema.json", SystemProject),
    ("schemas/project/v2.schema.json", SystemProjectV2),
    ("schemas/reproducibility/v1.schema.json", ReproducibilityReport),
    ("schemas/run/v1.schema.json", AnalysisRun),
    ("schemas/run/v2.schema.json", AnalysisRunV2),
    ("schemas/validation/v1.schema.json", ValidationReport),
    ("schemas/validation/v2.schema.json", ValidationReportV2),
)

__all__ = ["SCHEMA_CONTRACTS"]
