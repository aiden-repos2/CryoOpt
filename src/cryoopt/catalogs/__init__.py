"""Built-in, non-numerical catalog metadata."""

from cryoopt.catalogs.cable_templates import (
    BUILTIN_CABLE_TEMPLATES,
    CUSTOM_COMPOSITE,
    FLEXIBLE_COAX,
    SEMI_RIGID_COAX,
    SINGLE_WIRE,
    TWISTED_PAIR,
    CableConstituentProperty,
    CableConstituentRole,
    CableConstructionTemplate,
    ConstituentRequirement,
    get_cable_template,
)
from cryoopt.catalogs.project_resolution import (
    CatalogResolutionTraceEntry,
    ResolvedProjectCatalogs,
    resolve_project_catalogs,
)
from cryoopt.catalogs.registry import (
    CatalogRecord,
    CatalogRecordEntry,
    CatalogRegistry,
    CatalogResolutionError,
    CatalogSnapshot,
)

__all__ = [
    "BUILTIN_CABLE_TEMPLATES",
    "CUSTOM_COMPOSITE",
    "FLEXIBLE_COAX",
    "SEMI_RIGID_COAX",
    "SINGLE_WIRE",
    "TWISTED_PAIR",
    "CableConstituentProperty",
    "CableConstituentRole",
    "CableConstructionTemplate",
    "CatalogRecord",
    "CatalogRecordEntry",
    "CatalogRegistry",
    "CatalogResolutionError",
    "CatalogResolutionTraceEntry",
    "CatalogSnapshot",
    "ConstituentRequirement",
    "ResolvedProjectCatalogs",
    "get_cable_template",
    "resolve_project_catalogs",
]
