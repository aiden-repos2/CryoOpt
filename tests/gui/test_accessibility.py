import json
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QAccessible, QFont, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDockWidget,
    QLabel,
    QLineEdit,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot
from tests.gui._accessibility_support import assert_palette_retained
from tests.gui._accessibility_support import contrast as _contrast
from tests.gui._accessibility_support import interface as _interface
from tests.gui._accessibility_support import palette as _palette
from tests.gui._export_support import prepare_result
from tests.gui.test_workflow_boundaries import Desktop, wait_idle
from tests.gui.test_workflow_boundaries import desktop as desktop

from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.session_status import SessionStatusBar
from cryoopt.io.project_json import load_project_json

FIELD = "/scenarios/0/system/nodes/1/temperature/value"


def test_accessible_roles_names_states_and_field_labels(
    desktop: Desktop, qtbot: QtBot, reference_bytes: bytes
) -> None:
    window = desktop.window
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    assert window.builder.focus_path(FIELD)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is not None)
    _interface(window.scenario, QAccessible.Role.ComboBox)
    _interface(window.builder.navigation, QAccessible.Role.Tree)
    _interface(window.diagnostics.table, QAccessible.Role.Tree)
    _interface(window.builder.location, QAccessible.Role.EditableText)
    assert (
        QAccessible.queryAccessibleInterface(window.builder.location).state().readOnly
    )
    form = window.builder.form
    assert form is not None
    controls = tuple(
        widget
        for widget in form.findChildren(QWidget)
        if widget.objectName().startswith("field:")
    )
    assert controls
    for widget in controls:
        _interface(
            widget,
            QAccessible.Role.ComboBox
            if isinstance(widget, QComboBox)
            else QAccessible.Role.EditableText,
        )
        assert any(label.buddy() is widget for label in form.findChildren(QLabel))
    value = form.findChild(QLineEdit, "field:" + FIELD)
    assert value is not None
    value.setFocus()
    assert QAccessible.queryAccessibleInterface(value).state().focused
    window.lock_editing(True)
    assert QAccessible.queryAccessibleInterface(value).state().disabled
    assert not window.commands["validate"].isEnabled()
    window.lock_editing(False)
    assert not QAccessible.queryAccessibleInterface(value).state().disabled


def test_status_fields_keep_complete_keyboard_readable_messages(
    desktop: Desktop, qtbot: QtBot
) -> None:
    window = desktop.window
    bar = window.statusBar()
    assert isinstance(bar, SessionStatusBar)
    message = (
        "An exact operation message that exceeds the available status width. " * 600
    )
    window.show_message(message)
    assert bar.currentMessage() == message
    for field in (bar.message, window.recovery_status):
        _interface(field, QAccessible.Role.EditableText)
        assert field.isReadOnly()
        field.setFocus()
        QTest.keyClick(field, Qt.Key.Key_End)
        assert field.cursorPosition() == len(field.text())
        accessible = QAccessible.queryAccessibleInterface(field)
        assert accessible.text(QAccessible.Text.Value) == field.text()
        QTest.keyClick(field, Qt.Key.Key_Home)
        assert field.cursorPosition() == 0
    bar.showMessage("Temporary", 10)
    qtbot.waitUntil(lambda: not bar.currentMessage())


