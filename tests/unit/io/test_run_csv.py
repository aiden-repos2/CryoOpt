import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path

from tests.unit._typed_fixture import variant_document

from cryoopt.application.analyze_project import (
    analyze_project_bytes,
    analyze_project_file,
)
from cryoopt.application.run_context import RunContext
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
    assert row["contribution_ids"].split(";") == list(stage.contribution_ids)


def test_cable_csv_preserves_assembly_trade_metrics(
    reference_bytes: bytes,
) -> None:
    run = _run(json.dumps(variant_document(reference_bytes)).encode())
    cable = run.cable_results[0]
    assert cable.trade is not None

    row = _rows(_files(run)["cables.csv"])[0]

    assert row["cable_id"] == cable.cable_id
    assert row["mass_kg"] == repr(cable.trade.mass_kg)
    assert row["delay_s"] == repr(cable.trade.delay_s)
    assert row["attenuation_db"] == repr(cable.trade.attenuation_db)
    assert row["input_power_w"] == repr(cable.trade.input_power_w)
    assert row["output_power_w"] == repr(cable.trade.output_power_w)
    assert row["lost_power_w"] == repr(cable.trade.lost_power_w)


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
    assert any(
        json.loads(item["data_references_json"]) for item in contributions
    )
    assert [item["model_id"] for item in evidence] == [
        item.model_id for item in run.evidence_snapshot
    ]
    assert json.loads(evidence[0]["model_card_json"])["status"] == "not_assessed"


def test_catalog_csv_pins_selected_record() -> None:
    result = analyze_project_file(
        GLD_009,
        scenario_id="applicable-control",
        context=_context(),
    )
    assert isinstance(result, AnalysisRun)

    row = _rows(_files(result)["catalog_snapshot.csv"])[0]

    assert row["record_id"] == "gld-009-approved-capacity"
    assert row["record_hash"].startswith("sha256:")
    assert row["licensing_status"] == "user_supplied"
