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
    DOCUMENT_HASH_POLICY,
    PROJECT_FINGERPRINT_POLICY,
)


def validate_diff(diff: ScenarioDiff) -> None:
    _validate_policies(diff)
    scenario_ids = tuple(item.scenario_id for item in diff.scenario_outcomes)
    if scenario_ids != tuple(sorted(set(scenario_ids))):
        raise ValueError("scenario outcomes must be unique and ordered")
    if scenario_ids.count(diff.baseline_scenario_id) != 1:
        raise ValueError("scenario diff must identify exactly one baseline outcome")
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
    policies = (
        (diff.project_fingerprint_policy, PROJECT_FINGERPRINT_POLICY),
        (diff.comparison_fingerprint_policy, DIFF_FINGERPRINT_POLICY),
        (diff.artifact_hash_policy, DOCUMENT_HASH_POLICY),
    )
    if any(actual != expected for actual, expected in policies):
        raise ValueError("scenario diff uses an unsupported fingerprint policy")
