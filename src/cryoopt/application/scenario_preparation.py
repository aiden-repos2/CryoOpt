"""Independent preparation of one selected project scenario."""

from cryoopt.application.catalog_resources import load_project_catalogs
from cryoopt.application.project_failures import (
    catalog_failure,
    missing_catalog_failure,
    unit_failure,
)
from cryoopt.application.project_preparation import PreparedProject
from cryoopt.application.project_source import ParsedProject
from cryoopt.catalogs.project_resolution import resolve_project_scenario
from cryoopt.catalogs.registry import CatalogRegistry, CatalogResolutionError
from cryoopt.contracts.record_references import record_references
from cryoopt.contracts.validation import ValidationReport
from cryoopt.normalization.inputs import normalize_project_inputs
from cryoopt.units import UnitConversionError

type ScenarioPreparationOutcome = PreparedProject | ValidationReport


def prepare_project_scenario(
    parsed: ParsedProject,
    scenario_id: str,
    *,
    catalog_registry: CatalogRegistry | None = None,
) -> ScenarioPreparationOutcome:
    project = parsed.source_project
    scenario = next(
        item for item in project.scenarios if item.scenario_id == scenario_id
    )
    catalog_ids = frozenset(
        reference.catalog_id for reference in record_references(scenario.system)
    )
    registry = catalog_registry
    if catalog_ids and parsed.source_path is not None:
        try:
            registry = load_project_catalogs(
                parsed.source_path,
                project,
                bundled_registry=catalog_registry,
                catalog_ids=catalog_ids,
            )
        except CatalogResolutionError as exc:
            return catalog_failure(
                exc,
                project,
                parsed.source_name,
                parsed.source_checksum,
            )
    if catalog_ids and registry is None:
        return missing_catalog_failure(
            project,
            parsed.source_name,
            parsed.source_checksum,
        )
    actual_registry = registry or CatalogRegistry()
    try:
        resolved = resolve_project_scenario(project, scenario_id, actual_registry)
    except CatalogResolutionError as exc:
        return catalog_failure(
            exc,
            project,
            parsed.source_name,
            parsed.source_checksum,
        )
    try:
        normalized_inputs = normalize_project_inputs(resolved.calculation_project)
    except UnitConversionError as exc:
        return unit_failure(
            exc,
            parsed.source_name,
            parsed.source_checksum,
        )
    return PreparedProject(
        source_name=parsed.source_name,
        source_checksum=parsed.source_checksum,
        source_project=project,
        calculation_project=resolved.calculation_project,
        catalog_registry=actual_registry,
        catalog_trace=resolved.trace,
        normalized_project=parsed.normalized_project,
        normalized_inputs=normalized_inputs,
        project_fingerprint=parsed.project_fingerprint,
    )


__all__ = ["ScenarioPreparationOutcome", "prepare_project_scenario"]
