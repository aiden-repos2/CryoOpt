from pathlib import Path
from threading import Event

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox
from pytestqt.qtbot import QtBot
from tests.gui.test_main_window import window as window

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_session import ProjectSession
from cryoopt.io.project_json import load_project_json
from cryoopt.reporting import ReportDocument, compose_report


def show_report(window: MainWindow, data: bytes) -> ReportDocument:
    window.bind_session(ProjectSession(load_project_json(data)))
    run = analyze_project_bytes(data)
    assert isinstance(run, AnalysisRun)
    window.session.finish(window.session.request("analyze"), run)
    document = compose_report(run)
    window.report_generation = window.session.generation
    window.report.set_document(document, document.semantic_hash)
    return document


def test_report_selection_renders_real_png_in_worker(
    window: MainWindow, qtbot: QtBot, reference_bytes: bytes
) -> None:
    document = show_report(window, reference_bytes)
    index = next(i for i, section in enumerate(document.sections) if section.figures)
    window.report.sections.setCurrentIndex(index)
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    image = window.report.figure.pixmap()
    assert not image.isNull() and image.width() > 0
    figure = window.report.selected_figure
    assert figure is document.sections[index].figures[0]
    assert window.report.figure_table.source_model.rowCount() == len(figure.view.rows)


def test_changed_selection_cannot_receive_previous_figure(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started, release = Event(), Event()
    received: list[bytes] = []

    def delayed(*args: object, **kwargs: object) -> bytes:
        started.set()
        assert release.wait(10)
        return b"old figure"

    monkeypatch.setattr("cryoopt.gui.result_actions.render_view_png", delayed)
    monkeypatch.setattr(window.report, "set_figure_png", received.append)
    document = show_report(window, reference_bytes)
    index = next(i for i, section in enumerate(document.sections) if section.figures)
    window.report.sections.setCurrentIndex(index)
    qtbot.waitUntil(started.is_set)
    try:
        empty = next(
            i for i, section in enumerate(document.sections) if not section.figures
        )
        window.report.sections.setCurrentIndex(empty)
        assert window.report.selected_figure is None
    finally:
        release.set()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert received == []


def test_pdf_cannot_replace_open_project(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    show_report(window, reference_bytes)
    path = tmp_path / "project.pdf"
    path.write_bytes(reference_bytes)
    window.session.source_path = str(path)
    errors: list[str] = []
    monkeypatch.setattr(
        window, "show_error", lambda message, details=None: errors.append(message)
    )
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), ""))
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes
    )
    window.result_actions.export_pdf()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert len(errors) == 1 and "opened project" in errors[0]
    assert path.read_bytes() == reference_bytes


def test_pdf_dialog_cannot_export_replaced_session_report(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    show_report(window, reference_bytes)
    path = tmp_path / "report.pdf"

    def select(*args: object, **kwargs: object) -> tuple[str, str]:
        window.bind_session(ProjectSession({"schema_version": 1}))
        return str(path), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", select)
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes
    )
    window.result_actions.export_pdf()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0)
    assert not path.exists()
    assert "report changed" in window.statusBar().currentMessage()


def test_display_unit_change_keeps_result_identity_and_sets_report_policy(
    window: MainWindow,
    qtbot: QtBot,
    reference_bytes: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window.bind_session(ProjectSession(load_project_json(reference_bytes)))
    window.analysis.analyze()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    outcome = window.session.result
    generation = window.session.generation
    index = next(
        i for i, view in enumerate(window.results.views) if view.kind == "cooling_curve"
    )
    window.results.selector.setCurrentIndex(index)
    original = window.results.selected_view
    assert original is not None
    window.results.temperature.setCurrentText("mK")
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    shown = window.results.selected_view
    assert shown is not None and shown.view_id == original.view_id
    assert shown.rows[0].cells[1].display_unit == "mK"
    assert window.session.result is outcome
    assert window.session.generation == generation
    assert window.session.result_current and not window.session.dirty
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No
    )
    window.result_actions.compose_report()
    qtbot.waitUntil(lambda: window.jobs.runner.pending_count == 0, timeout=20000)
    assert window.report.document is not None
    assert window.report.document.policy.temperature_unit == "mK"
