"""Prepare saved runs and thermal budgets for the same scenario checks."""

from cryoopt.analysis.cable_results import build_cable_results
from cryoopt.analysis.diff_models import (
    CapacitySourceConditions,
    CatalogManifestBasis,
    ComparableScenario,
    DiffBasis,
    EngineBasis,
)
from cryoopt.analysis.results import ThermalBudgetEvaluation
from cryoopt.contracts.capacity import InlineCapacityRecord
from cryoopt.contracts.run import AnalysisRun


def comparable_from_thermal_budget(
    *,
    scenario_id: str,
    basis: DiffBasis,
    result: ThermalBudgetEvaluation,
    source_result_fingerprint: str | None = None,
) -> ComparableScenario:
    """Attach explicit immutable context to an in-memory thermal budget."""
    return ComparableScenario(
        scenario_id=scenario_id,
        basis=basis,
        stage_balances=result.balances.stage_balances,
        system_balance=result.balances.system_balance,
        diagnostics=result.diagnostics,
        source_result_fingerprint=source_result_fingerprint,
        cable_results=build_cable_results(
            result.components.cables, result.components.contributions
        ),
    )


def comparable_from_analysis_run(run: AnalysisRun) -> ComparableScenario:
    """Read the model, catalog and numerical settings from a saved run."""
    project = run.input.source_project_snapshot
    stage_ids = {stage.stage_id for stage in run.stage_balances}
    basis = DiffBasis(
        project_id=run.input.project_id,
        source_checksum=run.input.source_checksum,
        project_fingerprint=run.input.project_fingerprint,
        fingerprint_policy=run.input.project_fingerprint_policy,
        engine=EngineBasis(
            package_version=run.engine.package_version,
            build_id=run.engine.build_id,
        ),
        model_versions=tuple(project.model_policy.model_versions.items()),
        catalog_manifests=tuple(
            CatalogManifestBasis(
                catalog_id=item.catalog_id,
                catalog_version=item.catalog_version,
                manifest_hash=item.content_hash,
            )
            for item in project.catalog_manifests
        ),
        numerical_policy_id=run.numerical_policy.policy_id,
        numerical_policy_version=run.numerical_policy.policy_version,
        physical_constants_version=run.numerical_policy.physical_constants_version,
    )
    return ComparableScenario(
        scenario_id=run.input.scenario_id,
        basis=basis,
        stage_balances=run.stage_balances,
        system_balance=run.system_balance,
        diagnostics=run.diagnostics,
        source_result_fingerprint=run.result_fingerprint,
        cable_results=run.cable_results,
        capacity_conditions=tuple(
            CapacitySourceConditions(
                stage_id=node.node_id,
                source_conditions=tuple(sorted(node.capacity.record.source_conditions)),
                held_constant_conditions=tuple(
                    sorted(node.capacity.record.held_constant_conditions)
                ),
            )
            for node in run.input.calculation_scenario_snapshot.system.nodes
            if node.node_id in stage_ids
            and node.capacity is not None
            and isinstance(node.capacity.record, InlineCapacityRecord)
        ),
    )
