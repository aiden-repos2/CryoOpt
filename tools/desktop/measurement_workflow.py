"""Drive real measurement dialogs with bundled synthetic CSVs and isolated paths."""

import time
from math import isclose
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QMessageBox,
    QPlainTextEdit,
)

from cryoopt.application.diff_execution import DiffExecution
from cryoopt.application.export_manifest import verify_export_bundle
from cryoopt.contracts.run_v2 import AnalysisRunV2
from cryoopt.gui.analysis_actions import _DiffDialog
from cryoopt.gui.measurement_dialogs import EditPreview, FitDialog, WiringFiles
from cryoopt.io.run_json import load_analysis_run
from tools.desktop.smoke_workflow import SmokeWindow


def _require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


class _Exercise:
    def __init__(self, app: QApplication, output: Path):
        self.app, self.output = app, output
        self.window = SmokeWindow(output)
        self.samples = output / "CryoOpt CSV samples"
        self.dialog_timer = QTimer(self.window)
        self.dialog_timer.timeout.connect(self._answer)
        self.seen: list[str] = []
        self.results: dict[str, object] = {"qt_platform": app.platformName()}

    def _answer(self) -> None:
        dialog = self.app.activeModalWidget()
        if not isinstance(dialog, QDialog):
            return
        try:
            if isinstance(dialog, EditPreview):
                _require(dialog.ok.isEnabled(), "Cannot apply selected CSV.")
                self.seen.append(dialog.preview.summary)
                dialog.ok.click()
            elif isinstance(dialog, WiringFiles):
                for field, name in zip(
                    dialog.fields,
                    ("cables", "anchors", "geometry", "conductivity"),
                    strict=True,
                ):
                    field.setText(str(self.samples / f"wiring_{name}.csv"))
                dialog.ok.click()
            elif isinstance(dialog, FitDialog):
                if dialog.fit.accepted_family is None:
                    dialog.family.setCurrentText("mxc_affine")
                else:
                    dialog.power.setText("2")
                    dialog.conditions.setChecked(True)
                _require(dialog.ok.isEnabled(), "Fit action unavailable.")
                dialog.ok.click()
            elif isinstance(dialog, _DiffDialog):
                dialog.scenarios.selectAll()
                dialog.baseline.setCurrentText("baseline")
                dialog.accept()
            elif isinstance(dialog, QMessageBox):
                if any(b.text() == "Recover copy" for b in dialog.buttons()):
                    next(
                        b for b in dialog.buttons() if b.text() == "Recover copy"
                    ).click()
                elif dialog.text().startswith("Estimated temperature at "):
                    self.seen.append(dialog.text())
                    dialog.accept()
                else:
                    raise RuntimeError(dialog.text())
            else:
                raise RuntimeError(f"Unexpected dialog {dialog.windowTitle()}")
        except Exception as error:
            self.window.errors.append(str(error))
            dialog.reject()

    def _wait(self) -> None:
        deadline = time.monotonic() + 45
        while True:
            self.app.processEvents()
            if self.window.errors:
                raise RuntimeError(str(self.window.errors))
            if self.window.jobs.settled:
                return
            if time.monotonic() > deadline:
                raise TimeoutError("Desktop did not finish its operation.")
            time.sleep(0.01)

    def trigger(self, action: str, path: Path | None = None) -> None:
        _require(self.window.commands[action].isEnabled(), f"{action} disabled.")
        with (
            patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
            patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")),
            patch.object(QFileDialog, "getExistingDirectory", return_value=str(path)),
        ):
            self.window.commands[action].trigger()
            self._wait()

    def imported(self, action: str, file: str) -> None:
        before = self.window.session.data
        self.trigger(action, self.samples / file)
        after = self.window.session.data
        _require(before != after, f"{file} unchanged.")
        self.trigger("undo")
        _require(self.window.session.data == before, f"{file} undo failed.")
        self.trigger("redo")
        _require(self.window.session.data == after, f"{file} redo failed.")

    def diff(self) -> None:
        window = self.window
        self.trigger("wiring_example")
        window.scenario.setCurrentText("alternate-wiring")
        self.trigger("analyze")
        _require(window.results.reserve_button.isVisible(), "No reserve warning.")
        window.results.reserve_button.click()
        warning = window.findChild(QDialog, "cooling-reserve-details")
        if warning is None or not warning.isVisible():
            raise ValueError("Cannot open reserve warning.")
        details = warning.findChild(QPlainTextEdit, "cooling-reserve-breakdown")
        if details is None:
            raise ValueError("The reserve warning has no stage breakdown.")
        text = details.toPlainText()
        _require(
            "mxc — Required" in text and "Actual reserve 8%, target 25%" in text, text
        )
        warning.close()
        self.trigger("compare")
        result = window.session.result
        if not isinstance(result, DiffExecution):
            raise ValueError("No scenario diff.")
        margins = {
            run.input.scenario_id: next(
                s.reserve_fraction for s in run.stage_balances if s.stage_id == "mxc"
            )
            for run in result.runs
        }
        baseline, alternate = margins["baseline"], margins["alternate-wiring"]
        _require(
            baseline is not None
            and isclose(baseline, 0.48)
            and alternate is not None
            and isclose(alternate, 0.08),
            "Unexpected reserve values.",
        )
        folder = self.output / "diff"
        folder.mkdir()
        self.trigger("bundle", folder)
        _require(
            verify_export_bundle(folder).checksum == result.diff.checksum,
            "Scenario diff export differs.",
        )
        self.results["diff"] = {"reserve": margins, "warning": text}

    def fit(self, start: bool) -> None:
        window = self.window
        name = "measurement-first" if start else "model-first"
        if start:
            self.trigger("start_measurements", self.samples / "heater_mxc.csv")
            data = window.session.data
            path = self.output / "stage-only.cryodraft"
            self.trigger("draft", path)
            self.trigger("new")
            self.trigger("open", path)
            _require(window.session.data == data, "Lost draft readings.")
            self.imported("add_stages", "add_stages.csv")
            self.imported("wiring", "wiring_cables.csv")
            self.imported("loads", "heat_loads.csv")
        else:
            window.scenario.setCurrentText("baseline")
            self.imported("temperatures", "stage_temperatures.csv")
            self.imported("sweep", "heater_mxc.csv")
        _require(any("holdout RMSE" in s for s in self.seen), "No holdout scores.")
        before = window.session.draft["scenarios"]
        self.trigger("response")
        after = window.session.draft["scenarios"]
        _require(isinstance(after, list) and after[:-1] == before, "Original changed.")
        key = window.scenario.currentText()
        project = self.output / (name + ".json")
        self.trigger("save_as", project)
        self.trigger("open", project)
        window.scenario.setCurrentText(key)
        self.trigger("response")
        _require("0.014 K" in self.seen[-1], "Expected 14 mK at 2 uW.")
        self.trigger("analyze")
        runfile = self.output / (name + "-run.json")
        self.trigger("json", runfile)
        run = load_analysis_run(runfile.read_bytes())
        if not isinstance(run, AnalysisRunV2) or run != window.session.result:
            raise ValueError("Saved run differs.")
        fit = run.study_results.fit
        if fit is None:
            raise ValueError("Saved run has no fitted response.")
        _require(
            fit.accepted_family == "mxc_affine" and len(fit.candidates) == 1,
            "Saved run lost accepted family.",
        )
        score = fit.candidates[0].holdout_rmse_k
        _require(
            score is not None and isclose(score, 0.000158113883008419),
            "Unexpected held-out RMSE.",
        )
        self.results[name] = {
            "estimate": self.seen[-1],
            "holdout_rmse_k": score,
            "project": project.name,
            "run": runfile.name,
        }
        self.seen.clear()

    def run(self) -> dict[str, object]:
        self.window.show()
        self.dialog_timer.start(25)
        with (
            patch.object(self.window, "confirm_abandon", return_value=True),
            patch.object(
                QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes
            ),
        ):
            try:
                self.trigger("samples", self.output)
                self.diff()
                self.fit(False)
                self.fit(True)
                return self.results
            finally:
                self.dialog_timer.stop()
                self.window.recovery.timer.stop()
                self.window.close()
                deadline = time.monotonic() + 10
                while self.window.isVisible() and time.monotonic() < deadline:
                    self.app.processEvents()
                self.window.result_actions.documents.close()


def exercise(app: QApplication, output: Path) -> dict[str, object]:
    return _Exercise(app, output).run()
