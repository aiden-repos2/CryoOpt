"""Exercise the real frozen shell, offline chart and report dependencies."""

import argparse
import importlib.metadata as metadata
import json
import platform
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, QTimer
from PySide6.QtWidgets import QApplication
from tools.desktop.smoke_outputs import SmokeOutputs, create_outputs

from cryoopt.application.reference_projects import reference_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.main_window import MainWindow
from cryoopt.gui.project_storage import content_hash
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.io.project_json import read_project_bytes


class SmokeWindow(MainWindow):
    def __init__(self, output: Path) -> None:
        self.errors: list[str] = []
        super().__init__(output / "recovery")

    def show_error(self, message: str, details: str | None = None) -> None:
        self.errors.append(message + ("\n" + details if details else ""))


class SmokeWorkflow:
    def __init__(
        self, application: QApplication, output: Path, project: Path | None = None
    ) -> None:
        self.application, self.output = application, output
        self.project = (
            project.absolute() if project is not None else output / "project.json"
        )
        if project is None:
            self.data = reference_project_bytes()
            self.project.write_bytes(self.data)
        else:
            self.data = read_project_bytes(self.project)
        self.window = SmokeWindow(output)
        self.started = time.monotonic()
        self.phase = "open"
        self.chart_ready = False
        self.probe_pending = False
        self.outputs: SmokeOutputs | None = None
        self.report: dict[str, object] = {
            "status": "running",
            "frozen": bool(getattr(sys, "frozen", False)),
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "qt_platform": application.platformName(),
            "executable": sys.executable,
            "working_directory": str(Path.cwd()),
            "input_project_path": str(self.project),
            "input_project_hash": content_hash(self.data),
            "existing_project_supplied": project is not None,
            "packages": {
                name: metadata.version(name)
                for name in (
                    "cryoopt",
                    "PySide6",
                    "plotly",
                    "reportlab",
                    "numpy",
                    "scipy",
                    "matplotlib",
                )
            },
        }
        self.window.show()
        self.window.project_actions.open_path(str(self.project))
        self.timer = QTimer(self.window)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.advance)
        self.timer.start()

    def advance(self) -> None:
        try:
            self._advance()
        except Exception as exc:
            self.window.errors.append(f"{type(exc).__name__}: {exc}")
            self.phase = "failed"

    def _advance(self) -> None:
        if time.monotonic() - self.started > 120 and self.phase != "closing":
            self.window.errors.append("Desktop smoke timed out after 120 seconds")
            self.phase = "failed"
        if self.window.errors and self.phase != "closing":
            self.phase = "failed"
        if self.phase == "failed":
            self.window.jobs.cancel()
            if self.window.jobs.runner.pending_count == 0:
                self._close(False)
        elif self.phase == "open" and self.window.session.source_path == str(
            self.project
        ):
            if self.window.session.source_hash != content_hash(self.data):
                raise ValueError("opened project differs from the requested input")
            self.report["opened_project_path"] = self.window.session.source_path
            self.report["opened_project_hash"] = self.window.session.source_hash
            if not self.window.grab().save(str(self.output / "builder.png")):
                raise OSError("could not capture the builder")
            self.window.analysis.validate()
            self.phase = "validate"
        elif self.phase == "validate" and self.window.session.validation_current:
            validation = self.window.session.validation
            if validation is None or validation.status.value != "valid":
                raise ValueError("the packaged reference did not validate")
            self.window.analysis.analyze()
            self.phase = "analyze"
        elif self.phase == "analyze" and self.window.session.result_current:
            self.window.results.tabs.setCurrentWidget(self.window.results.plot)
            self.phase = "chart"
        elif self.phase == "chart" and self.window.jobs.runner.pending_count == 0:
            self._probe_chart()
            if self.chart_ready:
                self._start_outputs()
        elif self.phase == "outputs" and self.outputs is not None:
            self.window.report.set_document(
                self.outputs.document, self.outputs.document.semantic_hash
            )
            self.window.pages.setCurrentWidget(self.window.report)
            self.phase = "report"
        elif self.phase == "report" and self.window.jobs.runner.pending_count == 0:
            if not self.window.grab().save(str(self.output / "report-preview.png")):
                raise OSError("could not capture report preview")
            self._close(True)
        elif self.phase == "closing" and not self.window.isVisible():
            self.window.result_actions.documents.close()
            self.timer.stop()
            self.application.exit(0 if self.report["status"] == "passed" else 1)

    def _probe_chart(self) -> None:
        if self.probe_pending or self.chart_ready:
            return
        self.probe_pending = True

        def received(value: object) -> None:
            self.probe_pending = False
            self.chart_ready = value is True

        self.window.results.plot.page.runJavaScript(
            "typeof Plotly === 'object' && "
            "document.querySelectorAll('.js-plotly-plot').length > 0 && "
            "document.querySelector('.js-plotly-plot').data.length > 0 && "
            "document.querySelectorAll('#source-table tbody tr').length > 0",
            received,
        )

    def _start_outputs(self) -> None:
        run = self.window.session.result
        if not isinstance(run, AnalysisRun):
            raise ValueError("desktop did not return an AnalysisRun")
        if not self.window.results.plot.isVisible():
            raise ValueError("the interactive chart must be visible before capture")
        if not self.window.grab().save(str(self.output / "interactive-chart.png")):
            raise OSError("could not capture chart")
        self.phase = "outputs"
        self.window.jobs.start(
            "report",
            lambda _: create_outputs(
                run, self.data, self.output, source_path=self.project
            ),
            self._outputs_ready,
        )

    def _outputs_ready(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, SmokeOutputs):
            raise TypeError("unexpected output from the desktop check")
        self.outputs = outcome

    def _close(self, passed: bool) -> None:
        try:
            unchanged = read_project_bytes(self.project) == self.data
        except (OSError, ValueError) as exc:
            unchanged = False
            self.window.errors.append(f"Could not recheck source project: {exc}")
        self.report["source_project_unchanged"] = unchanged
        if not unchanged:
            self.window.errors.append("Source project changed during the smoke test")
            passed = False
        self.report.update(
            {
                "status": "passed" if passed else "failed",
                "errors": self.window.errors,
                "offline_plotly_rendered": self.chart_ready,
                "elapsed_seconds": time.monotonic() - self.started,
            }
        )
        if self.outputs is not None:
            self.report.update(
                {
                    "result_fingerprint": self.outputs.result_fingerprint,
                    "pdf_hash": self.outputs.pdf_hash,
                    "report_sections": self.outputs.section_count,
                    "run_roundtrip": True,
                    "recovery_roundtrip": True,
                }
            )
        self.phase = "closing"
        self.window.recovery.timer.stop()
        self.window.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--project", type=Path, help="Reopen this existing project unchanged"
    )
    arguments = parser.parse_args(argv)
    output = arguments.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    application = QApplication([])
    application.setQuitOnLastWindowClosed(False)
    application.setApplicationName("CryoOpt bundle verification")
    workflow = SmokeWorkflow(application, output, arguments.project)
    status = application.exec()
    with (output / "smoke.json").open("x", encoding="utf-8") as stream:
        json.dump(workflow.report, stream, indent=2)
        stream.write("\n")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
