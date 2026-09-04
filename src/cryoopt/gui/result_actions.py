"""Current-result chart rendering and report composition/export workflows."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog, QMessageBox

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.optimization_workflow import OptimizationStudy
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.output_destination import protect_project_output
from cryoopt.gui.plot_documents import PlotDocuments
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.visualization.temperature_display import temperature_display
from cryoopt.visualization.view_renderer import render_view_png
from cryoopt.visualization.view_types import ViewSpec

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow
    from cryoopt.reporting.document import ReportDocument, ReportFigure


@dataclass(frozen=True, slots=True)
class ReportPreviewResult:
    document: "ReportDocument"
    semantic_hash: str


class ResultActions:
    def __init__(self, window: "MainWindow") -> None:
        self.window = window
        self.documents = PlotDocuments()

    def change_temperature(self, views: tuple[ViewSpec, ...], unit: str) -> None:
        def rendered(request: SessionRequest, outcome: object) -> None:
            if (
                self.window.results.views is views
                and self.window.results.temperature.currentText() == unit
            ):
                if not isinstance(outcome, tuple) or not all(
                    isinstance(view, ViewSpec) for view in outcome
                ):
                    raise TypeError("Expected display-only views.")
                self.window.results.set_views(outcome, display_ready=True)

        self.window.jobs.render(
            "display_units",
            lambda _: tuple(temperature_display(view, unit) for view in views),
            rendered,
        )

    def render_view(self, view: ViewSpec, metric_id: str | None = None) -> None:
        documents = self.documents

        def rendered(request: SessionRequest, outcome: object) -> None:
            if (
                self.window.results.selected_view is view
                and self.window.results.metrics.currentData() == metric_id
            ):
                if not isinstance(outcome, str):
                    raise TypeError("Expected an owned chart path.")
                self.window.results.plot.load_owned_document(outcome)

        self.window.jobs.render(
            "chart",
            lambda _: documents.render(view, metric_id=metric_id),
            rendered,
        )

    def render_report_figure(self, figure: "ReportFigure") -> None:
        window = self.window
        document = window.report.document
        if (
            document is None
            or window.report_generation != window.session.generation
            or window.report.selected_figure is not figure
        ):
            return

        def rendered(request: SessionRequest, outcome: object) -> None:
            if (
                window.report.document is document
                and window.report.selected_figure is figure
                and window.report_generation == request.generation
            ):
                if not isinstance(outcome, bytes):
                    raise TypeError("Expected a rendered report PNG.")
                window.report.set_figure_png(outcome)

        window.jobs.render(
            "report_figure",
            lambda _: render_view_png(figure.view, metric_id=figure.metric_id),
            rendered,
        )

    def compose_report(self) -> None:
        outcome = self.window.session.result
        session = self.window.session
        generation = session.generation
        if not self.window.session.result_current or not isinstance(
            outcome, (AnalysisRun, DiffExecution, OptimizationStudy)
        ):
            self.window.show_error(
                "Run an analysis, compare scenarios or optimize a design first."
            )
            return
        choice = QMessageBox.question(
            self.window,
            "Report disclosure",
            "Include researcher-authored free text? It may contain private details. "
            "Choose No to omit it. "
            "Local paths and raw catalog payloads remain excluded.",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.No,
        )
        if choice == QMessageBox.StandardButton.Cancel:
            return
        if (
            self.window.session is not session
            or session.generation != generation
            or session.result is not outcome
        ):
            self.window.show_message("The current result changed; compose again.")
            return
        include_text = choice == QMessageBox.StandardButton.Yes
        temperature_unit = self.window.results.temperature.currentText()
        self.window.jobs.start(
            "report",
            lambda _: _compose(outcome, include_text, temperature_unit),
            self._report_ready,
        )

    def export_pdf(self) -> None:
        document = self.window.report.document
        session = self.window.session
        generation = session.generation
        if (
            document is None
            or self.window.report_generation != self.window.session.generation
        ):
            self.window.show_error("Compose a current report before exporting.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self.window,
            "Export report PDF",
            "cryoopt-report.pdf",
            "PDF report (*.pdf)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not path:
            return
        choice = QMessageBox.question(
            self.window,
            "Export PDF",
            f"Export to {path} and replace this file if it exists?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if choice != QMessageBox.StandardButton.Yes:
            return
        if (
            self.window.session is not session
            or session.generation != generation
            or self.window.report.document is not document
            or self.window.report_generation != generation
        ):
            self.window.show_message("The report changed; select export again.")
            return

        def export(request: SessionRequest) -> str:
            from cryoopt.application.report_export import export_report_pdf

            destination = protect_project_output(path, request.source_path)
            export_report_pdf(document, destination, overwrite=True)
            return path

        self.window.jobs.start("report", export, self._exported, mutating=True)

    def _report_ready(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, ReportPreviewResult):
            raise TypeError("Expected a composed report.")
        self.window.report_generation = request.generation
        self.window.report.set_document(outcome.document, outcome.semantic_hash)
        self.window.pages.setCurrentWidget(self.window.report)
        self.window.show_message(
            "Report composed from immutable results; review before exporting."
        )

    def _exported(self, request: SessionRequest, outcome: object) -> None:
        self.window.show_message(f"Report exported: {outcome}")


def _compose(
    outcome: AnalysisRun | DiffExecution | OptimizationStudy,
    include_text: bool,
    temperature_unit: str = "K",
) -> ReportPreviewResult:
    from cryoopt.reporting.compose import compose_diff_report, compose_report
    from cryoopt.reporting.document import ReportPolicy
    from cryoopt.reporting.optimization_report import compose_optimization_report

    policy = ReportPolicy(
        include_authored_text=include_text, temperature_unit=temperature_unit
    )
    if isinstance(outcome, OptimizationStudy):
        document = compose_optimization_report(
            outcome.problem, outcome.result, outcome.runs, policy=policy
        )
    elif isinstance(outcome, AnalysisRun):
        document = compose_report(outcome, policy=policy)
    else:
        document = compose_diff_report(outcome.diff, runs=outcome.runs, policy=policy)
    return ReportPreviewResult(document, document.semantic_hash)
