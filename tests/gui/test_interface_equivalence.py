"""Check that the GUI and Python return the same analysis results."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest
from pytestqt.qtbot import QtBot
from tests.golden.gld_009_support import CATALOG, blocked_bytes
from tests.gui.test_main_window import window as window

from cryoopt.application.analyze_project import analyze_project_file
from cryoopt.application.validate_project import validate_project_file
from cryoopt.contracts.diagnostics import Diagnostic
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.io.project_json import load_project_json
from cryoopt.io.run_json import load_analysis_run
from cryoopt.io.validation_json import load_validation_report

ROOT = Path(__file__).parents[2]


def _open(window: MainWindow, qtbot: QtBot, tmp_path: Path, data: bytes) -> Path:
    session = ProjectSession(load_project_json(data))
    source = tmp_path / "project.json"
    # The CLI and both APIs receive the same bytes and relative-catalog root.
    source.write_bytes(session.data)
    (tmp_path / "catalog.json").write_bytes(CATALOG.read_bytes())
    window.project_actions.open_path(str(source))
    qtbot.waitUntil(lambda: window.session.source_path == str(source), timeout=10000)
    assert window.session.data == source.read_bytes()
    return source


def _cli(
    source: Path, command: str, *arguments: str
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "cryoopt",
            command,
            str(source),
            "--compact",
            *arguments,
        ],
        cwd=source.parent,
        capture_output=True,
        timeout=60,
        check=False,
    )


def _assert_diagnostics(
    window: MainWindow, diagnostics: tuple[Diagnostic, ...]
) -> None:
    table = window.diagnostics.table
    assert table.topLevelItemCount() == len(diagnostics)
    for index, diagnostic in enumerate(diagnostics):
        item = table.topLevelItem(index)
        assert item is not None
        assert [item.text(column) for column in range(5)] == [
            diagnostic.severity.value,
            diagnostic.code,
            diagnostic.path,
            diagnostic.object_id or "",
            diagnostic.message,
        ]
        table.setCurrentItem(item)
        details = window.diagnostics.details.toPlainText()
        assert f"Remedy: {diagnostic.remedy or '(not supplied)'}\n" in details
        assert f"Caused by: {diagnostic.caused_by or '(none)'}\n" in details
        assert (
            json.loads(details.split("Context: ", 1)[1])
            == (diagnostic.model_dump(mode="json")["context"])
        )


def _assert_validation(
    window: MainWindow, qtbot: QtBot, source: Path
) -> ValidationReport:
    window.commands["validate"].trigger()
    qtbot.waitUntil(lambda: window.session.validation_current, timeout=10000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=10000)
    gui = window.session.validation
    assert isinstance(gui, ValidationReport)
    api = validate_project_file(source)
    command = _cli(source, "validate")
    assert (
        command.returncode
        == {
            ValidationStatus.VALID: 0,
            ValidationStatus.INVALID: 3,
            ValidationStatus.RESOURCE_ERROR: 4,
        }[api.status]
    )
    cli = load_validation_report(command.stdout)
    for outcome in (gui, cli):
        assert outcome.status == api.status
        assert outcome.diagnostics == api.diagnostics
        assert outcome.highest_severity == api.highest_severity
        assert outcome.source_checksum == api.source_checksum
        assert outcome.input_fingerprint == api.input_fingerprint
        assert outcome.source_project_snapshot == api.source_project_snapshot
    _assert_diagnostics(window, api.diagnostics)
    assert f"validation: {api.status.value}" in window.state_label.text()
    return gui


def _analyze(window: MainWindow, qtbot: QtBot, scenario: str) -> object:
    window.scenario.setCurrentText(scenario)
    assert window.scenario.currentText() == scenario
    window.commands["analyze"].trigger()
    qtbot.waitUntil(lambda: window.session.result_current, timeout=20000)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    return window.session.result


@pytest.mark.parametrize(
    ("fixture", "scenario", "calculation", "applicability", "feasibility", "exit_code"),
    [
        *(
            (fixture, scenario, "complete", "applicable", "feasible", 0)
            for fixture, scenario in (
                ("first-slice", "baseline"),
                ("gld_002", "ideal-intercepts"),
                ("gld_002", "single-cable"),
                ("gld_004", "nominal"),
                ("gld_006", "lower-endpoint"),
                ("gld_006", "upper-endpoint"),
                ("gld_007", "si-input"),
                ("gld_007", "alternate-unit-input"),
                ("gld_008", "valid-control"),
                ("gld_010", "total-a-reference"),
                ("gld_010", "total-b-payload-plus"),
                ("gld_010", "incremental-a-reference"),
                ("gld_010", "incremental-b-payload-plus"),
            )
        ),
        ("gld_003", "nested-shields", "complete", "applicable", "feasible", 0),
        ("gld_005", "overloaded", "complete", "applicable", "infeasible", 0),
        ("gld_009", "applicable-control", "complete", "applicable", "feasible", 0),
        (
            "gld_009",
            "configuration-mismatch",
            "complete",
            "screening_only",
            "unavailable",
            5,
        ),
        ("missing-capacity", "baseline", "incomplete", "applicable", "unavailable", 5),
    ],
)
def test_gui_api_cli_analysis_equivalence(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    fixture: str,
    scenario: str,
    calculation: str,
    applicability: str,
    feasibility: str,
    exit_code: int,
) -> None:
    if fixture == "missing-capacity":
        # This stage has no cooling curve.
        document = cast(dict[str, Any], json.loads(reference_bytes))
        document["scenarios"][0]["system"]["nodes"].append(
            {
                "node_id": "stage-50k",
                "name": "Capacity-free test stage",
                "role": "refrigerated_stage",
                "temperature": {"value": 50.0, "unit": "K"},
            }
        )
        data = json.dumps(document).encode()
    elif fixture == "first-slice":
        data = reference_bytes
    else:
        data = (ROOT / "examples/golden" / fixture / "project.json").read_bytes()
    source = _open(window, qtbot, tmp_path, data)
    assert _assert_validation(window, qtbot, source).status is ValidationStatus.VALID
    gui = _analyze(window, qtbot, scenario)
    api = analyze_project_file(source, scenario_id=scenario)
    command = _cli(source, "analyze", "--scenario", scenario)
    assert command.returncode == exit_code, command.stderr.decode()
    cli = load_analysis_run(command.stdout)
    assert isinstance(api, AnalysisRun)
    assert api.status.calculation_status.value == calculation
    assert api.status.applicability_status.value == applicability
    assert api.status.feasibility_status.value == feasibility
    for outcome in (gui, cli):
        assert isinstance(outcome, AnalysisRun)
        assert outcome.input.scenario_id == scenario
        assert outcome.input == api.input
        assert outcome.result_fingerprint == api.result_fingerprint
        assert outcome.status == api.status
        assert outcome.diagnostics == api.diagnostics
        assert outcome.contributions == api.contributions
        assert outcome.cable_results == api.cable_results
        assert outcome.stage_balances == api.stage_balances
        assert outcome.system_balance == api.system_balance
        assert outcome.catalog_snapshot == api.catalog_snapshot
        assert outcome.evidence_snapshot == api.evidence_snapshot
    _assert_diagnostics(window, api.diagnostics)
    for name, value in api.status.model_dump(mode="json").items():
        assert f"{name}: {value}" in window.results.status.text()
    assert source.read_bytes() == window.session.data


def test_gui_api_cli_quarantined_catalog_equivalence(
    window: MainWindow, qtbot: QtBot, tmp_path: Path
) -> None:
    source = _open(window, qtbot, tmp_path, blocked_bytes())
    validation = _assert_validation(window, qtbot, source)
    assert validation.status is ValidationStatus.RESOURCE_ERROR
    scenario = "applicable-control"
    gui = _analyze(window, qtbot, scenario)
    api = analyze_project_file(source, scenario_id=scenario)
    command = _cli(source, "analyze", "--scenario", scenario)
    assert command.returncode == 4
    cli = load_validation_report(command.stdout)
    assert isinstance(api, ValidationReport)
    assert api.status is ValidationStatus.RESOURCE_ERROR
    assert [item.code for item in api.diagnostics] == ["CAT_RECORD_QUARANTINED"]
    for outcome in (gui, cli):
        assert isinstance(outcome, ValidationReport)
        assert outcome.status == api.status
        assert outcome.diagnostics == api.diagnostics
        assert outcome.source_checksum == api.source_checksum
        assert outcome.input_fingerprint is None
        assert outcome.source_project_snapshot is None
    _assert_diagnostics(window, api.diagnostics)
    assert "Validation: resource_error" in window.results.status.text()
    assert source.read_bytes() == window.session.data
