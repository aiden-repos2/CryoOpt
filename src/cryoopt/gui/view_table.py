"""A source-mapped table model; binding large views does not create per-cell widgets."""

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QModelIndex,
    QPersistentModelIndex,
    QSize,
    Qt,
)
from PySide6.QtWidgets import QAbstractItemView, QTableView, QWidget

from cryoopt.visualization.view_types import ViewSpec


class ViewTableModel(QAbstractTableModel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view: ViewSpec | None = None

    def set_view(self, view: ViewSpec | None) -> None:
        self.beginResetModel()
        self.view = view
        self.endResetModel()

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex | None = None
    ) -> int:
        return (
            0
            if (parent is not None and parent.isValid()) or self.view is None
            else len(self.view.rows)
        )

    def columnCount(
        self, parent: QModelIndex | QPersistentModelIndex | None = None
    ) -> int:
        return (
            0
            if (parent is not None and parent.isValid()) or self.view is None
            else len(self.view.columns)
        )

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if self.view is None or not index.isValid():
            return None
        cell = self.view.rows[index.row()].cells[index.column()]
        if role in {Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole}:
            return cell.display_text
        if role in {
            Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.AccessibleDescriptionRole,
        }:
            statuses = ", ".join(f"{tag.name}: {tag.value}" for tag in cell.statuses)
            return (
                f"{cell.cell_id}\nSource: {cell.source.path}\n"
                f"Checksum: {cell.source.checksum}\n"
                f"Status: {statuses or '(none)'}\n"
                f"Diagnostics: {', '.join(cell.diagnostic_codes) or '(none)'}"
            )
        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if self.view is None or role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self.view.columns[section].label
        return section + 1


class ViewTable(QTableView):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.source_model = ViewTableModel(self)
        self.setModel(self.source_model)
        self.setAccessibleName("Exact source values behind the selected chart")
        self.setTabKeyNavigation(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.horizontalHeader().setDefaultSectionSize(190)

    def set_view(self, view: ViewSpec | None) -> None:
        self.source_model.set_view(view)
        self.updateGeometry()

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        row = max(
            self.fontMetrics().height(),
            self.verticalHeader().defaultSectionSize(),
            self.sizeHintForRow(0),
        )
        header = self.horizontalHeader()
        height = 2 * self.frameWidth() + row
        if not header.isHidden():
            height += header.sizeHint().height()
        # Reserve native scrollbar space before overflow changes the viewport.
        if self.horizontalScrollBarPolicy() != Qt.ScrollBarPolicy.ScrollBarAlwaysOff:
            height += self.horizontalScrollBar().sizeHint().height()
        return QSize(hint.width(), max(hint.height(), height))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in {QEvent.Type.FontChange, QEvent.Type.StyleChange}:
            self.updateGeometry()
