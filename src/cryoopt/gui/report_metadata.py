"""Lazy table access to immutable report metadata, bindings and audit entries."""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import QAbstractItemView, QTableView, QWidget

from cryoopt.reporting.document import ReportAuditEntry, ReportSource
from cryoopt.visualization.view_types import SourceRef, StatusTag

type MetadataEntry = ReportAuditEntry | ReportSource | SourceRef | StatusTag


class ReportMetadataModel(QAbstractTableModel):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.entries: tuple[MetadataEntry, ...] = ()
        self._headers: tuple[str, ...] = ()

    def set_audit(self, entries: tuple[ReportAuditEntry, ...]) -> None:
        self._set(("Item", "Checksum", "Source path"), entries)

    def set_sources(self, entries: tuple[ReportSource, ...]) -> None:
        self._set(("Source type", "Checksum", "Result fingerprint"), entries)

    def set_statuses(self, entries: tuple[StatusTag, ...]) -> None:
        self._set(("Status", "Value", "Checksum", "Source path"), entries)

    def set_bindings(self, entries: tuple[SourceRef, ...]) -> None:
        self._set(("Checksum", "Source path"), entries)

    def _set(
        self, headers: tuple[str, ...], entries: tuple[MetadataEntry, ...]
    ) -> None:
        self.beginResetModel()
        self._headers, self.entries = headers, entries
        self.endResetModel()

    def rowCount(
        self, parent: QModelIndex | QPersistentModelIndex | None = None
    ) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.entries)

    def columnCount(
        self, parent: QModelIndex | QPersistentModelIndex | None = None
    ) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._headers)

    def data(
        self,
        index: QModelIndex | QPersistentModelIndex,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if (
            not index.isValid()
            or not 0 <= index.row() < len(self.entries)
            or not 0 <= index.column() < len(self._headers)
        ):
            return None
        item = self.entries[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return item
        if role not in {
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.AccessibleTextRole,
        }:
            return None
        values: tuple[str, ...]
        if isinstance(item, ReportAuditEntry):
            values = (item.item_id, item.source.checksum, item.source.path)
        elif isinstance(item, ReportSource):
            values = (item.source_kind, item.checksum, item.result_fingerprint)
        elif isinstance(item, StatusTag):
            values = (
                item.name,
                item.value,
                item.source.checksum,
                item.source.path,
            )
        else:
            values = (item.checksum, item.path)
        return values[index.column()]

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> object:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._headers[section] if 0 <= section < len(self._headers) else None
        return section + 1


class ReportMetadataTable(QTableView):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.source_model = ReportMetadataModel(self)
        self.setModel(self.source_model)
        self.setAccessibleName(name)
        self.setTabKeyNavigation(False)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.horizontalHeader().setDefaultSectionSize(240)
