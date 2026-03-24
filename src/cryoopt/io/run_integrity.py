"""Verify the numerical results and the complete saved run separately."""

from collections.abc import Sequence
from typing import cast

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.run_fingerprints import (
    document_checksum,
    scientific_payload_fingerprint,
)


def result_fingerprint(run: AnalysisRun) -> str:
    """Hash inputs and results without run IDs or timestamps."""
    return scientific_payload_fingerprint(_result_payload(run))


def run_checksum(run: AnalysisRun) -> str:
    payload = run.model_dump(mode="json", exclude_none=True)
    return document_checksum(payload)


def seal_analysis_run(run: AnalysisRun) -> AnalysisRun:
    """Return the run with identities derived from its current content."""
    with_result = run.model_copy(update={"result_fingerprint": result_fingerprint(run)})
    return with_result.model_copy(update={"artifact_hash": run_checksum(with_result)})


def identities_match(run: AnalysisRun) -> bool:
    return run.result_fingerprint == result_fingerprint(
        run
    ) and run.checksum == run_checksum(run)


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
    "identities_match",
    "result_fingerprint",
    "run_checksum",
    "seal_analysis_run",
]
