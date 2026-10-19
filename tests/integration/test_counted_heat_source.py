import json
from copy import deepcopy
from pathlib import Path

import pytest
from tests.unit._counted_fixture import project_document

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.application.compare_project import compare_project_bytes
from cryoopt.application.export_result import export_result_file
from cryoopt.application.validate_project import validate_project_bytes
from cryoopt.contracts.diff import ScenarioDiff, StageMetricId
from cryoopt.contracts.heat_sources import CountedEmpiricalHeatSource
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.status import CalculationStatus, ContributionStatus
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.domain.sources import CountedEmpiricalHeatSource as CountedInput
from cryoopt.io.project_json import (
    load_system_project,
    read_system_project,
    write_system_project,
)
from cryoopt.io.run_json import load_analysis_run, write_analysis_run
from cryoopt.normalization.inputs import normalize_project_inputs
from cryoopt.reporting.run_sections import run_sections


@pytest.mark.parametrize("version", [1, 2])
def test_counted_load_flows_through_normalization_analysis_and_persistence(
    reference_bytes: bytes, tmp_path: Path, version: int
) -> None:
    project = load_system_project(
        json.dumps(project_document(reference_bytes, version=version)).encode()
    )
    path = tmp_path / "project.json"
    write_system_project(path, project)
    restored = read_system_project(path)
    source = restored.scenarios[0].system.heat_sources[0]
    assert isinstance(source, CountedEmpiricalHeatSource)
    assert source.power_per_line.value == 2.5 and source.power_per_line.unit == "uW"
    assert source.count == 24
    normalized = normalize_project_inputs(restored).scenarios[0].system.heat_sources[0]
    assert isinstance(normalized, CountedInput)
    assert normalized.power_per_line_w == pytest.approx(2.5e-6)
    assert normalized.count == 24

    run = analyze_project_bytes(path.read_bytes())
    assert isinstance(run, AnalysisRun)
    contributions = [
        item for item in run.contributions if item.owner_id == source.source_id
    ]
    assert len(contributions) == 1
    contribution = contributions[0]
    assert contribution.heat_current_w == pytest.approx(60e-6)
    assert len(contribution.ledger_entries) == 1
    assert contribution.ledger_entries[0].signed_heat_w == pytest.approx(60e-6)
    assert contribution.authored_source is not None
    assert contribution.authored_source.source_note == source.source_note
    assert (
        contribution.authored_source.validity_conditions == source.validity_conditions
    )
    assert run.stage_balances[0].cooling_required_w == pytest.approx(0.00302)
    assert not run.cable_results
    evidence = next(
        item for item in run.evidence_snapshot if item.model_id == "SM-CNT-001"
    )
    assert evidence.model_version == "1.0.0"

    run_path = tmp_path / "run.json"
    write_analysis_run(run_path, run)
    reopened = load_analysis_run(run_path.read_bytes())
    assert reopened == run
    embedded = reopened.input.source_project_snapshot.scenarios[0].system.heat_sources[
        0
    ]
    assert embedded == source
    report_cells = {
        cell.source.path: cell
        for section in run_sections(reopened).values()
        for table in section.tables
        for row in table.rows
        for cell in row.cells
    }
    prefix = "/input/calculation_scenario_snapshot/system/heat_sources/0"
    assert report_cells[prefix + "/power_per_line/value"].raw_value == 2.5
    assert report_cells[prefix + "/power_per_line/value"].unit == "uW"
    assert report_cells[prefix + "/count"].raw_value == 24
    export_result_file(run_path, tmp_path / "export")
    assert (tmp_path / "export" / "contributions.csv").is_file()


@pytest.mark.parametrize("version", [1, 2])
def test_counted_load_units_counts_and_conditions_define_identity(
    reference_bytes: bytes, version: int
) -> None:
    original = project_document(reference_bytes, version=version)

    def fingerprint(document: dict[str, object]) -> str | None:
        return validate_project_bytes(json.dumps(document).encode()).input_fingerprint

    expected = fingerprint(original)
    assert expected is not None
    equivalent = deepcopy(original)
    equivalent["scenarios"][0]["system"]["heat_sources"][0]["power_per_line"] = {
        "value": 2.5e-6,
        "unit": "W",
    }
    assert fingerprint(equivalent) == expected
    renamed = deepcopy(original)
    renamed["scenarios"][0]["system"]["heat_sources"][0]["source_note"] = (
        "Another label"
    )
    assert fingerprint(renamed) == expected
    for field, value in (
        ("count", 25),
        ("power_per_line", {"value": 3.0, "unit": "uW"}),
        ("validity_conditions", ["Different measurement conditions"]),
    ):
        changed = deepcopy(original)
        changed["scenarios"][0]["system"]["heat_sources"][0][field] = value
        assert fingerprint(changed) != expected


@pytest.mark.parametrize("stage_id", ["ambient", "missing-stage"])
def test_counted_load_requires_an_existing_refrigerated_stage(
    reference_bytes: bytes, stage_id: str
) -> None:
    document = project_document(reference_bytes)
    document["scenarios"][0]["system"]["heat_sources"][0]["receiving_stage_id"] = (
        stage_id
    )
    outcome = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(outcome, ValidationReport)
    assert outcome.status is ValidationStatus.INVALID


def test_counted_load_is_classified_for_incremental_capacity(
    reference_bytes: bytes,
) -> None:
    document = project_document(reference_bytes)
    capacity = document["scenarios"][0]["system"]["nodes"][1]["capacity"]
    capacity["record"]["capacity_basis"] = "incremental_external_load"
    capacity["contribution_accounting"] = {
        "measured-wires": "incremental_external",
        "support-1": "included_in_source_baseline",
    }
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRun)
    assert run.stage_balances[0].capacity_required_w == pytest.approx(60e-6)
    del capacity["contribution_accounting"]["measured-wires"]
    assert isinstance(
        analyze_project_bytes(json.dumps(document).encode()), ValidationReport
    )


def test_counted_overflow_withholds_dependent_totals(reference_bytes: bytes) -> None:
    document = project_document(reference_bytes)
    document["scenarios"][0]["system"]["heat_sources"][0].update(
        power_per_line={"value": 1e308, "unit": "W"}, count=2
    )
    run = analyze_project_bytes(json.dumps(document).encode())
    assert isinstance(run, AnalysisRun)
    source = next(
        item for item in run.contributions if item.owner_id == "measured-wires"
    )
    assert source.status is ContributionStatus.INVALID
    assert source.heat_current_w is None
    assert source.diagnostic_codes == ("CNT_TOTAL_NONFINITE",)
    assert run.stage_balances[0].calculation_status is CalculationStatus.INCOMPLETE
    assert run.stage_balances[0].cooling_required_w is None


@pytest.mark.parametrize("version", [1, 2])
def test_scenario_diff_accepts_explicit_measured_count_changes(
    reference_bytes: bytes, version: int
) -> None:
    document = project_document(reference_bytes, version=version)
    alternative = deepcopy(document["scenarios"][0])
    alternative["scenario_id"] = "fewer-lines"
    alternative["system"]["heat_sources"][0]["count"] = 12
    document["scenarios"].append(alternative)
    diff = compare_project_bytes(
        json.dumps(document).encode(), baseline_scenario_id="baseline"
    )
    assert isinstance(diff, ScenarioDiff)
    row = next(
        metric
        for metric in diff.metrics
        if metric.metric_id is StageMetricId.COOLING_REQUIRED
    )
    cell = next(item for item in row.cells if item.scenario_id == "fewer-lines")
    assert cell.absolute_delta == pytest.approx(-30e-6)
