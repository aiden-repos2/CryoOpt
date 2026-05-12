"""Load only catalog resources reached while expanding one scenario."""

from pathlib import Path

from cryoopt.application.catalog_resources import load_project_catalogs
from cryoopt.catalogs.project_resolution import (
    ResolvedProjectCatalogs,
    resolve_project_scenario,
)
from cryoopt.catalogs.registry import CatalogRegistry, CatalogResolutionError
from cryoopt.contracts.project import SystemProject


def resolve_scenario_catalogs(
    project_path: Path,
    project: SystemProject,
    scenario_id: str,
    registry: CatalogRegistry | None,
) -> tuple[ResolvedProjectCatalogs, CatalogRegistry]:
    """Follow declared cable-to-material references without loading unused catalogs."""
    actual_registry = registry or CatalogRegistry()
    loaded: set[str] = set()
    while True:
        try:
            resolved = resolve_project_scenario(project, scenario_id, actual_registry)
        except CatalogResolutionError as exc:
            catalog_id = exc.context.get("catalog_id")
            if (
                exc.code not in {"CAT_CATALOG_MISSING", "CAT_CATALOG_VERSION_MISMATCH"}
                or not isinstance(catalog_id, str)
                or catalog_id in loaded
            ):
                raise
            actual_registry = load_project_catalogs(
                project_path,
                project,
                bundled_registry=(
                    actual_registry if registry is not None or loaded else None
                ),
                catalog_ids=frozenset({catalog_id}),
            )
            loaded.add(catalog_id)
        else:
            return resolved, actual_registry
