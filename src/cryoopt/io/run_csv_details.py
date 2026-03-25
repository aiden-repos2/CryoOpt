"""Contribution, diagnostic, and provenance CSV projections."""

import json
from collections.abc import Sequence

from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.run import AnalysisRun
from cryoopt.io.csv_encoding import (
    CsvFile,
    contract_cell,
    encode_csv,
    joined_cell,
    numeric_cell,
)


def detail_csv_files(run: AnalysisRun) -> tuple[CsvFile, ...]:
    return (
        _contributions(run),
        _diagnostics(run),
        _catalogs(run),
        _evidence(run),
    )


def _contributions(run: AnalysisRun) -> CsvFile:
    columns = (
        "run_id",
        "result_fingerprint",
        "contribution_id",
        "owner_id",
        "model_id",
        "model_version",
        "requirement",
        "status",
        "endpoint_node_ids",
        "receiving_stage_id",
        "heat_current_w",
        "ledger_entries_json",
        "capacity_accounting_json",
        "data_references_json",
        "authored_source_json",
        "applicability_status",
        "evidence_status",
        "diagnostic_codes",
    )
    rows = tuple(
        (
            run.run_id,
            run.result_fingerprint,
            item.contribution_id,
            item.owner_id,
            item.model_id,
            item.model_version,
            item.requirement.value,
            item.status.value,
            joined_cell(item.endpoint_node_ids),
            item.receiving_stage_id or "",
            numeric_cell(item.heat_current_w),
            _contracts(item.ledger_entries),
            _contracts(item.capacity_accounting),
            _contracts(item.data_references),
            contract_cell(item.authored_source),
            item.applicability_status.value,
            item.evidence_status.value,
            joined_cell(item.diagnostic_codes),
        )
        for item in run.contributions
    )
    return CsvFile("contributions.csv", encode_csv(columns, rows))


def _diagnostics(run: AnalysisRun) -> CsvFile:
    columns = (
        "run_id",
        "diagnostic_index",
        "code",
        "severity",
        "path",
        "object_id",
        "message",
        "context_json",
        "remedy",
        "caused_by",
    )
    rows = tuple(
        (
            run.run_id,
            str(index),
            item.code,
            item.severity.value,
            item.path,
            item.object_id or "",
            item.message,
            json.dumps(
                item.model_dump(mode="json")["context"],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
            item.remedy or "",
            item.caused_by or "",
        )
        for index, item in enumerate(run.diagnostics, start=1)
    )
    return CsvFile("diagnostics.csv", encode_csv(columns, rows))


def _catalogs(run: AnalysisRun) -> CsvFile:
    columns = (
        "catalog_id",
        "catalog_version",
        "manifest_hash",
        "record_id",
        "record_version",
        "record_hash",
        "evidence_status",
        "licensing_status",
    )
    rows = tuple(
        (
            item.catalog_id,
            item.catalog_version,
            item.manifest_hash,
            item.record_id,
            item.record_version,
            item.record_hash,
            item.evidence_status.value,
            item.licensing_status.value,
        )
        for item in run.catalog_snapshot
    )
    return CsvFile("catalog_snapshot.csv", encode_csv(columns, rows))


def _evidence(run: AnalysisRun) -> CsvFile:
    columns = (
        "model_id",
        "model_version",
        "model_card_json",
        "validation_evidence_json",
    )
    rows = tuple(
        (
            item.model_id,
            item.model_version,
            contract_cell(item.model_card),
            _contracts(item.validation_evidence),
        )
        for item in run.evidence_snapshot
    )
    return CsvFile("model_evidence.csv", encode_csv(columns, rows))


def _contracts(values: Sequence[FrozenContract]) -> str:
    payload = [item.model_dump(mode="json", exclude_none=True) for item in values]
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


__all__ = ["detail_csv_files"]
