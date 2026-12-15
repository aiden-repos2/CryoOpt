"""Native capture helpers; painted button surfaces need visual contrast review."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NotRequired, TypedDict

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QWidget,
)
from pytestqt.qtbot import QtBot
from tests.gui._accessibility_support import contrast
from tests.gui.test_workflow_boundaries import Desktop, wait_idle

from cryoopt.gui.main_window import MainWindow

ROLE = QPalette.ColorRole


def _ratios(widget: QWidget) -> dict[str, float]:
    pairs = [(ROLE.Text, ROLE.Base)]
    if isinstance(widget, QCheckBox):
        pairs = [(ROLE.WindowText, ROLE.Window)]
    elif isinstance(widget, (QAbstractButton, QComboBox)):
        pairs = [(ROLE.ButtonText, ROLE.Button)]
    if isinstance(widget, QAbstractItemView) and widget.alternatingRowColors():
        pairs += [(ROLE.Text, ROLE.AlternateBase)]
    if isinstance(widget, (QAbstractItemView, QLineEdit, QPlainTextEdit)):
        pairs += [(ROLE.HighlightedText, ROLE.Highlight)]
    palette = widget.palette()
    return {
        f"{group.name}:{foreground.name}/{background.name}": contrast(
            palette.color(group, foreground), palette.color(group, background)
        )
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive)
        for foreground, background in pairs
    }


@contextmanager
def native_desktop(
    qapp: QApplication,
    qtbot: QtBot,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scheme: Qt.ColorScheme,
    scale: int = 1,
) -> Iterator[Desktop]:
    if qapp.platformName() != "cocoa":
        pytest.skip(
            "Requires native Cocoa; synthetic/offscreen palettes do not qualify"
        )
    hints = qapp.styleHints()
    window = None
    try:
        hints.setColorScheme(scheme)
        qtbot.waitUntil(lambda: hints.colorScheme() == scheme, timeout=10000)
        qapp.processEvents()
        window = MainWindow(tmp_path / "recovery")
        desktop = Desktop(window, [])
        monkeypatch.setattr(
            window,
            "show_error",
            lambda message, details=None: desktop.errors.append(message),
        )
        monkeypatch.setattr(window, "confirm_abandon", lambda: True)
        monkeypatch.setattr(
            QMessageBox,
            "question",
            lambda *args, **kwargs: QMessageBox.StandardButton.No,
        )
        font = QFont(window.font())
        font.setPointSizeF(font.pointSizeF() * scale)
        window.setFont(font)
        window.resize(1280, 900)
        with qtbot.waitExposed(window, timeout=10000):
            window.show()
        window.raise_()
        window.activateWindow()
        qtbot.waitUntil(window.isActiveWindow, timeout=10000)
        yield desktop
    finally:
        try:
            if window is not None:
                window.recovery.timer.stop()
                wait_idle(window, qtbot)
                window.close()
                qtbot.waitUntil(lambda: not window.isVisible(), timeout=10000)
                window.result_actions.documents.close()
                window.deleteLater()
        finally:
            hints.unsetColorScheme()
            qapp.processEvents()


ControlSample = TypedDict(
    "ControlSample",
    {
        "class": str,
        "contrast": dict[str, float],
        "name": str,
        "checked": bool | None,
        "font_point_size": float,
    },
)


class PageSample(TypedDict):
    screenshot: str
    controls: list[ControlSample]
    effective_scheme: NotRequired[str]
    colors: NotRequired[dict[str, str]]


def snapshot(window: MainWindow, path: Path) -> PageSample:
    QApplication.processEvents()
    assert window.grab().save(str(path))
    controls = (
        QAbstractButton,
        QAbstractItemView,
        QComboBox,
        QLineEdit,
        QPlainTextEdit,
    )
    return {
        "screenshot": str(path),
        "controls": [
            {
                "class": type(widget).__name__,
                "name": widget.accessibleName() or widget.objectName(),
                "checked": widget.isChecked()
                if isinstance(widget, QAbstractButton)
                else None,
                "font_point_size": widget.font().pointSizeF(),
                "contrast": _ratios(widget),
            }
            for widget in window.findChildren(QWidget)
            if isinstance(widget, controls)
            and widget.isVisible()
            and widget.isEnabled()
        ],
    }
