"""Compare selected project scenarios through the shared analysis path."""

from collections.abc import Mapping, Sequence
from pathlib import Path

from cryoopt.analysis import (
    UnavailableScenario,
    comparable_from_analysis_run,
    compare_named_scenarios,
)
from cryoopt.analysis.diff_models import ScenarioOutcome
from cryoopt.application.analyze_project import analyze_prepared_project
from cryoopt.application.diff_basis import project_diff_basis
from cryoopt.application.diff_builder import build_scenario_diff
from cryoopt.application.diff_context import (
    DiffContext,
    default_diff_context,
)
from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.project_preparation import (
    PreparedProject,
)
from cryoopt.application.project_source import (
    ParsedProject,
    parse_project_bytes,
    parse_project_file,
)
from cryoopt.application.run_context import RunContext, default_run_context
from cryoopt.application.scenario_preparation import prepare_project_scenario
from cryoopt.catalogs.registry import CatalogRegistry
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport


class DiffSelectionError(ValueError):
    """The baseline or selected scenarios are invalid."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


type ProjectDiffOutcome = ScenarioDiff | ValidationReport


def compare_project_file(
    path: str | Path,
    *,
    baseline_scenario_id: str,
    scenario_ids: Sequence[str] | None = None,
    catalog_registry: CatalogRegistry | None = None,
    context: DiffContext | None = None,
    run_contexts: Mapping[str, RunContext] | None = None,
) -> ProjectDiffOutcome:
    parsed = parse_project_file(path)
    if isinstance(parsed, ValidationReport):
        return parsed
    return _compare_parsed_project(
        parsed,
        baseline_scenario_id=baseline_scenario_id,
        scenario_ids=scenario_ids,
        catalog_registry=catalog_registry,
        context=context,
        run_contexts=run_contexts,
    ).diff


def compare_project_bytes(
    data: bytes,
    *,
    baseline_scenario_id: str,
    scenario_ids: Sequence[str] | None = None,
    source_name: str = "project.json",
    source_path: str | Path | None = None,
    catalog_registry: CatalogRegistry | None = None,
    context: DiffContext | None = None,
    run_contexts: Mapping[str, RunContext] | None = None,
) -> ProjectDiffOutcome:
    outcome = compare_project_execution_bytes(
        data,
        baseline_scenario_id=baseline_scenario_id,
        scenario_ids=scenario_ids,
        source_name=source_name,
        source_path=source_path,
        catalog_registry=catalog_registry,
        context=context,
        run_contexts=run_contexts,
    )
    return outcome.diff if isinstance(outcome, DiffExecution) else outcome


def compare_project_execution_bytes(
    data: bytes,
    *,
    baseline_scenario_id: str,
    scenario_ids: Sequence[str] | None = None,
    source_name: str = "project.json",
    source_path: str | Path | None = None,
    catalog_registry: CatalogRegistry | None = None,
    context: DiffContext | None = None,
    run_contexts: Mapping[str, RunContext] | None = None,
) -> DiffExecution | ValidationReport:
    """Compare once, retaining exact outcomes for plots and reports without reruns."""
    parsed = parse_project_bytes(
        data,
        source_name=source_name,
        source_path=Path(source_path) if source_path is not None else None,
    )
    if isinstance(parsed, ValidationReport):
        return parsed
    return _compare_parsed_project(
        parsed,
        baseline_scenario_id=baseline_scenario_id,
        scenario_ids=scenario_ids,
        catalog_registry=catalog_registry,
        context=context,
        run_contexts=run_contexts,
    )


def compare_prepared_project(
    prepared: PreparedProject,
    *,
    baseline_scenario_id: str,
    scenario_ids: Sequence[str] | None = None,
    context: DiffContext | None = None,
    run_contexts: Mapping[str, RunContext] | None = None,
) -> ScenarioDiff:
    selected = _selected_scenario_ids(prepared, baseline_scenario_id, scenario_ids)
    contexts = _selected_run_contexts(selected, run_contexts)
    runs = tuple(
        analyze_prepared_project(
            prepared,
            scenario_id=scenario_id,
            context=contexts.get(scenario_id),
        )
        for scenario_id in selected
    )
    diff = compare_named_scenarios(
        tuple(comparable_from_analysis_run(run) for run in runs),
        baseline_scenario_id=baseline_scenario_id,
    )
    return build_scenario_diff(
        prepared,
        runs,
        diff,
        context or default_diff_context(),
    )


def _compare_parsed_project(
    parsed: ParsedProject,
    *,
    baseline_scenario_id: str,
    scenario_ids: Sequence[str] | None,
    catalog_registry: CatalogRegistry | None,
    context: DiffContext | None,
    run_contexts: Mapping[str, RunContext] | None,
) -> DiffExecution:
    selected = _selected_scenario_ids(parsed, baseline_scenario_id, scenario_ids)
    supplied_contexts = _selected_run_contexts(selected, run_contexts)
    actual_contexts = {
        scenario_id: supplied_contexts.get(scenario_id) or default_run_context()
        for scenario_id in selected
    }
    runs: list[AnalysisRun] = []
    reports: dict[str, ValidationReport] = {}
    outcomes: list[ScenarioOutcome] = []
    for scenario_id in selected:
        prepared = prepare_project_scenario(
            parsed,
            scenario_id,
            catalog_registry=catalog_registry,
        )
        run_context = actual_contexts[scenario_id]
        if isinstance(prepared, ValidationReport):
            reports[scenario_id] = prepared
            outcomes.append(
                UnavailableScenario(
                    scenario_id=scenario_id,
                    basis=project_diff_basis(parsed, run_context),
                    diagnostics=prepared.diagnostics,
                    source_report_fingerprint=prepared.checksum,
                )
            )
            continue
        run = analyze_prepared_project(
            prepared,
            scenario_id=scenario_id,
            context=run_context,
        )
        runs.append(run)
        outcomes.append(comparable_from_analysis_run(run))
    diff = compare_named_scenarios(
        tuple(outcomes),
        baseline_scenario_id=baseline_scenario_id,
    )
    document = build_scenario_diff(
        parsed,
        tuple(runs),
        diff,
        context or default_diff_context(),
        reports=reports,
    )
    return DiffExecution(document, tuple(runs), tuple(reports.values()))


def _selected_scenario_ids(
    prepared: PreparedProject | ParsedProject,
    baseline_scenario_id: str,
    supplied: Sequence[str] | None,
) -> tuple[str, ...]:
    available = tuple(item.scenario_id for item in prepared.source_project.scenarios)
    selected = available if supplied is None else tuple(supplied)
    if len(selected) < 2:
        raise DiffSelectionError(
            "COMPARISON_REQUIRES_MULTIPLE_SCENARIOS",
            "at least two scenarios are required to compare",
        )
    if len(set(selected)) != len(selected):
        raise DiffSelectionError(
            "COMPARISON_SCENARIO_DUPLICATE",
            "selected scenario identifiers must be unique",
        )
    unknown = tuple(sorted(set(selected) - set(available)))
    if unknown:
        raise DiffSelectionError(
            "COMPARISON_SCENARIO_UNKNOWN",
            f"unknown scenario_id: {unknown[0]}",
        )
    if baseline_scenario_id not in selected:
        raise DiffSelectionError(
            "COMPARISON_BASELINE_MISSING",
            "baseline scenario must be included in the selected scenarios",
        )
    return tuple(sorted(selected))


def _selected_run_contexts(
    selected: tuple[str, ...],
    supplied: Mapping[str, RunContext] | None,
) -> Mapping[str, RunContext]:
    if supplied is None:
        return {}
    if set(supplied) != set(selected):
        raise DiffSelectionError(
            "COMPARISON_RUN_CONTEXT_MISMATCH",
            "run contexts must match the selected scenarios exactly",
        )
    return supplied


__all__ = [
    "DiffSelectionError",
    "ProjectDiffOutcome",
    "compare_prepared_project",
    "compare_project_bytes",
    "compare_project_execution_bytes",
    "compare_project_file",
]
