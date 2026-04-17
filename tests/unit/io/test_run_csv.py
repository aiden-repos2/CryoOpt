import csv
import io
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from tests.unit._typed_fixture import variant_document

from cryoopt.application.analyze_project import (
    analyze_project_bytes,
    analyze_project_file,
)
from cryoopt.application.run_context import RunContext
from cryoopt.contracts.base import FrozenContract
from cryoopt.contracts.run import AnalysisRun, RunEnvironment
from cryoopt.io.csv_encoding import CsvFile
from cryoopt.io.run_csv import run_csv_files

ROOT = Path(__file__).parents[3]
GLD_009 = ROOT / "examples/golden/gld_009/project.json"


def _context() -> RunContext:
    return RunContext(
        run_id="run-csv",
        created_at_utc=datetime(2026, 8, 4, 12, 0, tzinfo=UTC),
        environment=RunEnvironment(
            python_version="3.12.0",
            platform="test",
            dependencies=("pint==0.24", "pydantic==2.10", "scipy==1.15"),
        ),
    )


def _run(data: bytes) -> AnalysisRun:
    result = analyze_project_bytes(data, context=_context())
    assert isinstance(result, AnalysisRun)
    return result


def _files(run: AnalysisRun) -> dict[str, CsvFile]:
    return {item.name: item for item in run_csv_files(run)}


def _rows(file: CsvFile) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(file.data.decode("utf-8"))))


