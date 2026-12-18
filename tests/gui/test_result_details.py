from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox
from pytestqt.qtbot import QtBot
from tests.gui._accessibility_support import interface
from tests.gui._export_support import prepare_result
from tests.gui.test_workflow_boundaries import Desktop
from tests.gui.test_workflow_boundaries import desktop as desktop


def test_collapsed_results_keep_three_lines_after_resizing(
    desktop: Desktop, qtbot: QtBot, reference_bytes: bytes
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    window = desktop.window
    font = window.font()
    font.setPointSizeF(font.pointSizeF() * 2)
    window.setFont(font)
    window.resize(800, 600)
    window.pages.setCurrentWidget(window.results)
    window.results.tabs.setCurrentWidget(window.results.table)
    QApplication.processEvents()
    window.results.details.setChecked(False)
    QApplication.processEvents()
    table = window.results.table
    assert table.viewport().height() >= 3 * table.fontMetrics().height()


def test_details_checkbox_keyboard_state_and_new_result_reset(
    desktop: Desktop, qtbot: QtBot, reference_bytes: bytes
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    results = desktop.window.results
    desktop.window.pages.setCurrentWidget(results)
    details = results.details
    assert isinstance(details, QCheckBox) and details.text() == "Show details"
    interface(details, QAccessible.Role.CheckBox)
    assert QAccessible.queryAccessibleInterface(details).state().checked
    assert results.summary.isVisible()
    details.setFocus()
    QTest.keyClick(details, Qt.Key.Key_Space)
    assert not details.isChecked() and not results.summary.isVisible()
    assert not QAccessible.queryAccessibleInterface(details).state().checked
    results.set_views(results.views, display_ready=True)
    assert not details.isChecked() and not results.summary.isVisible()
    results.set_views(results.views)
    assert details.isChecked() and results.summary.isVisible()
    assert QAccessible.queryAccessibleInterface(details).state().checked
