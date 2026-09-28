"""Desktop composition root; scientific and file operations stay in the worker lane."""

from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.analysis_actions import AnalysisActions, scenario_ids
from cryoopt.gui.diagnostics_view import DiagnosticsDock, DiagnosticsView
from cryoopt.gui.export_actions import ExportActions
from cryoopt.gui.job_controller import JobController
from cryoopt.gui.optimization_actions import OptimizeActions
from cryoopt.gui.project_actions import ProjectActions
from cryoopt.gui.project_session import ProjectSession
from cryoopt.gui.recovery_actions import RecoveryActions
from cryoopt.gui.report_preview import ReportPreview
from cryoopt.gui.result_actions import ResultActions
from cryoopt.gui.results_view import ResultsView
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.gui.session_status import SessionStatusBar, StatusText
from cryoopt.gui.system_builder import SystemBuilder
from cryoopt.gui.theme import readable_selection
from cryoopt.gui.window_lifecycle import WindowLifecycle
from cryoopt.gui.window_menus import install_menus
from cryoopt.io.project_json import load_project_json
from cryoopt.json_types import JsonValue


class MainWindow(QMainWindow):
    def __init__(self, recovery_directory: Path) -> None:
        super().__init__()
        self.setPalette(readable_selection(self.palette()))
        self.resize(1280, 900)
        self.setMinimumSize(800, 600)
        self.session = ProjectSession({"schema_version": 1})
        self.result_summary = "No result."
        self.report_generation: int | None = None
        self._write_locked = False
        self.lifecycle = WindowLifecycle(self)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        notice = QLabel(
            "CryoOpt - experimental conceptual design. "
            "Estimates are not certified refrigerator performance."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)
        selection = QHBoxLayout()
        self.state_label = QLabel()
        self.state_label.setAccessibleName("Project session state")
        selection.addWidget(self.state_label, 1)
        label = QLabel("Scenario:")
        self.scenario = QComboBox()
        self.scenario.setAccessibleName("Scenario to analyze")
        label.setBuddy(self.scenario)
        selection.addWidget(label)
        selection.addWidget(self.scenario, 1)
        layout.addLayout(selection)
        self.pages = QTabWidget()
        self.builder = SystemBuilder()
        self.results = ResultsView()
        self.report = ReportPreview()
        self.pages.addTab(self.builder, "&System Builder")
        self.pages.addTab(self.results, "&Results")
        self.pages.addTab(self.report, "Report &Preview")
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(panel)
        self.diagnostics = DiagnosticsView()
        dock = DiagnosticsDock(self.diagnostics, self)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        self.setStatusBar(SessionStatusBar(self))
        self.recovery_status = StatusText("Recovery status", "No recovery copy needed")
        self.recovery_status.setMaximumWidth(240)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(140)
        self.progress.setAccessibleName("Background operation in progress")
        self.progress.hide()
        self.statusBar().addPermanentWidget(self.recovery_status)
        self.statusBar().addPermanentWidget(self.progress)
        self.jobs = JobController(self)
        self.recovery = RecoveryActions(self, recovery_directory)
        self.project_actions = ProjectActions(self)
        self.analysis = AnalysisActions(self)
        self.optimization = OptimizeActions(self)
        self.result_actions = ResultActions(self)
        self.exports = ExportActions(self)
        self.commands = install_menus(self)
        self.menuBar().addMenu("&View").addAction(dock.toggleViewAction())
        self.builder.draft_changed.connect(self._edited)
        self.diagnostics.focus_requested.connect(self._focus_diagnostic)
        self.results.view_requested.connect(self.result_actions.render_view)
        self.results.temperature_requested.connect(
            self.result_actions.change_temperature
        )
        self.report.figure_requested.connect(self.result_actions.render_report_figure)
        self.results.plot.disposed.connect(self.lifecycle.browser_closed)
        self.bind_session(self.session)

    def bind_session(self, session: ProjectSession) -> None:
        self.jobs.cancel()
        self.recovery.reset_session()
        self.session = session
        self.builder.set_draft(session.draft)
        self.results.set_views(())
        self.report.clear()
        self.report_generation = None
        self.result_summary = "No result."
        self.diagnostics.set_diagnostics(())
        self.pages.setCurrentWidget(self.builder)
        self._refresh_scenarios()
        self.refresh_state()
        if session.dirty:
            self.recovery.schedule()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            palette = readable_selection(self.palette())
            if palette != self.palette():
                self.setPalette(palette)

    def _edited(self, draft: dict[str, JsonValue]) -> None:
        try:
            changed = self.session.edit(draft)
        except ValueError as exc:
            self.show_error(str(exc))
            self.builder.set_draft(self.session.draft)
            return
        if changed:
            self._changed()

    def undo(self) -> None:
        if self.session.undo():
            self.builder.set_draft(self.session.draft)
            self._changed()

    def redo(self) -> None:
        if self.session.redo():
            self.builder.set_draft(self.session.draft)
            self._changed()

    def _changed(self) -> None:
        self.report.clear()
        self.report_generation = None
        self._refresh_scenarios()
        self.refresh_state()
        self.recovery_status.setText("Recovery copy pending")
        self.recovery.schedule()

    def _refresh_scenarios(self) -> None:
        previous = self.scenario.currentText()
        self.scenario.clear()
        self.scenario.addItems(scenario_ids(self.session.draft))
        if previous:
            self.scenario.setCurrentText(previous)

    def refresh_state(self) -> None:
        state = "Edited / needs validation" if self.session.dirty else "Unchanged"
        if self.session.validation_current and self.session.validation is not None:
            state += f" | validation: {self.session.validation.status.value}"
        current = self.session.result_current
        if self.session.result is not None:
            state += " | result current" if current else " | result STALE"
        self.state_label.setText(state)
        self.setWindowTitle(
            f"CryoOpt - {self.session.source_path or 'Untitled'}"
            f"{' *' if self.session.dirty else ''}"
        )
        self.results.status.setText(
            ("CURRENT\n" if current else "STALE / no current result\n")
            + self.result_summary
        )
        for key, action in self.commands.items():
            action.setEnabled(
                not self._write_locked or key in {"close", "third_party_notices"}
            )
        version = self.session.draft.get("schema_version")
        self.commands["convert_v2"].setEnabled(
            type(version) is int and version == 1 and not self._write_locked
        )
        self.commands["undo"].setEnabled(
            self.session.can_undo and not self._write_locked
        )
        self.commands["redo"].setEnabled(
            self.session.can_redo and not self._write_locked
        )
        self.commands["cancel"].setEnabled(
            self.session.active_request is not None and not self._write_locked
        )
        reportable = current and isinstance(
            self.session.result, (AnalysisRun, DiffExecution, OptimizationStudy)
        )
        self.commands["report"].setEnabled(reportable and not self._write_locked)
        ordinary = current and isinstance(
            self.session.result, (AnalysisRun, DiffExecution)
        )
        for key in ("json", "bundle"):
            self.commands[key].setEnabled(ordinary and not self._write_locked)
        self.commands["chart"].setEnabled(reportable and not self._write_locked)
        self.commands["save_study"].setEnabled(
            current
            and isinstance(self.session.result, OptimizationStudy)
            and self.session.result.result.completion_status == "complete"
            and not self._write_locked
        )
        saved_v2 = (
            type(version) is int
            and version == 2
            and not self.session.dirty
            and self.session.source_path is not None
        )
        self.commands["optimize"].setEnabled(saved_v2 and not self._write_locked)
        self.commands["open_study"].setEnabled(not self._write_locked)
        self.commands["export_study"].setEnabled(
            current
            and isinstance(self.session.result, OptimizationStudy)
            and not self._write_locked
        )
        self.commands["pdf"].setEnabled(
            self.report.document is not None
            and self.report_generation == self.session.generation
            and not self._write_locked
        )

    def lock_editing(self, locked: bool) -> None:
        self._write_locked = locked
        self.builder.setEnabled(not locked)
        self.scenario.setEnabled(not locked)
        self.refresh_state()

    @property
    def write_locked(self) -> bool:
        return self._write_locked

    def show_busy(self, busy: bool) -> None:
        self.progress.setVisible(busy)

    def abort_close(self) -> None:
        self.lifecycle.abort_close()

    def show_message(self, message: str) -> None:
        self.statusBar().showMessage(message)

    def show_error(self, message: str, details: str | None = None) -> None:
        self.show_message(message)
        dialog = QMessageBox(QMessageBox.Icon.Warning, "CryoOpt", message, parent=self)
        if details:
            dialog.setDetailedText(details)
        dialog.exec()

    def confirm_abandon(self) -> bool:
        return self.lifecycle.confirm_abandon()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.lifecycle.close_event(event)

    def work_finished(self) -> None:
        self.lifecycle.work_finished()

    def _focus_diagnostic(self, path: str) -> None:
        self.pages.setCurrentWidget(self.builder)
        if not self.builder.focus_path(path):
            self.show_message(
                "Showing the nearest input; the exact diagnostic field is unavailable."
            )

    def open_example(self) -> None:
        session, generation = self.session, self.session.generation
        if not self.confirm_abandon() or not self.project_actions._unchanged(
            session, generation
        ):
            return
        from cryoopt.application.reference_projects import reference_project_bytes

        self.jobs.start(
            "open", lambda _: reference_project_bytes(), self._example_loaded
        )

    def _example_loaded(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, bytes):
            raise TypeError("Expected a packaged example.")
        session = ProjectSession(load_project_json(outcome))
        session.mark_recovered(None, None)
        self.bind_session(session)
        self.show_message(
            "Synthetic analytical example loaded; not a manufacturer refrigerator."
        )