def _contract_cell(value: FrozenContract | None) -> str:
    if value is None:
        return ""
    return json.dumps(
        value.model_dump(mode="json", exclude_none=True),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _contracts_cell(values: Sequence[FrozenContract]) -> str:
    return json.dumps(
        [item.model_dump(mode="json", exclude_none=True) for item in values],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def test_run_csv_set_and_bytes_are_canonical(reference_bytes: bytes) -> None:
    run = _run(reference_bytes)

    first = run_csv_files(run)
    second = run_csv_files(run)

    assert tuple(item.name for item in first) == (
        "cables.csv",
        "catalog_snapshot.csv",
        "contributions.csv",
        "diagnostics.csv",
        "model_evidence.csv",
        "run_summary.csv",
        "stages.csv",
    )
    assert first == second
    assert all(item.data.endswith(b"\n") for item in first)


def test_stage_csv_reconciles_persisted_numeric_values(
    reference_bytes: bytes,
) -> None:
    run = _run(reference_bytes)
    stage = run.stage_balances[0]
    row = _rows(_files(run)["stages.csv"])[0]
    numeric_fields = (
        "known_heat_in_subtotal_w",
        "known_heat_out_subtotal_w",
        "gross_heat_in_w",
        "gross_heat_out_w",
        "signed_balance_w",
        "cooling_required_w",
        "heating_required_w",
        "capacity_comparison_balance_w",
        "capacity_required_w",
        "capacity_w",
        "margin_w",
        "utilization",
        "reserve_fraction",
        "reserve_threshold",
        "bottleneck_rank",
    )

    assert row["stage_id"] == stage.stage_id
    for field in numeric_fields:
        value = getattr(stage, field)
        assert row[field] == ("" if value is None else repr(value))
    assert row["run_id"] == run.run_id
    assert row["capacity_basis"] == (
        stage.capacity_basis.value if stage.capacity_basis else ""
    )
    assert row["reserve_status"] == stage.reserve_status.value
    assert row["contribution_ids"].split(";") == list(stage.contribution_ids)
    assert row["calculation_status"] == stage.calculation_status.value
    assert row["applicability_status"] == stage.applicability_status.value
    assert row["evidence_status"] == stage.evidence_status.value
    assert row["feasibility_status"] == stage.feasibility_status.value
    assert row["diagnostic_codes"] == ";".join(stage.diagnostic_codes)
    assert row["capacity_provenance_json"] == _contract_cell(stage.capacity_provenance)


def test_summary_csv_retains_run_provenance(reference_bytes: bytes) -> None:
    run = _run(reference_bytes)
    row = _rows(_files(run)["run_summary.csv"])[0]

    assert row == {
        "run_schema_version": str(run.run_schema_version),
        "run_id": run.run_id,
        "created_at_utc": run.created_at_utc.isoformat(),
        "project_id": run.input.project_id,
        "scenario_id": run.input.scenario_id,
        "source_artifact_hash": run.input.source_checksum,
        "project_fingerprint": run.input.project_fingerprint,
        "project_fingerprint_policy": run.input.project_fingerprint_policy,
        "scenario_fingerprint": run.input.input_fingerprint,
        "scenario_fingerprint_policy": run.input.fingerprint_policy,
        "result_fingerprint": run.result_fingerprint,
        "result_fingerprint_policy": run.result_fingerprint_policy,
        "artifact_hash": run.checksum,
        "artifact_hash_policy": run.artifact_hash_policy,
        "package_version": run.engine.package_version,
        "build_id": run.engine.build_id or "",
        "numerical_policy_id": run.numerical_policy.policy_id,
        "numerical_policy_version": str(run.numerical_policy.policy_version),
        "physical_constants_version": (run.numerical_policy.physical_constants_version),
        "python_version": run.environment.python_version,
        "platform": run.environment.platform,
        "locale": run.environment.locale or "",
        "dependencies": ";".join(run.environment.dependencies),
        "calculation_status": run.status.calculation_status.value,
        "applicability_status": run.status.applicability_status.value,
        "evidence_status": run.status.evidence_status.value,
        "feasibility_status": run.status.feasibility_status.value,
    }


def test_cable_csv_preserves_assembly_trade_metrics(
    reference_bytes: bytes,
) -> None:
    run = _run(json.dumps(variant_document(reference_bytes)).encode())
    cable = run.cable_results[0]
    assert cable.trade is not None

    row = _rows(_files(run)["cables.csv"])[0]

    assert row["run_id"] == run.run_id
    assert row["cable_id"] == cable.cable_id
    assert row["model_id"] == cable.model_id
    assert row["model_version"] == cable.model_version
    assert row["contribution_ids"] == ";".join(cable.contribution_ids)
    assert row["calculation_status"] == cable.calculation_status.value
    assert row["applicability_status"] == cable.applicability_status.value
    assert row["evidence_status"] == cable.evidence_status.value
    assert row["mass_kg"] == repr(cable.trade.mass_kg)
    assert row["delay_s"] == repr(cable.trade.delay_s)
    assert row["attenuation_db"] == repr(cable.trade.attenuation_db)
    assert row["input_power_w"] == repr(cable.trade.input_power_w)
    assert row["output_power_w"] == repr(cable.trade.output_power_w)
    assert row["lost_power_w"] == repr(cable.trade.lost_power_w)
    assert row["attenuation_basis"] == (cable.trade.attenuation_basis or "")
    assert row["diagnostic_codes"] == ";".join(cable.diagnostic_codes)


def test_contribution_and_evidence_rows_retain_provenance(
    reference_bytes: bytes,
) -> None:
    run = _run(reference_bytes)
    files = _files(run)

    contributions = _rows(files["contributions.csv"])
    evidence = _rows(files["model_evidence.csv"])

    assert [item["contribution_id"] for item in contributions] == [
        item.contribution_id for item in run.contributions
    ]
    assert any(json.loads(item["data_references_json"]) for item in contributions)
    assert [item["model_id"] for item in evidence] == [
        item.model_id for item in run.evidence_snapshot
    ]
    assert json.loads(evidence[0]["model_card_json"])["status"] == "not_assessed"

    for row, contribution in zip(contributions, run.contributions, strict=True):
        assert row == {
            "run_id": run.run_id,
            "result_fingerprint": run.result_fingerprint,
            "contribution_id": contribution.contribution_id,
            "owner_id": contribution.owner_id,
            "model_id": contribution.model_id,
            "model_version": contribution.model_version,
            "requirement": contribution.requirement.value,
            "status": contribution.status.value,
            "endpoint_node_ids": ";".join(contribution.endpoint_node_ids),
            "receiving_stage_id": contribution.receiving_stage_id or "",
            "heat_current_w": (
                ""
                if contribution.heat_current_w is None
                else repr(contribution.heat_current_w)
            ),
            "ledger_entries_json": _contracts_cell(contribution.ledger_entries),
            "capacity_accounting_json": _contracts_cell(
                contribution.capacity_accounting
            ),
            "data_references_json": _contracts_cell(contribution.data_references),
            "authored_source_json": _contract_cell(contribution.authored_source),
            "applicability_status": contribution.applicability_status.value,
            "evidence_status": contribution.evidence_status.value,
            "diagnostic_codes": ";".join(contribution.diagnostic_codes),
        }
    for row, evidence_item in zip(evidence, run.evidence_snapshot, strict=True):
        assert row == {
            "model_id": evidence_item.model_id,
            "model_version": evidence_item.model_version,
            "model_card_json": _contract_cell(evidence_item.model_card),
            "validation_evidence_json": _contracts_cell(
                evidence_item.validation_evidence
            ),
        }


def test_catalog_csv_pins_selected_record() -> None:
    result = analyze_project_file(
        GLD_009,
        scenario_id="applicable-control",
        context=_context(),
    )
    assert isinstance(result, AnalysisRun)

    row = _rows(_files(result)["catalog_snapshot.csv"])[0]

    source = result.catalog_snapshot[0]
    assert row == {
        "catalog_id": source.catalog_id,
        "catalog_version": source.catalog_version,
        "manifest_hash": source.manifest_hash,
        "record_id": "gld-009-approved-capacity",
        "record_version": source.record_version,
        "record_hash": source.record_hash,
        "evidence_status": source.evidence_status.value,
        "licensing_status": "user_supplied",
    }