def test_keyboard_validation_diagnostic_focus_and_tab_escape(
    desktop: Desktop, qtbot: QtBot, reference_bytes: bytes
) -> None:
    window = desktop.window
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    assert window.builder.focus_path(FIELD)
    field = window.builder.findChild(QLineEdit, "field:" + FIELD)
    assert field is not None
    field.selectAll()
    QTest.keyClicks(field, "1e-")
    QTest.keyClick(field, Qt.Key.Key_Tab)
    first = QApplication.focusWidget()
    assert first is not None
    QTest.keyClick(first, Qt.Key.Key_Tab)
    second = QApplication.focusWidget()
    assert second is not None and second is not first
    options = next(
        (widget for widget in (first, second) if isinstance(widget, QToolButton)),
        None,
    )
    assert options is not None, (
        (type(first).__name__, first.objectName()),
        (type(second).__name__, second.objectName()),
    )
    assert options.accessibleName() == "Options for " + FIELD
    _interface(options, QAccessible.Role.ButtonMenu)
    unit = next(widget for widget in (first, second) if isinstance(widget, QLineEdit))
    assert (
        isinstance(unit, QLineEdit)
        and unit.objectName() == "field:" + FIELD.removesuffix("value") + "unit"
    )
    QTest.keyClick(second, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert QApplication.focusWidget() is first
    QTest.keyClick(first, Qt.Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert QApplication.focusWidget() is field
    QTest.keyClick(field, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)
    qtbot.waitUntil(lambda: window.session.validation_current, timeout=10000)
    wait_idle(window, qtbot)
    diagnostics = window.diagnostics.table
    assert diagnostics.isVisible()
    matching = [
        diagnostics.topLevelItem(index)
        for index in range(diagnostics.topLevelItemCount())
    ]
    item = next(item for item in matching if item is not None and item.text(2) == FIELD)
    diagnostics.setCurrentItem(item)
    diagnostics.setFocus()
    QTest.keyClick(diagnostics, Qt.Key.Key_Return)
    focused = QApplication.focusWidget()
    assert isinstance(focused, QLineEdit) and focused.objectName() == "field:" + FIELD
    assert focused.text() == "1e-"
    QTest.keyClick(focused, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is not focused
    assert "Remedy:" in window.diagnostics.details.toPlainText()


def test_diagnostics_toggle_and_complete_metadata_keyboard_scrolling(
    desktop: Desktop, qtbot: QtBot, reference_bytes: bytes
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    window = desktop.window
    dock = window.findChild(QDockWidget, "diagnostics")
    assert dock is not None and not dock.isVisible()
    window.activateWindow()
    window.results.selector.setFocus()
    qtbot.waitUntil(window.results.selector.hasFocus)
    QTest.keyClick(
        window.results.selector, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier
    )
    qtbot.waitUntil(dock.isVisible)
    QTest.keyClick(
        window.results.selector, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier
    )
    qtbot.waitUntil(lambda: not dock.isVisible())
    summary = window.results.summary
    text = (window.results.status.text(), window.results.notices.text())
    summary.setFocus()
    QApplication.processEvents()
    bar = summary.verticalScrollBar()
    assert bar.maximum() > 0
    for _ in range(20):
        QTest.keyClick(summary, Qt.Key.Key_PageDown)
    assert bar.value() == bar.maximum()
    assert text == (window.results.status.text(), window.results.notices.text())
    QTest.keyClick(summary, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is not summary


def test_chart_has_named_accessible_table_and_status_text(
    desktop: Desktop, qtbot: QtBot, reference_bytes: bytes
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    window = desktop.window
    window.pages.setCurrentWidget(window.results)
    window.results.tabs.setCurrentWidget(window.results.table)
    _interface(window.results.table, QAccessible.Role.Table)
    view = window.results.selected_view
    assert view is not None
    model = window.results.table.source_model
    assert model.view is view and model.rowCount() == len(view.rows)
    for row_index, row in enumerate(view.rows):
        for column, cell in enumerate(row.cells):
            assert (
                model.data(
                    model.index(row_index, column), Qt.ItemDataRole.AccessibleTextRole
                )
                == cell.display_text
            )
            description = str(
                model.data(
                    model.index(row_index, column),
                    Qt.ItemDataRole.AccessibleDescriptionRole,
                )
            )
            assert (
                cell.source.path in description and cell.source.checksum in description
            )
    assert "CURRENT" in window.results.status.text()
    assert "calculation_status" in window.results.status.text()
    assert "evidence_status" in window.results.status.text()


@pytest.mark.parametrize("theme", ("light", "dark"))
@pytest.mark.parametrize("scale", (1, 2))
@pytest.mark.parametrize("size", ((800, 600), (1280, 900)))
def test_scaled_layout_and_palette_evidence(
    desktop: Desktop,
    qtbot: QtBot,
    tmp_path: Path,
    reference_bytes: bytes,
    theme: str,
    scale: int,
    size: tuple[int, int],
) -> None:
    prepare_result(desktop, qtbot, reference_bytes)
    window = desktop.window
    host_palette = _palette(theme)
    window.setPalette(host_palette)
    assert_palette_retained(window.palette(), host_palette)
    font = QFont(window.font())
    font.setPointSizeF(font.pointSizeF() * scale)
    window.setFont(font)
    window.resize(*size)
    window.pages.setCurrentWidget(window.builder)
    assert window.builder.focus_path(FIELD)
    QApplication.processEvents()
    assert window.statusBar().width() <= window.width()
    status_bounds = window.statusBar().rect()
    assert status_bounds.contains(window.recovery_status.geometry())
    builder_image = tmp_path / f"builder-{theme}-{scale}x-{size[0]}x{size[1]}.png"
    assert window.grab().save(str(builder_image))
    field = window.builder.findChild(QLineEdit, "field:" + FIELD)
    assert field is not None and field.isVisible()
    visible_field_height = field.visibleRegion().boundingRect().height()
    required_field_height = field.fontMetrics().height()
    palette = field.palette()
    ratios = {
        "input_text": _contrast(
            palette.color(QPalette.ColorRole.Text),
            palette.color(QPalette.ColorRole.Base),
        ),
        "selected_text": _contrast(
            palette.color(QPalette.ColorRole.HighlightedText),
            palette.color(QPalette.ColorRole.Highlight),
        ),
        "window_text": _contrast(
            window.palette().color(QPalette.ColorRole.WindowText),
            window.palette().color(QPalette.ColorRole.Window),
        ),
    }
    window.pages.setCurrentWidget(window.results)
    window.results.tabs.setCurrentWidget(window.results.table)
    QApplication.processEvents()
    result_image = tmp_path / f"results-{theme}-{scale}x-{size[0]}x{size[1]}.png"
    assert window.grab().save(str(result_image))
    expanded_viewport_height = window.results.table.viewport().height()
    window.results.details.setFocus()
    QTest.keyClick(window.results.details, Qt.Key.Key_Space)
    QApplication.processEvents()
    assert not window.results.summary.isVisible()
    collapsed_image = tmp_path / f"collapsed-{theme}-{scale}x-{size[0]}x{size[1]}.png"
    assert window.grab().save(str(collapsed_image))
    collapsed_viewport_height = window.results.table.viewport().height()
    print(
        json.dumps(
            {
                "check": "controlled-palette-and-widget-font-scaling",
                "theme": theme,
                "font_scale": scale,
                "requested_size": size,
                "actual_size": (window.width(), window.height()),
                "visible_builder_field_height": visible_field_height,
                "builder_font_height": required_field_height,
                "table_viewport_height": expanded_viewport_height,
                "collapsed_table_viewport_height": collapsed_viewport_height,
                "table_font_height": window.results.table.fontMetrics().height(),
                "contrast": ratios,
                "screenshots": tuple(
                    map(str, (builder_image, result_image, collapsed_image))
                ),
                "qt_platform": QApplication.platformName(),
            },
            sort_keys=True,
        )
    )
    assert all(ratio >= 4.5 for ratio in ratios.values())
    assert window.width() <= size[0] and window.height() <= size[1]
    assert visible_field_height >= required_field_height
    assert expanded_viewport_height >= window.results.table.fontMetrics().height()
    assert collapsed_viewport_height >= 3 * window.results.table.fontMetrics().height()
