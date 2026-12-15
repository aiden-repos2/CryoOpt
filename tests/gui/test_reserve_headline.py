"""Reserve details are available without changing the desktop capacity rating."""

import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit
from pytestqt.qtbot import QtBot
from tests.gui._accessibility_support import interface
from tests.gui.test_interface_equivalence import _analyze
from tests.gui.test_main_window import window as window
from tests.integration._optimization_support import cable_document

from cryoopt.contracts.run import AnalysisRun
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.gui.main_window import MainWindow


def _run_saved_case(
    window: MainWindow, qtbot: QtBot, tmp_path: Path, case: str
) -> AnalysisRun:
    document = cable_document()
    scenario = document["scenarios"][0]
    settings = scenario["analysis_settings"]
    settings["reserve_threshold"] = {"passed": 0.2, "no-target": None}.get(case, 0.25)
    if case == "recommended":
        document["schema_version"] = 1
        del scenario["operating_case"]
    else:
        scenario["operating_case"]["required_study_constraints"] = ["reserve"]
    if case == "required":
        settings["stage_reserve_overrides"] = {"stage-50k": 0.4}
    if case == "infeasible":
        scenario["system"]["cable_assemblies"][0]["count"] = 3
    if case == "unavailable":
        del scenario["system"]["nodes"][1]["capacity"]

    source = tmp_path / f"{case}.json"
    source.write_text(json.dumps(document), encoding="utf-8")
    window.project_actions.open_path(str(source))
    qtbot.waitUntil(lambda: window.session.source_path == str(source), timeout=10000)
    run = _analyze(window, qtbot, scenario["scenario_id"])
    assert isinstance(run, AnalysisRun)
    assert window.pages.currentWidget() is window.results
    return run


@pytest.mark.parametrize("case", ("required", "recommended"))
def test_reserve_miss_opens_accessible_capacity_details(
    window: MainWindow, qtbot: QtBot, tmp_path: Path, case: str
) -> None:
    run = _run_saved_case(window, qtbot, tmp_path, case)
    assert run.status.feasibility_status.value == "feasible"
    if case == "required":
        assert isinstance(run, AnalysisRunV2)
        operating_case = run.study_results.operating_case
        assert operating_case is not None
        assert operating_case.thermal_limits_met is True
        assert operating_case.study_constraints_met["reserve"] is False
        assert operating_case.overall_requirements_met is False

    button = window.results.reserve_button
    assert button.isVisible() and button.text() == "Feasible *"
    assert not window.results.headline.isVisible()
    assert button.focusPolicy() & Qt.FocusPolicy.TabFocus
    interface(button, QAccessible.Role.Button)
    accessible = QAccessible.queryAccessibleInterface(button)
    assert accessible.text(QAccessible.Text.Name) == (
        "Feasible, cooling reserve target missed"
    )
    assert "reserve details" in accessible.text(QAccessible.Text.Description)

    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    dialog = window.findChild(QDialog, "cooling-reserve-details")
    assert dialog is not None and dialog.isVisible()
    breakdown = dialog.findChild(QPlainTextEdit, "cooling-reserve-breakdown")
    assert breakdown is not None and breakdown.isReadOnly()
    details = breakdown.toPlainText()
    assert "The cooling load is within capacity at each stage listed." in details
    assert "stage-100mk — Recommended reserve target missed" in details
    assert "Actual reserve 22%, target 25%" in details
    if case == "required":
        assert "stage-50k — Required reserve target missed" in details
        assert "Actual reserve 38.8%, target 40%" in details
        assert "fails the operating case requirements" in details
    else:
        assert "Required reserve target missed" not in details
        assert "stage-50k" not in details
    assert "stage-4k" not in details
    with qtbot.waitSignal(dialog.destroyed):
        QTest.keyClick(dialog, Qt.Key.Key_Escape)

    window.results.temperature.setCurrentText("mK")
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    assert button.isVisible()

    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    reopened = window.findChild(QDialog, "cooling-reserve-details")
    assert reopened is not None and reopened.isVisible()
    assert window.session.result is run

    draft = window.session.draft
    draft["extensions"] = {"note": "edited"}
    with qtbot.waitSignal(reopened.destroyed):
        window.builder.draft_changed.emit(draft)
    assert not window.session.result_current
    assert not button.isVisible()


@pytest.mark.parametrize(
    ("case", "status"),
    (
        ("passed", "feasible"),
        ("no-target", "feasible"),
        ("infeasible", "infeasible"),
        ("unavailable", "unavailable"),
    ),
)
def test_reserve_marker_only_replaces_the_headline_on_a_capacity_feasible_miss(
    window: MainWindow, qtbot: QtBot, tmp_path: Path, case: str, status: str
) -> None:
    run = _run_saved_case(window, qtbot, tmp_path, case)
    assert run.status.feasibility_status.value == status
    assert f"feasibility_status: {status}" in window.results.status.text()
    assert not window.results.reserve_button.isVisible()
    headline = window.results.headline
    assert headline.isVisible() == (status == "feasible")
    if headline.isVisible():
        assert headline.text() == "Feasible"


def test_marked_headline_preserves_table_space_at_large_font_size(
    window: MainWindow, qtbot: QtBot, tmp_path: Path
) -> None:
    _run_saved_case(window, qtbot, tmp_path, "required")
    font = QFont(window.font())
    font.setPointSizeF(font.pointSizeF() * 2)
    window.setFont(font)
    window.resize(800, 600)
    QApplication.processEvents()

    results = window.results
    assert results.reserve_button.width() >= results.reserve_button.sizeHint().width()
    row_height = results.table.fontMetrics().height()
    assert results.table.viewport().height() >= row_height
    results.details.setChecked(False)
    QApplication.processEvents()
    assert results.reserve_button.isVisible()
    assert results.table.viewport().height() >= 3 * row_height
