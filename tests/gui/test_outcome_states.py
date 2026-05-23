"""Incomplete and non-rating outcomes remain intact through the desktop."""

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, cast

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot
from tests.gui.test_interface_equivalence import (
    ROOT,
    _analyze,
    _assert_diagnostics,
    _assert_validation,
    _cli,
    _open,
)
from tests.gui.test_main_window import window as window

from cryoopt.application.analyze_project import analyze_project_file
from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.validation import ValidationReport, ValidationStatus
from cryoopt.gui.main_window import MainWindow
from cryoopt.io.run_json import load_analysis_run
from cryoopt.io.validation_json import load_validation_report
from cryoopt.visualization.view_cells import pointer_value


def _project(reference: bytes, case: str) -> bytes:
    document = cast(dict[str, Any], json.loads(reference))
    if case == "cable":
        document = json.loads(
            (ROOT / "examples/golden/gld_004/project.json").read_bytes()
        )
        cable = document["scenarios"][0]["system"]["cable_assemblies"][0]
        cable["construction"]["constituents"][0]["cross_section"]["value"] = 1e308
    else:
        system = document["scenarios"][0]["system"]
        if case == "balance":
            sources = system["heat_sources"]
            sources[0]["power"]["value"] = 1e308
            second = deepcopy(sources[0])
            second["source_id"] = "overflow-second"
            sources.append(second)
        else:
            # Both temperatures stay inside the existing synthetic curve domains.
            system["nodes"][0]["temperature"]["value"] = 4.0
            system["nodes"][1]["temperature"]["value"] = 4.5
            system["heat_sources"][0]["power"]["value"] = 0.0
    return json.dumps(document).encode()


@pytest.mark.parametrize("case", ("cable", "balance", "heating"))
def test_gui_preserves_incomplete_and_heating_results(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    case: str,
) -> None:
    source = _open(window, qtbot, tmp_path, _project(reference_bytes, case))
    assert _assert_validation(window, qtbot, source).status is ValidationStatus.VALID
    scenario = window.scenario.itemText(0)
    gui = _analyze(window, qtbot, scenario)
    api = analyze_project_file(source, scenario_id=scenario)
    command = _cli(source, "analyze", "--scenario", scenario)
    assert command.returncode == 5
    cli = load_analysis_run(command.stdout)
    assert isinstance(gui, AnalysisRun) and isinstance(api, AnalysisRun)
    for outcome in (gui, cli):
        assert outcome.input == api.input
        assert outcome.result_fingerprint == api.result_fingerprint
        assert outcome.status == api.status
        assert outcome.diagnostics == api.diagnostics
        assert outcome.stage_balances == api.stage_balances
        assert outcome.contributions == api.contributions
        assert outcome.cable_results == api.cable_results
    if case == "cable":
        assert gui.cable_results[0].trade is None
        assert gui.cable_results[0].diagnostic_codes
    elif case == "balance":
        assert gui.stage_balances[0].known_heat_in_subtotal_w is None
        assert "BALANCE_NUMERIC_INVALID" in gui.stage_balances[0].diagnostic_codes
    else:
        stage = gui.stage_balances[0]
        assert stage.heating_required_w is not None and stage.heating_required_w > 0
        assert stage.feasibility_status.value == "heating_required"
        assert stage.margin_w is None
    _assert_diagnostics(window, api.diagnostics)
    for name, value in api.status.model_dump(mode="json").items():
        assert f"{name}: {value}" in window.results.status.text()
    payload = gui.model_dump(mode="json", exclude_none=False)
    for index, view in enumerate(window.results.views):
        window.results.selector.setCurrentIndex(index)
        model = window.results.table.source_model
        assert model.view is view and model.rowCount() == len(view.rows)
        for row_index, row in enumerate(view.rows):
            for column, cell in enumerate(row.cells):
                assert pointer_value(payload, cell.source.path) == cell.raw_value
                text = model.data(
                    model.index(row_index, column), Qt.ItemDataRole.AccessibleTextRole
                )
                assert text == cell.display_text
                if cell.raw_value is None:
                    assert text == "Unavailable"
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)


@pytest.mark.parametrize("case", ("value", "unit", "reference"))
def test_invalid_gui_input_has_the_same_diagnostics_as_cli_and_api(
    window: MainWindow,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    case: str,
) -> None:
    document = json.loads(reference_bytes)
    system = document["scenarios"][0]["system"]
    if case == "reference":
        system["thermal_paths"][0]["node_b"] = "absent-stage"
    else:
        system["nodes"][1]["temperature"][case] = "1e-" if case == "value" else "kg"
    source = _open(window, qtbot, tmp_path, json.dumps(document).encode())
    validation = _assert_validation(window, qtbot, source)
    assert validation.status is ValidationStatus.INVALID
    gui = _analyze(window, qtbot, "baseline")
    api = analyze_project_file(source, scenario_id="baseline")
    command = _cli(source, "analyze", "--scenario", "baseline")
    assert command.returncode == 3
    cli = load_validation_report(command.stdout)
    assert isinstance(api, ValidationReport)
    for outcome in (gui, cli):
        assert isinstance(outcome, ValidationReport)
        assert outcome.status == api.status
        assert outcome.diagnostics == api.diagnostics
        assert outcome.source_checksum == api.source_checksum
        assert outcome.input_fingerprint is None
    _assert_diagnostics(window, api.diagnostics)
    assert "Validation: invalid" in window.results.status.text()
    assert not window.results.views
    assert source.read_bytes() == window.session.data
