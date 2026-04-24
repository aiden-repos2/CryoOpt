"""Verify the numerical results and the complete saved run separately."""

from collections.abc import Sequence
from typing import cast

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.model_selections import SYSTEM_MODEL_IDS, selected_model_versions
from cryoopt.contracts.project import SystemProject
from cryoopt.contracts.record_references import record_references
from cryoopt.contracts.run import AnalysisRun, CatalogSnapshotEntry
from cryoopt.io.model_evidence import verify_model_evidence_snapshots
from cryoopt.io.run_fingerprints import (
    document_checksum,
    scientific_payload_fingerprint,
)
from cryoopt.json_types import JsonValue
from cryoopt.normalization.project import (
    canonical_json_value,
    normalize_authored_project,
    normalize_scenario_snapshot,
)


def result_fingerprint(run: AnalysisRun) -> str:
    """Hash inputs and results without run IDs or timestamps."""
    return scientific_payload_fingerprint(_result_payload(run))


def run_checksum(run: AnalysisRun) -> str:
    payload = run.model_dump(mode="json", exclude_none=True)
    return document_checksum(payload)


def seal_analysis_run(run: AnalysisRun) -> AnalysisRun:
    """Return the run with identities derived from its current content."""
    verify_run_model_evidence(run)
    with_result = run.model_copy(update={"result_fingerprint": result_fingerprint(run)})
    return with_result.model_copy(update={"artifact_hash": run_checksum(with_result)})


def verify_run_model_evidence(run: AnalysisRun) -> None:
    """Check run evidence against the package resource selected by source intent."""
    scenarios = tuple(
        item
        for item in run.input.source_project_snapshot.scenarios
        if item.scenario_id == run.input.scenario_id
    )
    if len(scenarios) != 1:
        raise ValueError("run scenario must select one authoritative evidence set")
    selected = dict(selected_model_versions(scenarios[0].system))
    policy = run.input.source_project_snapshot.model_policy.model_versions
    for model_id in SYSTEM_MODEL_IDS:
        selected[model_id] = policy[model_id]
    verify_model_evidence_snapshots(selected, run.evidence_snapshot)


def identities_match(run: AnalysisRun) -> bool:
    try:
        project = authored_project_snapshot(run)
        scenario = selected_scenario_snapshot(run)
        snapshots = run.input.model_dump(mode="json")
        project_matches = snapshots["normalized_project_snapshot"] == project
        scenario_matches = snapshots["normalized_snapshot"] == scenario
        fingerprints_match = (
            scientific_payload_fingerprint(project) == run.input.project_fingerprint
            and scientific_payload_fingerprint(scenario) == run.input.input_fingerprint
        )
        source_matches = source_scenario_matches_calculation(run)
    except (TypeError, ValueError):
        return False
    return (
        project_matches
        and scenario_matches
        and fingerprints_match
        and source_matches
        and run.result_fingerprint == result_fingerprint(run)
        and run.checksum == run_checksum(run)
    )


def authored_project_snapshot(run: AnalysisRun) -> dict[str, JsonValue]:
    normalized = normalize_authored_project(run.input.source_project_snapshot)
    value = canonical_json_value(normalized.scientific_content)
    if not isinstance(value, dict):
        raise TypeError("normalized authored project must be a JSON object")
    return value


def selected_scenario_snapshot(run: AnalysisRun) -> dict[str, JsonValue]:
    source = run.input.source_project_snapshot
    calculation = _calculation_project(run)
    normalized = normalize_scenario_snapshot(
        source,
        calculation,
        run.input.scenario_id,
    )
    value = canonical_json_value(normalized.scientific_content)
    if not isinstance(value, dict):
        raise TypeError("normalized scenario must be a JSON object")
    return value


def source_scenario_matches_calculation(run: AnalysisRun) -> bool:
    source = next(
        scenario
        for scenario in run.input.source_project_snapshot.scenarios
        if scenario.scenario_id == run.input.scenario_id
    )
    calculation = run.input.calculation_scenario_snapshot
    expected = source.model_dump(mode="json", exclude_none=True)
    actual = calculation.model_dump(mode="json", exclude_none=True)
    records = {
        (item.catalog_id, item.record_id, item.record_version): item
        for item in run.catalog_snapshot
    }
    return _intent_matches(expected, actual, records)


