from dataclasses import replace

import pytest
from PySide6.QtCore import QBuffer, QIODevice, QModelIndex, Qt
from PySide6.QtGui import QColor, QImage, QImageWriter
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from cryoopt.gui.report_preview import ReportPreview
from cryoopt.reporting.document import (
    SECTION_TITLES,
    ReportAuditEntry,
    ReportCitation,
    ReportDocument,
    ReportFigure,
    ReportPolicy,
    ReportSection,
    ReportSource,
)
from cryoopt.visualization.view_types import (
    DisplayCell,
    SourceRef,
    StatusTag,
    TableColumn,
    ViewRow,
    ViewSpec,
)

SOURCE = SourceRef("sha256:" + "a" * 64, "/result/value")
STATUS = StatusTag("calculation_status", "incomplete", replace(SOURCE, path="/status"))


def _view(identifier: str) -> ViewSpec:
    cell = DisplayCell(
        identifier + ":value",
        SOURCE,
        1.2345678901234567,
        "W",
        1.2345678901234567,
        "W",
        "1.2345679 W",
        statuses=(STATUS,),
        diagnostic_codes=("SOURCE_NOTICE",),
    )
    unavailable = replace(
        cell,
        cell_id=identifier + ":unavailable",
        source=replace(SOURCE, path="/result/unavailable"),
        raw_value=None,
        display_value=None,
        display_text="Unavailable",
    )
    return ViewSpec(
        identifier,
        "stage_budget",
        "Recorded values",
        SOURCE.checksum,
        "sha256:" + "b" * 64,
        (TableColumn("value", "Value"),),
        (ViewRow("value", (cell,)), ViewRow("unavailable", (unavailable,))),
        statuses=(STATUS,),
        notices=("A figure notice with <literal> text.",),
    )


@pytest.fixture
def document() -> ReportDocument:
    sections = [
        ReportSection(str(index + 1), title)
        for index, title in enumerate(SECTION_TITLES)
    ]
    sections[0] = replace(
        sections[0],
        notes=("First note.", "<b>Authored literal text.</b>"),
        statuses=(STATUS,),
        tables=(_view("table-one"), _view("table-two")),
    )
    sections[8] = replace(
        sections[8],
        figures=(
            ReportFigure("first-figure", _view("figure-one"), "value"),
            ReportFigure("second-figure", _view("figure-two")),
        ),
    )
    sections[10] = replace(
        sections[10],
        citations=(
            ReportCitation(
                "one-deduplicated-citation",
                _view("citation"),
                (SOURCE, replace(SOURCE, path="/other/record/provenance/citations/0")),
            ),
        ),
    )
    return ReportDocument(
        sources=(
            ReportSource(SOURCE.checksum, "analysis_run", "sha256:" + "b" * 64),
            ReportSource(
                "sha256:" + "c" * 64, "scenario_comparison", "sha256:" + "d" * 64
            ),
        ),
        sections=tuple(sections),
        policy=ReportPolicy(include_authored_text=True),
        audit=(ReportAuditEntry("first-cell", SOURCE),),
    )


@pytest.fixture
def preview(qtbot: QtBot) -> ReportPreview:
    widget = ReportPreview()
    qtbot.addWidget(widget)
    widget.resize(1000, 720)
    widget.show()
    return widget


