"""Collect the inputs, results and diagnostics for one run."""

from cryoopt.analysis.cable_results import build_cable_results
from cryoopt.analysis.results import ThermalBudgetEvaluation
from cryoopt.application.model_evidence import load_model_evidence_snapshots
from cryoopt.application.project_preparation import PreparedProject
from cryoopt.application.run_context import RunContext
from cryoopt.application.run_provenance import build_catalog_snapshot
from cryoopt.contracts.model_selections import (
    SYSTEM_MODEL_IDS,
    selected_model_versions,
)
from cryoopt.contracts.run import (
    AnalysisRun,
    EngineIdentity,
    RunInput,
    RunNumericalPolicy,
    RunStatus,
)
from cryoopt.contracts.system import SystemDefinition
from cryoopt.io.run_fingerprints import scientific_payload_fingerprint
from cryoopt.io.run_integrity import seal_analysis_run
from cryoopt.normalization.project import (
    canonical_json_value,
    normalize_scenario_snapshot,
)
from cryoopt.version import (
    DOCUMENT_HASH_POLICY,
    PROJECT_FINGERPRINT_POLICY,
    RESULT_FINGERPRINT_POLICY,
    SCENARIO_FINGERPRINT_POLICY,
    __version__,
)

_EMPTY_HASH = "sha256:" + "0" * 64


def build_analysis_run(
    prepared: PreparedProject,
    scenario_id: str,
    evaluation: ThermalBudgetEvaluation,
    context: RunContext,
) -> AnalysisRun:
    source_scenario = next(
        item
        for item in prepared.source_project.scenarios
        if item.scenario_id == scenario_id
    )
    calculation_scenario = next(
        item
        for item in prepared.calculation_project.scenarios
        if item.scenario_id == scenario_id
    )
    normalized = normalize_scenario_snapshot(
        prepared.source_project,
        prepared.calculation_project,
        scenario_id,
    )
    normalized_snapshot = canonical_json_value(normalized.scientific_content)
    project_snapshot = canonical_json_value(
        prepared.normalized_project.scientific_content
    )
    if not isinstance(normalized_snapshot, dict) or not isinstance(
        project_snapshot, dict
    ):
        raise TypeError("normalized input snapshots must be JSON objects")
    system = evaluation.balances.system_balance
    trace = tuple(
        item
        for item in prepared.catalog_trace
        if item.path.startswith(f"/scenarios/{scenario_id}/")
    )
    draft = AnalysisRun(
        run_id=context.run_id,
        created_at_utc=context.created_at_utc,
        engine=EngineIdentity(package_version=__version__, build_id=context.build_id),
        input=RunInput(
            project_id=prepared.source_project.project_id,
            scenario_id=scenario_id,
            source_artifact_hash=prepared.source_checksum,
            source_project_snapshot=prepared.source_project,
            calculation_scenario_snapshot=calculation_scenario,
            project_fingerprint=prepared.project_fingerprint,
            project_fingerprint_policy=PROJECT_FINGERPRINT_POLICY,
            input_fingerprint=scientific_payload_fingerprint(normalized_snapshot),
            fingerprint_policy=SCENARIO_FINGERPRINT_POLICY,
            normalized_project_snapshot=project_snapshot,
            normalized_snapshot=normalized_snapshot,
        ),
        catalog_snapshot=build_catalog_snapshot(
            prepared.source_project,
            prepared.catalog_registry,
            trace,
        ),
        evidence_snapshot=load_model_evidence_snapshots(
            _selected_models(prepared, source_scenario.system)
        ),
        numerical_policy=_numerical_policy(prepared),
        contributions=evaluation.components.contributions,
        cable_results=build_cable_results(
            evaluation.components.cables,
            evaluation.components.contributions,
        ),
        stage_balances=evaluation.balances.stage_balances,
        system_balance=system,
        diagnostics=evaluation.diagnostics,
        status=RunStatus(
            calculation_status=system.calculation_status,
            applicability_status=system.applicability_status,
            evidence_status=system.evidence_status,
            feasibility_status=system.feasibility_status,
        ),
        result_fingerprint=_EMPTY_HASH,
        result_fingerprint_policy=RESULT_FINGERPRINT_POLICY,
        environment=context.environment,
        artifact_hash_policy=DOCUMENT_HASH_POLICY,
        artifact_hash=_EMPTY_HASH,
    )
    return seal_analysis_run(draft)


def _selected_models(
    prepared: PreparedProject, system: SystemDefinition
) -> dict[str, str]:
    versions = prepared.source_project.model_policy.model_versions
    model_ids = SYSTEM_MODEL_IDS | {
        model_id for model_id, _ in selected_model_versions(system)
    }
    return {model_id: versions[model_id] for model_id in model_ids}


def _numerical_policy(prepared: PreparedProject) -> RunNumericalPolicy:
    policy = prepared.source_project.model_policy
    return RunNumericalPolicy(
        policy_id=policy.numerical_policy.policy_id,
        policy_version=policy.numerical_policy.version,
        physical_constants_version=policy.physical_constants_version,
    )


__all__ = ["build_analysis_run"]
