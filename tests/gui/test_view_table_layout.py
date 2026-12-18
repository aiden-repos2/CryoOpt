import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.result_metadata import ResultMetadata
from cryoopt.gui.view_table import ViewTable
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_types import ViewSpec


@pytest.fixture
def source_view(reference_bytes: bytes) -> ViewSpec:
    run = analyze_project_bytes(reference_bytes)
    assert isinstance(run, AnalysisRun)
    return run_views(run)[0]


@pytest.mark.parametrize("scale", (1, 2))
@pytest.mark.parametrize("scrollbar", (True, False))
def test_minimum_table_size_keeps_a_readable_row(
    qtbot: QtBot, source_view: ViewSpec, scale: int, scrollbar: bool
) -> None:
    # Use an embedded table as in Results. Windows sets a minimum width for
    # top-level windows with a title bar, independently of the table's hint.
    container = QWidget()
    qtbot.addWidget(container)
    table = ViewTable(container)
    table.set_view(source_view)
    font = QFont(table.font())
    font.setPointSizeF(font.pointSizeF() * scale)
    table.setFont(font)
    table.setHorizontalScrollBarPolicy(
        Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        if scrollbar
        else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    )
    requested = table.minimumSizeHint()
    table.resize(requested)
    container.show()
    QApplication.processEvents()
    assert table.size() == requested
    assert table.viewport().height() >= max(
        table.fontMetrics().height(), table.rowHeight(0), table.sizeHintForRow(0)
    )


def test_table_minimum_can_shrink_metadata_without_hiding_text(
    qtbot: QtBot, source_view: ViewSpec
) -> None:
    container = QWidget()
    qtbot.addWidget(container)
    layout = QVBoxLayout(container)
    text = "Complete status and source information.\n" * 100
    label = QLabel(text)
    label.setWordWrap(True)
    summary = ResultMetadata(label)
    table = ViewTable()
    table.set_view(source_view)
    layout.addWidget(summary)
    layout.addWidget(table, 1)
    font = QFont(container.font())
    font.setPointSizeF(font.pointSizeF() * 2)
    container.setFont(font)
    layout.activate()
    requested_height = layout.minimumSize().height()
    container.resize(400, requested_height)
    container.show()
    QApplication.processEvents()
    assert container.height() == requested_height
    assert summary.isVisible() and label.text() == text
    assert summary.height() == summary.minimumHeight()
    assert summary.verticalScrollBar().maximum() > 0
    assert table.viewport().height() >= max(
        table.fontMetrics().height(), table.rowHeight(0), table.sizeHintForRow(0)
    )