def test_preview_preserves_complete_sections_statuses_tables_and_sources(
    preview: ReportPreview, document: ReportDocument
) -> None:
    before = document.to_json()
    preview.set_document(document, document.semantic_hash)
    assert preview.document is document
    assert preview.sections.count() == len(SECTION_TITLES)
    assert preview.notes.toPlainText() == "\n".join(document.sections[0].notes)
    status_model = preview.statuses.source_model
    assert status_model.entries is document.sections[0].statuses
    assert status_model.rowCount() == 1
    assert tuple(
        status_model.data(status_model.index(0, column)) for column in range(4)
    ) == (STATUS.name, STATUS.value, STATUS.source.checksum, STATUS.source.path)
    for index, table in enumerate(document.sections[0].tables):
        preview.tables.setCurrentIndex(index)
        assert preview.table.source_model.view is table
        assert (
            preview.table.source_model.data(preview.table.source_model.index(0, 0))
            == table.rows[0].cells[0].display_text
        )
        assert table.rows[0].cells[0].raw_value == 1.2345678901234567
        assert table.rows[1].cells[0].raw_value is None
        assert table.notices[0] in preview.table_details.toPlainText()
    sources = preview.sources.source_model
    assert sources.entries is document.sources
    for row, source in enumerate(document.sources):
        assert tuple(
            sources.data(sources.index(row, column)) for column in range(3)
        ) == (source.source_kind, source.checksum, source.result_fingerprint)
    identity = preview.identity.text()
    for value in (
        "2 sources",
        "Temperatures in K",
        "Figures enabled",
        "Authored text included",
    ):
        assert value in identity
    assert document.semantic_hash not in identity
    preview.tabs.setCurrentIndex(4)
    assert preview.source_details.isVisible()
    for value in (document.semantic_hash, "Schema 1", "100,000", "500", "104,857,600"):
        assert value in preview.source_details.text()
    assert (
        preview.source_details.textInteractionFlags()
        & Qt.TextInteractionFlag.TextSelectableByKeyboard
    )
    assert document.to_json() == before


def test_report_only_opens_populated_tabs(
    preview: ReportPreview, document: ReportDocument
) -> None:
    assert preview.tabs.isHidden() and preview.sections.isHidden()
    assert "Compose report" in preview.identity.text()
    first = replace(document.sections[0], notes=())
    remaining = tuple(replace(item, figures=()) for item in document.sections[2:])
    tables = replace(document.sections[1], tables=first.tables)
    report = replace(
        document,
        sections=(first, tables, *remaining),
        sources=document.sources[:1],
        policy=ReportPolicy(temperature_unit="mK", include_figures=False),
        audit=(),
    )
    preview.set_document(report, report.semantic_hash)
    assert "1 source " in preview.identity.text()
    assert "Temperatures in mK" in preview.identity.text()
    assert "Figures disabled" in preview.identity.text()
    assert "Authored text excluded" in preview.identity.text()
    assert preview.statuses.isVisible() and preview.notes.isHidden()
    assert not preview.tabs.isTabEnabled(5)
    preview.sections.setCurrentIndex(1)
    assert preview.table.isVisible()
    assert not preview.tabs.isTabEnabled(0)
    preview.sections.setCurrentIndex(2)
    assert preview.sources.isVisible()
    preview.set_document(document, document.semantic_hash)
    assert preview.notes.isVisible() and preview.statuses.isVisible()
    assert preview.tabs.isTabEnabled(5)
    preview.sections.setCurrentIndex(8)
    assert preview.figures.isVisible()
    assert not preview.tabs.isTabEnabled(1)
    preview.sections.setCurrentIndex(10)
    assert preview.citations.isVisible()
    assert not preview.tabs.isTabEnabled(3)
    preview.sections.setCurrentIndex(0)
    assert preview.notes.isVisible() and preview.tabs.isTabEnabled(1)


def test_citation_preview_keeps_deduplicated_entry_and_all_original_bindings(
    preview: ReportPreview, document: ReportDocument
) -> None:
    preview.set_document(document, "report-hash")
    preview.sections.setCurrentIndex(10)
    citation = document.sections[10].citations[0]
    assert preview.citations.count() == 1
    assert preview.citations.currentText() == citation.citation_id
    assert preview.citation_table.source_model.view is citation.table
    model = preview.bindings.source_model
    assert model.entries is citation.bindings
    assert model.rowCount() == len(citation.bindings)
    for index, binding in enumerate(citation.bindings):
        assert model.data(model.index(index, 0)) == binding.checksum
        assert model.data(model.index(index, 1)) == binding.path
        assert model.data(model.index(index, 1), Qt.ItemDataRole.UserRole) is binding