def _calculation_project(run: AnalysisRun) -> SystemProject:
    scenario = run.input.calculation_scenario_snapshot
    if scenario.scenario_id != run.input.scenario_id:
        raise ValueError("calculation scenario ID does not match the run")
    if tuple(record_references(scenario.system)):
        raise ValueError("calculation scenario contains unresolved catalog references")
    source = run.input.source_project_snapshot
    return SystemProject.model_construct(
        schema_version=source.schema_version,
        project_id=source.project_id,
        metadata=source.metadata,
        catalog_manifests=source.catalog_manifests,
        scenarios=(scenario,),
        model_policy=source.model_policy,
        migration_history=source.migration_history,
        display_preferences=source.display_preferences,
        extensions=source.extensions,
    )


def _intent_matches(
    expected: JsonValue,
    actual: JsonValue,
    records: dict[tuple[str, str, str], CatalogSnapshotEntry],
) -> bool:
    if isinstance(expected, dict):
        if expected.get("source_kind") == "catalog":
            return _resolved_reference_matches(expected, actual, records)
        if not isinstance(actual, dict) or expected.keys() != actual.keys():
            return False
        return all(
            _intent_matches(value, actual[key], records)
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(expected) == len(actual)
            and all(
                _intent_matches(left, right, records)
                for left, right in zip(expected, actual, strict=True)
            )
        )
    return expected == actual


def _resolved_reference_matches(
    reference: dict[str, JsonValue],
    actual: JsonValue,
    records: dict[tuple[str, str, str], CatalogSnapshotEntry],
) -> bool:
    if not isinstance(actual, dict) or actual.get("source_kind") != "inline":
        return False
    identity = (
        reference.get("catalog_id"),
        reference.get("record_id"),
        reference.get("record_version"),
    )
    if any(not isinstance(item, str) for item in identity):
        return False
    key = (str(identity[0]), str(identity[1]), str(identity[2]))
    entry = records.get(key)
    if entry is None:
        return False
    if actual.get("record_id") != key[1] or actual.get("record_version") != key[2]:
        return False
    restored = _restore_nested_references(actual, records, preserve_root=True)
    return scientific_payload_fingerprint(restored) == entry.record_hash


def _restore_nested_references(
    value: JsonValue,
    records: dict[tuple[str, str, str], CatalogSnapshotEntry],
    *,
    preserve_root: bool = False,
) -> JsonValue:
    if isinstance(value, list):
        return [_restore_nested_references(item, records) for item in value]
    if not isinstance(value, dict):
        return value
    restored = {
        key: _restore_nested_references(item, records) for key, item in value.items()
    }
    if preserve_root or restored.get("source_kind") != "inline":
        return restored
    record_id = restored.get("record_id")
    record_version = restored.get("record_version")
    if not isinstance(record_id, str) or not isinstance(record_version, str):
        return restored
    record_hash = scientific_payload_fingerprint(restored)
    matches = tuple(
        item
        for item in records.values()
        if item.record_id == record_id
        and item.record_version == record_version
        and item.record_hash == record_hash
    )
    if len(matches) != 1:
        return restored
    entry = matches[0]
    return {
        "source_kind": "catalog",
        "catalog_id": entry.catalog_id,
        "record_id": entry.record_id,
        "record_version": entry.record_version,
    }


def _result_payload(run: AnalysisRun) -> dict[str, object]:
    stable_input = {
        "project_id": run.input.project_id,
        "scenario_id": run.input.scenario_id,
        "project_fingerprint": run.input.project_fingerprint,
        "project_fingerprint_policy": run.input.project_fingerprint_policy,
        "input_fingerprint": run.input.input_fingerprint,
        "fingerprint_policy": run.input.fingerprint_policy,
    }
    return {
        "run_schema_version": run.run_schema_version,
        "engine_package_version": run.engine.package_version,
        "input": stable_input,
        "catalog_snapshot": _contracts_json(run.catalog_snapshot),
        "evidence_snapshot": _contracts_json(run.evidence_snapshot),
        "numerical_policy": _contract_json(run.numerical_policy),
        "contributions": _contracts_json(run.contributions),
        "cable_results": _contracts_json(run.cable_results),
        "stage_balances": _contracts_json(run.stage_balances),
        "system_balance": _contract_json(run.system_balance),
        "diagnostics": [_stable_diagnostic(item) for item in run.diagnostics],
        "status": _contract_json(run.status),
    }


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
    "authored_project_snapshot",
    "identities_match",
    "result_fingerprint",
    "run_checksum",
    "seal_analysis_run",
    "selected_scenario_snapshot",
    "source_scenario_matches_calculation",
    "verify_run_model_evidence",
]
