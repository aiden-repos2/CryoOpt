import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.report_metadata import ReportMetadataTable
from cryoopt.gui.view_table import ViewTable
from cryoopt.reporting.compose import compose_report
from cryoopt.visualization.run_views import run_views


@pytest.mark.parametrize("kind", ("result", "report_metadata"))
@pytest.mark.parametrize("backward", (False, True))
def test_table_arrows_navigate_cells_and_tab_leaves_control(
    qtbot: QtBot, reference_bytes: bytes, kind: str, backward: bool
) -> None:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    table: ViewTable | ReportMetadataTable
    if kind == "result":
        table = ViewTable()
        table.set_view(next(view for view in run_views(run) if len(view.rows) > 1))
    else:
        table = ReportMetadataTable("Report audit")
        table.source_model.set_audit(compose_report(run).audit)
    model = table.source_model
    assert model.rowCount() > 1 and model.columnCount() > 1
    host = QWidget()
    qtbot.addWidget(host)
    before, after = QLineEdit(), QLineEdit()
    layout = QVBoxLayout(host)
    for widget in (before, table, after):
        layout.addWidget(widget)
    with qtbot.waitExposed(host):
        host.show()
    host.raise_()
    host.activateWindow()
    table.setCurrentIndex(model.index(0, 0))
    table.setFocus()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is table)
    QTest.keyClick(table, Qt.Key.Key_Right)
    assert table.currentIndex().column() == 1
    QTest.keyClick(table, Qt.Key.Key_Down)
    assert table.currentIndex().row() == 1
    table.setCurrentIndex(
        model.index(0, 0)
        if backward
        else model.index(model.rowCount() - 1, model.columnCount() - 1)
    )
    QTest.keyClick(
        table,
        Qt.Key.Key_Backtab if backward else Qt.Key.Key_Tab,
        Qt.KeyboardModifier.ShiftModifier
        if backward
        else Qt.KeyboardModifier.NoModifier,
    )
    assert QApplication.focusWidget() is (before if backward else after)