def test_figure_requests_use_exact_objects_and_keep_accessible_values(
    preview: ReportPreview, document: ReportDocument, qtbot: QtBot
) -> None:
    requested: list[ReportFigure] = []
    preview.figure_requested.connect(requested.append)
    preview.set_document(document, "report-hash")
    preview.sections.setCurrentIndex(8)
    first, second = document.sections[8].figures
    assert requested == [first]
    assert preview.selected_figure is first
    assert preview.figure_table.source_model.view is first.view
    assert "Metric: value" in preview.figure_details.toPlainText()
    preview.set_figure_png(_png())
    assert not preview.figure.pixmap().isNull()
    preview.figures.setCurrentIndex(1)
    assert requested == [first, second]
    assert preview.selected_figure is second
    assert preview.figure.pixmap().isNull()
    assert preview.figure_table.source_model.view is second.view
    preview.set_figure_png(_png())
    preview.tabs.setCurrentIndex(3)
    qtbot.waitUntil(lambda: preview.figure.isVisible())
    for size in ((1000, 720), (800, 1000)):
        preview.resize(*size)
        qtbot.waitUntil(lambda: preview.figure.pixmap().width() > 0)
        image = preview.figure.pixmap()
        assert image.width() <= preview.figure.width()
        assert image.height() <= preview.figure.height()
        assert abs(image.width() - 2 * image.height()) <= 1
    preview.figure_zoom.setCurrentIndex(3)
    qtbot.waitUntil(lambda: preview.figure.pixmap().width() == 1600)
    assert preview.figure.pixmap().height() == 800
    assert preview.figure_scroll.horizontalScrollBar().maximum() > 0
    preview.figure_zoom.setCurrentIndex(1)
    assert preview.figure.pixmap().width() == 800
    assert preview.figure.pixmap().height() == 400
    with pytest.raises(ValueError, match="PNG"):
        preview.set_figure_png(b"not an image")
    assert preview.figure.pixmap().isNull()
    assert preview.figure_table.source_model.view is second.view


def _png() -> bytes:
    image = QImage(800, 400, QImage.Format.Format_RGB32)
    image.fill(QColor("navy"))
    buffer = QBuffer()
    assert buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert QImageWriter(buffer, b"PNG").write(image)
    return bytes(buffer.data().data())


def test_large_audit_is_lazy_complete_and_does_not_create_entry_widgets(
    preview: ReportPreview, document: ReportDocument
) -> None:
    audit = tuple(
        ReportAuditEntry(f"cell-{index}", replace(SOURCE, path=f"/rows/{index}/value"))
        for index in range(100_000)
    )
    large = replace(document, audit=audit)
    # The first report creates Qt's drop-down lists. Compare one row with 100,000.
    preview.set_document(document, document.semantic_hash)
    preview.sections.setCurrentIndex(11)
    widget_count = len(preview.findChildren(QWidget))
    preview.set_document(large, "already-composed-hash")
    preview.sections.setCurrentIndex(11)
    assert preview.tabs.currentWidget() is preview.audit
    model = preview.audit.source_model
    assert model.entries is audit
    assert model.rowCount() == 100_000
    for row in (0, 50_000, 99_999):
        assert model.data(model.index(row, 0)) == audit[row].item_id
        assert model.data(model.index(row, 1)) == audit[row].source.checksum
        assert model.data(model.index(row, 2)) == audit[row].source.path
        assert model.data(model.index(row, 2), Qt.ItemDataRole.UserRole) is audit[row]
    assert model.rowCount(model.index(0, 0)) == 0
    assert model.columnCount(model.index(0, 0)) == 0
    assert model.data(QModelIndex()) is None
    assert len(preview.findChildren(QWidget)) == widget_count


def test_clear_removes_all_report_content_and_ignores_late_png(
    preview: ReportPreview, document: ReportDocument
) -> None:
    preview.set_document(document, "report-hash")
    preview.sections.setCurrentIndex(8)
    preview.set_figure_png(_png())
    preview.clear()
    assert not preview.source_details.text()
    assert preview.tabs.isHidden() and preview.sections.isHidden()
    assert preview.document is None and preview.selected_figure is None
    for selector in (
        preview.sections,
        preview.tables,
        preview.citations,
        preview.figures,
    ):
        assert selector.count() == 0
    for table in (preview.table, preview.citation_table, preview.figure_table):
        assert table.source_model.view is None
    for metadata in (
        preview.audit,
        preview.sources,
        preview.statuses,
        preview.bindings,
    ):
        assert metadata.source_model.rowCount() == 0
    assert not preview.notes.toPlainText()
    preview.set_figure_png(_png())
    assert preview.figure.pixmap().isNull()
