"""Explicit export commands for current immutable results and selected charts."""

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.export_result import export_result_bytes
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.diff import ScenarioDiff
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.output_destination import protect_project_output
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.gui.view_export import export_view
from cryoopt.io.diff_json import (
    scenario_diff_json,
    write_scenario_diff,
)
from cryoopt.io.run_json import analysis_run_json, write_analysis_run

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow


class ExportActions:
    def __init__(self, window: "MainWindow") -> None:
        self.window = window

    def _current(self) -> AnalysisRun | ScenarioDiff | None:
        result = self.window.session.result
        if self.window.session.result_current:
            if isinstance(result, AnalysisRun):
                return result
            if isinstance(result, DiffExecution):
                return result.diff
        self.window.show_error("Analyze the current draft before exporting results.")
        return None

    def result_json(self) -> None:
        document = self._current()
        if document is None:
            return
        state = self._state()
        path = self._file(
            "Export sealed result JSON", "analysis-result.json", "JSON (*.json)"
        )
        if path is None or not self._ready(state):
            return

        def write(request: SessionRequest) -> str:
            destination = protect_project_output(path, request.source_path)
            if isinstance(document, AnalysisRun):
                write_analysis_run(destination, document)
            else:
                write_scenario_diff(destination, document)
            return path

        self.window.jobs.start("save", write, self._exported, mutating=True)

    def bundle(self) -> None:
        document = self._current()
        if document is None:
            return
        state = self._state()
        directory = QFileDialog.getExistingDirectory(
            self.window,
            "Choose an empty export folder (you can create one here)",
            "",
        )
        if not directory:
            return
        formats: tuple[str, ...] = ()
        if isinstance(document, AnalysisRun):
            choice, accepted = QInputDialog.getItem(
                self.window,
                "Bundle contents",
                "Export:",
                ("CSV tables", "CSV tables and PNG/SVG figures"),
                0,
                False,
            )
            if not accepted:
                return
            if choice != "CSV tables":
                formats = ("png", "svg")
        if not self._ready(state):
            return

        def export(_: SessionRequest) -> str:
            data = (
                analysis_run_json(document)
                if isinstance(document, AnalysisRun)
                else scenario_diff_json(document)
            )
            export_result_bytes(data, directory, figure_formats=formats)
            return directory

        self.window.jobs.start("save", export, self._exported, mutating=True)

    def selected_chart(self) -> None:
        result = self.window.session.result
        if not self.window.session.result_current or not isinstance(
            result, (AnalysisRun, DiffExecution, OptimizationStudy)
        ):
            self.window.show_error("Select a current result before exporting a chart.")
            return
        state = self._state()
        view = self.window.results.selected_view
        if view is None:
            self.window.show_error("Select a result view first.")
            return
        path = self._file(
            "Export selected chart",
            "cryoopt-chart.png",
            "PNG (*.png);;Vector SVG (*.svg);;Offline interactive HTML (*.html)",
        )
        if path is None or not self._ready(state):
            return
        metric: str | None = self.window.results.metrics.currentData()

        def export(request: SessionRequest) -> str:
            destination = protect_project_output(path, request.source_path)
            return export_view(view, destination, metric_id=metric, overwrite=True)

        self.window.jobs.start(
            "save",
            export,
            self._exported,
            mutating=True,
        )

    def optimization_bundle(self) -> None:
        study = self.window.session.result
        if not self.window.session.result_current or not isinstance(
            study, OptimizationStudy
        ):
            self.window.show_error("Run or open a current optimization study first.")
            return
        state = self._state()
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            "Export optimization into a new folder",
            "cryoopt-optimization-export",
            "Export folder (*)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        choice, accepted = QInputDialog.getItem(
            self.window,
            "Optimization export",
            "Include:",
            ("Tables and report", "Tables, report, and PDF"),
            0,
            False,
        )
        if not accepted or not self._ready(state):
            return
        try:
            destination = protect_project_output(path, self.window.session.source_path)
        except ValueError as exc:
            self.window.show_error(str(exc))
            return

        def export(_: SessionRequest) -> str:
            from cryoopt.application.optimization_export import (
                export_optimization_study,
            )

            export_optimization_study(
                study,
                destination,
                include_pdf=choice == "Tables, report, and PDF",
            )
            return str(destination)

        self.window.jobs.start("save", export, self._exported, mutating=True)

    def _state(self) -> tuple[str, int, object]:
        session = self.window.session
        return session.session_id, session.generation, session.result

    def _ready(self, state: tuple[str, int, object]) -> bool:
        session = self.window.session
        if (
            session.session_id == state[0]
            and session.generation == state[1]
            and session.result is state[2]
            and session.result_current
        ):
            return True
        self.window.show_error(
            "The project or result changed while choosing an export destination. "
            "Choose Export again."
        )
        return False

    def _file(self, title: str, name: str, filter: str) -> str | None:
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            title,
            name,
            filter,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return None
        choice = QMessageBox.question(
            self.window,
            title,
            f"Export to {path} and replace this file if it exists?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return path if choice == QMessageBox.StandardButton.Yes else None

    def _exported(self, request: SessionRequest, outcome: object) -> None:
        self.window.show_message(f"Export complete: {outcome}")
