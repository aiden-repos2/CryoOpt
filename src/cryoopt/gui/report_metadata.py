"""Display report settings, sources, field values and audit entries."""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtWidgets import QAbstractItemView, QTableView, QWidget

from cryoopt.reporting.document import ReportAuditEntry, ReportDocument, ReportSource
from cryoopt.visualization.view_types import SourceRef, StatusTag, ViewSpec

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


def report_summary(document: ReportDocument) -> str:
    policy = document.policy
    count = len(document.sources)
    disclosure = "included" if policy.include_authored_text else "excluded"
    return (
        f"{count} {'source' if count == 1 else 'sources'}   ·   "
        f"Temperatures in {policy.temperature_unit}   ·   "
        f"Figures {'enabled' if policy.include_figures else 'disabled'}   ·   "
        f"Authored text {disclosure}"
    )


def report_details(document: ReportDocument, semantic_hash: str) -> str:
    policy = document.policy
    return (
        f"Report checksum   {semantic_hash}\n"
        f"Schema {document.report_schema_version}   ·   "
        f"Limits of {policy.max_cells:,} cells, {policy.max_pages:,} pages "
        f"and {policy.max_pdf_bytes:,} bytes per PDF"
    )


def view_details(view: ViewSpec | None) -> str:
    if view is None:
        return ""
    return "\n".join(
        (
            f"View: {view.view_id}; kind: {view.kind}\n"
            f"Checksum: {view.source_checksum}",
            f"Result fingerprint: {view.source_result_fingerprint or '(none)'}",
            *(
                f"{item.name}: {item.value} | {item.source.checksum} {item.source.path}"
                for item in view.statuses
            ),
            *view.notices,
        )
    )
