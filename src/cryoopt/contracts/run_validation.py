"""Cross-field admissibility checks for persisted analysis runs."""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from cryoopt.contracts.catalog_snapshot_validation import validate_catalog_snapshot
from cryoopt.contracts.model_selections import SYSTEM_MODEL_IDS, selected_model_versions
from cryoopt.contracts.project import Scenario
from cryoopt.contracts.provenance import EvidenceStatus
from cryoopt.version import (
    DOCUMENT_HASH_POLICY,
    PROJECT_FINGERPRINT_POLICY,
    PROJECT_FINGERPRINT_POLICY_V2,
    RESULT_FINGERPRINT_POLICY,
    RESULT_FINGERPRINT_POLICY_V2,
    SCENARIO_FINGERPRINT_POLICY,
    SCENARIO_FINGERPRINT_POLICY_V2,
)

if TYPE_CHECKING:
    from cryoopt.contracts.run import AnalysisRun

_EVIDENCE_ORDER = {
    EvidenceStatus.NOT_ASSESSED: 0,
    EvidenceStatus.UNREVIEWED: 1,
    EvidenceStatus.VERIFIED: 2,
    EvidenceStatus.VALIDATED: 3,
}


def validate_analysis_run(run: "AnalysisRun") -> None:
    project = run.input.source_project_snapshot
    if run.input.project_id != project.project_id:
        raise ValueError("run project ID must match its source snapshot")
    scenarios = tuple(
        item for item in project.scenarios if item.scenario_id == run.input.scenario_id
    )
    if len(scenarios) != 1:
        raise ValueError("run scenario must exist exactly once in its source snapshot")
    _validate_policy_ids(run)
    _validate_project_policy(run)
    expected_models = _selected_models(run, scenarios[0])
    _validate_order_and_identity(run, expected_models)
    _validate_result_links(run, scenarios[0])
    _validate_evidence(run, scenarios[0])


def _validate_policy_ids(run: "AnalysisRun") -> None:
    second = int(run.run_schema_version) == 2
    expected = (
        (
            run.input.project_fingerprint_policy,
            PROJECT_FINGERPRINT_POLICY_V2 if second else PROJECT_FINGERPRINT_POLICY,
        ),
        (
            run.input.fingerprint_policy,
            SCENARIO_FINGERPRINT_POLICY_V2 if second else SCENARIO_FINGERPRINT_POLICY,
        ),
        (
            run.result_fingerprint_policy,
            RESULT_FINGERPRINT_POLICY_V2 if second else RESULT_FINGERPRINT_POLICY,
        ),
        (run.artifact_hash_policy, DOCUMENT_HASH_POLICY),
    )
    if any(actual != supported for actual, supported in expected):
        raise ValueError("run uses an unsupported fingerprint policy")


def _validate_project_policy(run: "AnalysisRun") -> None:
    policy = run.input.source_project_snapshot.model_policy
    numerical = run.numerical_policy
    if (
        numerical.policy_id != policy.numerical_policy.policy_id
        or numerical.policy_version != policy.numerical_policy.version
        or numerical.physical_constants_version != policy.physical_constants_version
    ):
        raise ValueError("run numerical policy must match its source project")
    if run.environment.dependencies != tuple(sorted(set(run.environment.dependencies))):
        raise ValueError("run dependencies must be unique and ordered")


def _selected_models(run: "AnalysisRun", scenario: Scenario) -> dict[str, str]:
    system = scenario.system
    project_versions = run.input.source_project_snapshot.model_policy.model_versions
    selected = dict(selected_model_versions(system))
    for model_id in SYSTEM_MODEL_IDS:
        selected[model_id] = project_versions[model_id]
    if int(run.run_schema_version) == 2:
        study = getattr(scenario, "study", None)
        if study is not None:
            for request in (
                study.device,
                study.fit,
                study.circulation,
                study.envelope,
                study.cost,
            ):
                if request is not None:
                    selected[request.model_id] = request.model_version
    return selected


def _validate_order_and_identity(
    run: "AnalysisRun", expected_models: dict[str, str]
) -> None:
    _require_ordered_unique(
        run.contributions, lambda item: item.contribution_id, "contributions"
    )
    _require_ordered_unique(
        run.cable_results, lambda item: item.cable_id, "cable results"
    )
    _require_ordered_unique(
        run.stage_balances, lambda item: item.stage_id, "stage balances"
    )
    _require_ordered_unique(
        run.catalog_snapshot,
        lambda item: (item.catalog_id, item.record_id, item.record_version),
        "catalog snapshot",
    )
    _require_ordered_unique(
        run.evidence_snapshot, lambda item: item.model_id, "evidence snapshot"
    )
    diagnostic_keys = tuple(
        (item.path, item.code, item.object_id or "") for item in run.diagnostics
    )
    if diagnostic_keys != tuple(sorted(diagnostic_keys)):
        raise ValueError("run diagnostics must use canonical ordering")
    evidence_models = {
        item.model_id: item.model_version for item in run.evidence_snapshot
    }
    if evidence_models != expected_models:
        raise ValueError("run evidence must pin every selected model exactly once")
    for contribution in run.contributions:
        if expected_models.get(contribution.model_id) != contribution.model_version:
            raise ValueError("run result model version must match the project policy")
    for cable_result in run.cable_results:
        if expected_models.get(cable_result.model_id) != cable_result.model_version:
            raise ValueError("run result model version must match the project policy")


