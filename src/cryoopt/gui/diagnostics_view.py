"""Complete, keyboard-accessible diagnostic details and field navigation."""

import json

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDockWidget,
    QPlainTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cryoopt.contracts.diagnostics import Diagnostic


class DiagnosticsView(QWidget):
    focus_requested = Signal(str)
    availability_changed = Signal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._diagnostics: tuple[Diagnostic, ...] = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.table = QTreeWidget()
        self.table.setHeaderLabels(["Severity", "Code", "Field", "Object", "Message"])
        self.table.setAccessibleName("Validation and analysis diagnostics")
        self.table.setRootIsDecorated(False)
        self.table.currentItemChanged.connect(self._selected)
        self.table.itemActivated.connect(self._activated)
        for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            shortcut = QShortcut(QKeySequence(key), self.table)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(self._activate_current)
        layout.addWidget(self.table, 2)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setAccessibleName("Diagnostic context and remedy")
        self.details.setPlaceholderText(
            "Select a diagnostic; press Enter to inspect its field."
        )
        layout.addWidget(self.details, 1)

    def set_diagnostics(self, diagnostics: tuple[Diagnostic, ...]) -> None:
        self._diagnostics = diagnostics
        self.table.clear()
        self.details.clear()
        for index, diagnostic in enumerate(diagnostics):
            item = QTreeWidgetItem(
                [
                    diagnostic.severity.value,
                    diagnostic.code,
                    diagnostic.path,
                    diagnostic.object_id or "",
                    diagnostic.message,
                ]
            )
            item.setData(0, Qt.ItemDataRole.UserRole, index)
            self.table.addTopLevelItem(item)
        if diagnostics:
            first = self.table.topLevelItem(0)
            if first is not None:
                self.table.setCurrentItem(first)
        self.availability_changed.emit(bool(diagnostics))

    def _selected(
        self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None
    ) -> None:
        if current is None:
            return
        diagnostic = self._diagnostics[current.data(0, Qt.ItemDataRole.UserRole)]
        context = diagnostic.model_dump(mode="json")["context"]
        self.details.setPlainText(
            f"{diagnostic.severity.value}: {diagnostic.code}\n{diagnostic.message}\n"
            f"Field: {diagnostic.path or '(project)'}\n"
            f"Object: {diagnostic.object_id or '(none)'}\n"
            f"Remedy: {diagnostic.remedy or '(not supplied)'}\n"
            f"Caused by: {diagnostic.caused_by or '(none)'}\n"
            f"Context: {json.dumps(context, indent=2, ensure_ascii=False)}"
        )

    def _activated(self, item: QTreeWidgetItem, column: int) -> None:
        self.focus_requested.emit(
            self._diagnostics[item.data(0, Qt.ItemDataRole.UserRole)].path
        )

    def _activate_current(self) -> None:
        item = self.table.currentItem()
        if item is not None:
            self._activated(item, 0)


class DiagnosticsDock(QDockWidget):
    def __init__(self, view: DiagnosticsView, parent: QWidget) -> None:
        super().__init__("Diagnostics - press Enter to inspect a field", parent)
        self.setObjectName("diagnostics")
        self.setWidget(view)
        self.toggleViewAction().setShortcut(QKeySequence("Ctrl+D"))
        view.availability_changed.connect(self.setVisible)
        self._resize_for_font()
        self.hide()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._resize_for_font()

    def _resize_for_font(self) -> None:
        self.setMaximumHeight(self.fontMetrics().height() * 5 + 40)
