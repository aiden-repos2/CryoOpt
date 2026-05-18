"""Create immutable analysis runs through the shared preparation path."""

from pathlib import Path

from cryoopt.analysis.thermal_budget import evaluate_thermal_budget
from cryoopt.application.project_preparation import (
    PreparedProject,
    prepare_project_bytes,
    prepare_project_file,
)
from cryoopt.application.project_source import (
    ParsedProject,
    parse_project_bytes,
    parse_project_file,
)
from cryoopt.application.run_builder import build_analysis_run
from cryoopt.application.run_context import RunContext, default_run_context
from cryoopt.application.scenario_preparation import prepare_project_scenario
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport


class ScenarioSelectionError(ValueError):
    """The analysis request does not identify exactly one project scenario."""


type AnalysisOutcome = AnalysisRun | ValidationReport


def analyze_project_file(
    path: str | Path,
    *,
    scenario_id: str | None = None,
    catalog_registry: CatalogRegistry | None = None,
    context: RunContext | None = None,
) -> AnalysisOutcome:
    if scenario_id is not None:
        parsed = parse_project_file(path)
        if isinstance(parsed, ValidationReport):
            return parsed
        return _analyze_parsed_scenario(
            parsed,
            scenario_id,
            catalog_registry=catalog_registry,
            context=context,
        )
    prepared = prepare_project_file(path, catalog_registry=catalog_registry)
    if isinstance(prepared, ValidationReport):
        return prepared
    return analyze_prepared_project(prepared, scenario_id=scenario_id, context=context)


def analyze_project_bytes(
    data: bytes,
    *,
    scenario_id: str | None = None,
    source_name: str = "project.json",
    source_path: str | Path | None = None,
    catalog_registry: CatalogRegistry | None = None,
    context: RunContext | None = None,
) -> AnalysisOutcome:
    if scenario_id is not None:
        parsed = parse_project_bytes(
            data,
            source_name=source_name,
            source_path=Path(source_path) if source_path is not None else None,
        )
        if isinstance(parsed, ValidationReport):
            return parsed
        return _analyze_parsed_scenario(
            parsed,
            scenario_id,
            catalog_registry=catalog_registry,
            context=context,
        )
    prepared = prepare_project_bytes(
        data,
        source_name=source_name,
        source_path=source_path,
        catalog_registry=catalog_registry,
    )
    if isinstance(prepared, ValidationReport):
        return prepared
    return analyze_prepared_project(prepared, scenario_id=scenario_id, context=context)


def _analyze_parsed_scenario(
    parsed: ParsedProject,
    scenario_id: str,
    *,
    catalog_registry: CatalogRegistry | None,
    context: RunContext | None,
) -> AnalysisOutcome:
    selected_id = _selected_scenario_id(parsed, scenario_id)
    prepared = prepare_project_scenario(
        parsed,
        selected_id,
        catalog_registry=catalog_registry,
    )
    if isinstance(prepared, ValidationReport):
        return prepared
    return analyze_prepared_project(
        prepared,
        scenario_id=selected_id,
        context=context,
    )


def analyze_prepared_project(
    prepared: PreparedProject,
    *,
    scenario_id: str | None = None,
    context: RunContext | None = None,
) -> AnalysisRun:
    selected_id = _selected_scenario_id(prepared, scenario_id)
    scenario = next(
        item
        for item in prepared.normalized_inputs.scenarios
        if item.scenario_id == selected_id
    )
    evaluation = evaluate_thermal_budget(scenario)
    return build_analysis_run(
        prepared,
        selected_id,
        evaluation,
        context or default_run_context(),
    )


def _selected_scenario_id(
    prepared: PreparedProject | ParsedProject,
    supplied: str | None,
) -> str:
    scenario_ids = tuple(item.scenario_id for item in prepared.source_project.scenarios)
    if supplied is None:
        if len(scenario_ids) != 1:
            raise ScenarioSelectionError(
                "scenario_id is required for a project with multiple scenarios"
            )
        return scenario_ids[0]
    if supplied not in scenario_ids:
        raise ScenarioSelectionError(f"unknown scenario_id: {supplied}")
    return supplied


__all__ = [
    "AnalysisOutcome",
    "ScenarioSelectionError",
    "analyze_prepared_project",
    "analyze_project_bytes",
    "analyze_project_file",
]