def _validate_result_links(run: "AnalysisRun", scenario: Scenario) -> None:
    system = run.system_balance
    expected_cables = tuple(
        sorted(item.cable_id for item in scenario.system.cable_assemblies)
    )
    actual_cables = tuple(item.cable_id for item in run.cable_results)
    if actual_cables != expected_cables:
        raise ValueError(
            "run must contain exactly one cable result per source assembly"
        )
    if any(item.cable_metrics is not None for item in run.contributions):
        raise ValueError("aggregate cable metrics belong only in cable results")
    if tuple(item.stage_id for item in run.stage_balances) != system.stage_ids:
        raise ValueError("run stages must match the system balance")
    status_values = (
        run.status.calculation_status,
        run.status.applicability_status,
        run.status.evidence_status,
        run.status.feasibility_status,
    )
    system_values = (
        system.calculation_status,
        system.applicability_status,
        system.evidence_status,
        system.feasibility_status,
    )
    if status_values != system_values:
        raise ValueError("run status must match the system balance")
    if int(run.run_schema_version) == 2:
        from cryoopt.contracts.run_v2 import AnalysisRunV2

        if not isinstance(run, AnalysisRunV2):
            raise ValueError("version-two run requires its versioned contract")
        study = getattr(scenario, "study", None)
        results = run.study_results
        for name in ("device", "fit", "circulation", "envelope", "cost"):
            requested = study is not None and getattr(study, name) is not None
            produced = getattr(results, name) is not None
            if requested != produced:
                raise ValueError(f"run {name} result must match its request")
        if (getattr(scenario, "operating_case", None) is None) != (
            results.operating_case is None
        ):
            raise ValueError("run operating-case result must match its source")
    for stage in run.stage_balances:
        expected = tuple(
            item.contribution_id
            for item in run.contributions
            if stage.stage_id in item.endpoint_node_ids
            or stage.stage_id == item.receiving_stage_id
        )
        if stage.contribution_ids != expected:
            raise ValueError("stage contribution IDs must match run contributions")
    for cable in run.cable_results:
        expected = tuple(
            item.contribution_id
            for item in run.contributions
            if item.owner_id == cable.cable_id
        )
        if cable.contribution_ids != expected:
            raise ValueError("cable result must reference all owned segments")


def _validate_evidence(run: "AnalysisRun", scenario: Scenario) -> None:
    thermal_model_ids = set(SYSTEM_MODEL_IDS)
    thermal_model_ids.update(
        model_id for model_id, _ in selected_model_versions(scenario.system)
    )
    supporting = tuple(
        reference.status
        for item in run.evidence_snapshot
        if item.model_id in thermal_model_ids
        for reference in (item.model_card, *item.validation_evidence)
    )
    if supporting and _EVIDENCE_ORDER[run.status.evidence_status] > min(
        _EVIDENCE_ORDER[item] for item in supporting
    ):
        raise ValueError("run evidence status exceeds its pinned evidence")
    manifests = {
        item.catalog_id: item
        for item in run.input.source_project_snapshot.catalog_manifests
    }
    validate_catalog_snapshot(scenario, run.catalog_snapshot)
    for entry in run.catalog_snapshot:
        manifest = manifests.get(entry.catalog_id)
        if (
            manifest is None
            or entry.catalog_version != manifest.catalog_version
            or entry.manifest_hash != manifest.content_hash
            or entry.licensing_status is not manifest.expected_licensing_status
        ):
            raise ValueError("run catalog snapshot must match source manifest pins")
        if (
            _EVIDENCE_ORDER[entry.evidence_status]
            > _EVIDENCE_ORDER[manifest.expected_evidence_status]
        ):
            raise ValueError("run catalog evidence exceeds its manifest pin")


def _require_ordered_unique(
    items: tuple[Any, ...],
    key: Callable[[Any], str | tuple[str, ...]],
    label: str,
) -> None:
    values = tuple(key(item) for item in items)
    if values != tuple(sorted(set(values))):
        raise ValueError(f"run {label} must be unique and ordered")
