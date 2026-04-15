"""Authoritative registry of CryoOpt's published JSON Schemas."""

from pydantic import BaseModel

from cryoopt.contracts.catalog_file import CatalogFile
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.export import ExportManifest
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.reproducibility import ReproducibilityReport
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport

SCHEMA_CONTRACTS: tuple[tuple[str, type[BaseModel]], ...] = (
    ("schemas/catalog/v1.schema.json", CatalogFile),
    ("schemas/diff/v1.schema.json", ScenarioDiff),
    ("schemas/export/v1.schema.json", ExportManifest),
    ("schemas/project/v1.schema.json", SystemProject),
    ("schemas/reproducibility/v1.schema.json", ReproducibilityReport),
    ("schemas/run/v1.schema.json", AnalysisRun),
    ("schemas/validation/v1.schema.json", ValidationReport),
)

__all__ = ["SCHEMA_CONTRACTS"]
