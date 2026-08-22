"""Calculate the scenario fingerprint and the checksum of the saved file."""

from collections.abc import Sequence
from typing import cast

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.diff import (
    ReportOutcomeReference,
    RunOutcomeReference,
    ScenarioDiff,
)
from cryoopt.contracts.diff_v2 import ScenarioDiffV2
from cryoopt.io.run_fingerprints import (
    document_checksum,
    scientific_payload_fingerprint,
)


def diff_fingerprint(diff: ScenarioDiff) -> str:
    """Hash the numerical inputs and results without timestamps or run IDs."""
    return scientific_payload_fingerprint(_diff_payload(diff))


def diff_checksum(diff: ScenarioDiff) -> str:
    payload = diff.model_dump(mode="json", exclude_none=True)
    return document_checksum(payload)


def seal_scenario_diff[T: ScenarioDiff](
    diff: T,
) -> T:
    """Recompute the fingerprint before calculating the file checksum."""
    with_fingerprint = diff.model_copy(
        update={"comparison_fingerprint": diff_fingerprint(diff)}
    )
    return with_fingerprint.model_copy(
        update={"artifact_hash": diff_checksum(with_fingerprint)}
    )


def diff_checksums_match(diff: ScenarioDiff) -> bool:
    return diff.diff_fingerprint == diff_fingerprint(
        diff
    ) and diff.checksum == diff_checksum(diff)


def _diff_payload(diff: ScenarioDiff) -> dict[str, object]:
    payload = {
        "comparison_schema_version": diff.comparison_schema_version,
        "engine_package_version": diff.engine.package_version,
        "project_id": diff.project_id,
        "project_fingerprint": diff.project_fingerprint,
        "project_fingerprint_policy": diff.project_fingerprint_policy,
        "scenario_outcomes": [_stable_outcome(item) for item in diff.scenario_outcomes],
        "baseline_scenario_id": diff.baseline_scenario_id,
        "metrics": _contracts_json(diff.metrics),
        "comparison_status": diff.status.value,
        "diagnostics": [_stable_diagnostic(item) for item in diff.diagnostics],
    }
    if isinstance(diff, ScenarioDiffV2):
        payload["operating_cases"] = _contracts_json(diff.operating_cases)
        payload["costs"] = _contracts_json(diff.costs)
    return payload


def _stable_outcome(
    outcome: RunOutcomeReference | ReportOutcomeReference,
) -> dict[str, object]:
    stable: dict[str, object] = {
        "outcome_type": outcome.outcome_type,
        "scenario_id": outcome.scenario_id,
        "basis": _contract_json(outcome.basis),
        "status": _contract_json(outcome.status)
        if isinstance(outcome, RunOutcomeReference)
        else outcome.status.value,
    }
    if isinstance(outcome, RunOutcomeReference):
        stable.update(
            input_fingerprint=outcome.input_fingerprint,
            result_fingerprint=outcome.result_fingerprint,
            stage_ids=list(outcome.stage_ids),
            cable_statuses=_contracts_json(outcome.cable_statuses),
        )
    return stable


def _stable_diagnostic(diagnostic: Diagnostic) -> dict[str, object]:
    return {
        "code": diagnostic.code,
        "severity": diagnostic.severity.value,
        "path": diagnostic.path,
        "object_id": diagnostic.object_id,
        "context": diagnostic.model_dump(mode="json")["context"],
        "caused_by": diagnostic.caused_by,
    }


def _contract_json(value: FrozenContract) -> dict[str, object]:
    return cast(dict[str, object], value.model_dump(mode="json", exclude_none=True))


def _contracts_json(values: Sequence[FrozenContract]) -> list[dict[str, object]]:
    return [_contract_json(item) for item in values]


__all__ = [
    "diff_checksum",
    "diff_checksums_match",
    "diff_fingerprint",
    "seal_scenario_diff",
]
