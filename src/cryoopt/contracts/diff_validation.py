"""Check the baseline, outcomes and model versions in a saved scenario diff."""

from cryoopt.contracts.diagnostics import Severity
from cryoopt.contracts.diff import (
    DiffStatus,
    ScenarioDiff,
)
from cryoopt.contracts.diff_metric_validation import (
    derive_diff_status,
    validate_metric_rows,
)
from cryoopt.version import (
    DIFF_FINGERPRINT_POLICY,
    DIFF_FINGERPRINT_POLICY_V2,
    DOCUMENT_HASH_POLICY,
    PROJECT_FINGERPRINT_POLICY,
    PROJECT_FINGERPRINT_POLICY_V2,
)


def validate_diff(diff: ScenarioDiff) -> None:
    _validate_policies(diff)
    scenario_ids = tuple(item.scenario_id for item in diff.scenario_outcomes)
    if scenario_ids != tuple(sorted(set(scenario_ids))):
        raise ValueError("scenario outcomes must be unique and ordered")
    if scenario_ids.count(diff.baseline_scenario_id) != 1:
        raise ValueError("scenario diff must identify exactly one baseline outcome")
    baseline = next(
        item
        for item in diff.scenario_outcomes
        if item.scenario_id == diff.baseline_scenario_id
    )
    baseline_identity = (
        baseline.basis.project_id,
        baseline.basis.source_checksum,
        baseline.basis.project_fingerprint,
        baseline.basis.fingerprint_policy,
    )
    document_identity = (
        diff.project_id,
        diff.source_checksum,
        diff.project_fingerprint,
        diff.project_fingerprint_policy,
    )
    if baseline_identity != document_identity:
        raise ValueError("project identity must match the baseline basis")
    if baseline.basis.engine != diff.engine:
        raise ValueError("analysis engine must match the baseline basis engine")
    if diff.status is not DiffStatus.FAILED and any(
        item.basis != baseline.basis for item in diff.scenario_outcomes
    ):
        raise ValueError("non-failed scenario outcomes must share one basis")
    dependencies = diff.environment.dependencies
    if dependencies != tuple(sorted(set(dependencies))):
        raise ValueError("dependencies must be unique and ordered")
    diagnostic_keys = tuple(
        (item.path, item.code, item.object_id or "") for item in diff.diagnostics
    )
    if diagnostic_keys != tuple(sorted(set(diagnostic_keys))):
        raise ValueError("scenario diagnostics must be unique and ordered")

    has_error = any(item.severity is Severity.ERROR for item in diff.diagnostics)
    if has_error:
        if diff.metrics:
            raise ValueError("failed scenario diff cannot contain metric rows")
        expected_status = DiffStatus.FAILED
    else:
        validate_metric_rows(diff)
        expected_status = derive_diff_status(diff)
    if diff.status is not expected_status:
        raise ValueError("scenario diff status must match outcomes and metrics")


def _validate_policies(diff: ScenarioDiff) -> None:
    expected_project_policy = (
        PROJECT_FINGERPRINT_POLICY_V2
        if int(diff.comparison_schema_version) == 2
        else PROJECT_FINGERPRINT_POLICY
    )
    if diff.project_fingerprint_policy != expected_project_policy:
        raise ValueError("scenario diff uses an unsupported project fingerprint policy")
    if any(
        item.basis.fingerprint_policy != diff.project_fingerprint_policy
        for item in diff.scenario_outcomes
    ):
        raise ValueError("scenario outcome project policies must match")
    expected_fingerprint_policy = (
        DIFF_FINGERPRINT_POLICY_V2
        if int(diff.comparison_schema_version) == 2
        else DIFF_FINGERPRINT_POLICY
    )
    policies = (
        (diff.comparison_fingerprint_policy, expected_fingerprint_policy),
        (diff.artifact_hash_policy, DOCUMENT_HASH_POLICY),
    )
    if any(actual != expected for actual, expected in policies):
        raise ValueError("scenario diff uses an unsupported fingerprint policy")
