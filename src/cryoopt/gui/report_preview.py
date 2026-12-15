"""Display a composed report and the sources behind each value."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QPlainTextEdit,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cryoopt.gui.report_figure_view import ReportFigureView
from cryoopt.gui.report_metadata import ReportMetadataTable
from cryoopt.gui.view_table import ViewTable
from cryoopt.reporting.document import ReportDocument, ReportFigure, ReportSection
from cryoopt.visualization.view_types import ViewSpec

_EMPTY_REPORT = (
    "Run an analysis, compare scenarios or optimize a design. "
    "Then choose Report → Compose report."
)


class ReportPreview(QWidget):
    figure_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.document: ReportDocument | None = None
        layout = QVBoxLayout(self)
        self.identity = QLabel(_EMPTY_REPORT)
        self.identity.setWordWrap(True)
        self.identity.setAccessibleDescription("Report settings")
        self.identity.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        layout.addWidget(self.identity)
        self.sections = _selector("Report section")
        self.sections.currentIndexChanged.connect(self._section_selected)
        layout.addWidget(self.sections)
        self.sections.hide()
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.tabs.hide()

        self.notes = _text("Report section notes")
        self.statuses = ReportMetadataTable("Report section statuses and source paths")
        self._notes_tab = self.tabs.addTab(
            _panel(self.notes, self.statuses), "&Notes and status"
        )

        self.tables = _selector("Report section table")
        self.tables.currentIndexChanged.connect(self._table_selected)
        self.table = ViewTable()
        self.table_details = _text("Selected report table identity and notices")
        self._tables_tab = self.tabs.addTab(
            _panel(self.tables, self.table_details, self.table), "&Tables"
        )

        self.citations = _selector("Deduplicated report citation")
        self.citations.currentIndexChanged.connect(self._citation_selected)
        self.citation_table = ViewTable()
        self.citation_table.setAccessibleName(
            "Citation fields and original source values"
        )
        self.citation_details = _text("Citation identity and notices")
        self.bindings = ReportMetadataTable("Every original citation binding")
        self._citations_tab = self.tabs.addTab(
            _panel(
                self.citations,
                self.citation_details,
                self.citation_table,
                self.bindings,
            ),
            "&Citations",
        )

        self.figures = _selector("Report figure")
        self.figures.currentIndexChanged.connect(self._figure_selected)
        self.figure_details = _text("Selected report figure identity and notices")
        self.figure = ReportFigureView()
        self.figure_zoom = _selector("Report figure zoom")
        for label, scale in (
            ("Fit", None),
            ("100%", 1.0),
            ("150%", 1.5),
            ("200%", 2.0),
        ):
            self.figure_zoom.addItem(label, scale)
        self.figure_scroll = QScrollArea()
        self.figure_scroll.setWidget(self.figure)
        self.figure_scroll.setWidgetResizable(True)
        self.figure_zoom.currentIndexChanged.connect(self._figure_zoom_changed)
        self.figure_table = ViewTable()
        self.figure_table.setAccessibleName(
            "Exact source values behind the report figure"
        )
        figure_tabs = QTabWidget()
        figure_tabs.addTab(_panel(self.figure_zoom, self.figure_scroll), "&Image")
        figure_tabs.addTab(self.figure_table, "Exact &values")
        self._figures_tab = self.tabs.addTab(
            _panel(self.figures, self.figure_details, figure_tabs), "&Figures"
        )

        self.source_details = QLabel()
        self.source_details.setTextFormat(Qt.TextFormat.PlainText)
        self.source_details.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.source_details.setWordWrap(True)
        self.sources = ReportMetadataTable("Report sources and checksums")
        self._sources_tab = self.tabs.addTab(
            _panel(self.source_details, self.sources), "&Sources"
        )
        self.audit = ReportMetadataTable("Complete report source-path audit appendix")
        self.tabs.addTab(self.audit, "Source &audit")

    @property
    def selected_figure(self) -> ReportFigure | None:
        section = self._section()
        index = self.figures.currentIndex()
        return (
            section.figures[index]
            if section is not None and 0 <= index < len(section.figures)
            else None
        )

    def set_document(self, document: ReportDocument, semantic_hash: str) -> None:
        self.document = document
        policy = document.policy
        count = len(document.sources)
        disclosure = "included" if policy.include_authored_text else "excluded"
        self.identity.setText(
            f"{count} {'source' if count == 1 else 'sources'}   ·   "
            f"Temperatures in {policy.temperature_unit}   ·   "
            f"Figures {'enabled' if policy.include_figures else 'disabled'}   ·   "
            f"Authored text {disclosure}"
        )
        self.source_details.setText(
            f"Report checksum   {semantic_hash}\n"
            f"Schema {document.report_schema_version}   ·   "
            f"Limits of {policy.max_cells:,} cells, {policy.max_pages:,} pages "
            f"and {policy.max_pdf_bytes:,} bytes per PDF"
        )
        _items(self.sections, tuple(section.title for section in document.sections))
        self.sources.source_model.set_sources(document.sources)
        self.audit.source_model.set_audit(document.audit)
        self._section_selected(0)
        self.sections.show()
        self.tabs.show()

    def set_figure_png(self, data: bytes) -> None:
        if self.selected_figure is not None:
            self.figure.set_png(data)

    def clear(self) -> None:
        self.document = None
        self.sections.hide()
        self.tabs.hide()
        self.source_details.clear()
        _items(self.sections, ())
        self.sources.source_model.set_sources(())
        self.audit.source_model.set_audit(())
        self._section_selected(-1)
        self.identity.setText(_EMPTY_REPORT)

    def _section(self) -> ReportSection | None:
        index = self.sections.currentIndex()
        return (
            self.document.sections[index]
            if self.document is not None and 0 <= index < len(self.document.sections)
            else None
        )

    def _section_selected(self, index: int) -> None:
        section = self._section()
        self.notes.setVisible(bool(section and section.notes))
        self.statuses.setVisible(bool(section and section.statuses))
        self.notes.setPlainText("\n".join(section.notes) if section else "")
        self.statuses.source_model.set_statuses(section.statuses if section else ())
        _items(
            self.tables, tuple(view.title for view in section.tables) if section else ()
        )
        _items(
            self.citations,
            tuple(item.citation_id for item in section.citations) if section else (),
        )
        _items(
            self.figures,
            tuple(f"{item.figure_id}: {item.view.title}" for item in section.figures)
            if section
            else (),
        )
        self._table_selected(self.tables.currentIndex())
        self._citation_selected(self.citations.currentIndex())
        self._figure_selected(self.figures.currentIndex())
        if section is not None:
            self._show_section(section)

    def _show_section(self, section: ReportSection) -> None:
        choices = (
            (self._figures_tab, bool(section.figures)),
            (self._citations_tab, bool(section.citations)),
            (self._notes_tab, bool(section.notes or section.statuses)),
            (self._tables_tab, bool(section.tables)),
        )
        for tab, populated in choices:
            self.tabs.setTabEnabled(tab, populated)
        has_audit = bool(self.document and self.document.audit)
        self.tabs.setTabEnabled(self.tabs.indexOf(self.audit), has_audit)
        if section.section_id == "12" and has_audit:
            self.tabs.setCurrentWidget(self.audit)
        else:
            first = next((tab for tab, active in choices if active), self._sources_tab)
            self.tabs.setCurrentIndex(first)

    def _table_selected(self, index: int) -> None:
        section = self._section()
        view = (
            section.tables[index]
            if section and 0 <= index < len(section.tables)
            else None
        )
        self.table.set_view(view)
        self.table_details.setPlainText(_view_details(view))

    def _citation_selected(self, index: int) -> None:
        section = self._section()
        citation = (
            section.citations[index]
            if section and 0 <= index < len(section.citations)
            else None
        )
        self.citation_table.set_view(citation.table if citation else None)
        self.citation_details.setPlainText(
            _view_details(citation.table if citation else None)
        )
        self.bindings.source_model.set_bindings(citation.bindings if citation else ())

    def _figure_selected(self, index: int) -> None:
        self.figure.clear()
        figure = self.selected_figure
        self.figure_table.set_view(figure.view if figure else None)
        details = _view_details(figure.view if figure else None)
        if figure is not None:
            details = (
                f"Figure: {figure.figure_id}\n"
                f"Metric: {figure.metric_id or '(default)'}\n{details}"
            )
        self.figure_details.setPlainText(details)
        if figure is not None:
            self.figure_requested.emit(figure)

    def _figure_zoom_changed(self, index: int) -> None:
        scale = self.figure_zoom.currentData()
        self.figure_scroll.setWidgetResizable(scale is None)
        self.figure.set_zoom(scale)


def _selector(name: str) -> QComboBox:
    widget = QComboBox()
    widget.setAccessibleName(name)
    return widget


def _text(name: str) -> QPlainTextEdit:
    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    widget.setAccessibleName(name)
    widget.setMaximumHeight(150)
    return widget


def _panel(*widgets: QWidget) -> QWidget:
    panel = QWidget()
    layout = QVBoxLayout(panel)
    for widget in widgets:
        layout.addWidget(
            widget,
            1
            if isinstance(
                widget, (ViewTable, QTabWidget, QScrollArea, ReportMetadataTable)
            )
            else 0,
        )
    return panel


def _items(selector: QComboBox, labels: tuple[str, ...]) -> None:
    selector.blockSignals(True)
    selector.clear()
    selector.addItems(labels)
    selector.blockSignals(False)


def _view_details(view: ViewSpec | None) -> str:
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
