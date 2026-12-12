"""Import into a detached draft on the worker, then confirm a single history edit."""

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from cryoopt.application.heat_csv import preview_heat_loads
from cryoopt.application.heater_sweep import (
    SweepPreview,
    accept_fit,
    inspect_sweep,
    predict_temperature,
    preview_sweep,
)
from cryoopt.application.load_baseline import BaselineQuestion, baseline_questions
from cryoopt.application.measurement_samples import save_measurement_samples
from cryoopt.application.temperature_csv import preview_temperatures
from cryoopt.application.wiring_csv import preview_wiring_csv
from cryoopt.gui.measurement_dialogs import EditPreview, FitDialog, WiringFiles
from cryoopt.gui.project_session import ProjectSession, draft_bytes
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.io.measurement_csv import ImportPreview
from cryoopt.io.project_json import load_project_json
from cryoopt.units import to_si

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow


@dataclass(frozen=True, slots=True)
class _Proposal:
    preview: ImportPreview
    questions: tuple[BaselineQuestion, ...] = ()
    start: bool = False


def _heater(path: Path, request: SessionRequest, key: str, start: bool) -> _Proposal:
    sweep = (
        preview_sweep(path)
        if start
        else preview_sweep(
            path, load_project_json(request.data), key, project_path=request.source_path
        )
    )
    action = (
        "Create a version 2 draft"
        if start
        else (
            f"Create a working copy of {key}"
            if key != sweep.scenario_id
            else f"Update {key}"
        )
    )
    text = (
        f"{action} with dataset {sweep.dataset.dataset_id} and its response study. "
        "Review the fit or apply it to a copy under Measurements.\n\n" + sweep.summary
    )
    return _Proposal(ImportPreview(sweep.draft, sweep.scenario_id, text), start=start)


def _load_preview(
    request: SessionRequest, preview: ImportPreview, before: dict[str, Any] | None
) -> _Proposal:
    draft_bytes(preview.draft)
    return _Proposal(
        preview, baseline_questions(preview, request.source_path, before=before)
    )


class MeasurementActions:
    def __init__(self, window: "MainWindow") -> None:
        self.window = window

    def import_table(self, kind: str) -> None:
        window = self.window
        key = window.scenario.currentText()
        session, generation = window.session, window.session.generation
        labels = {
            "temperatures": "Update stage temperatures",
            "add": "Add stages",
            "loads": "Add heat loads",
            "sweep": "Attach heater sweep",
            "start": "Start from measurements with a heater sweep",
        }
        filename, _ = QFileDialog.getOpenFileName(
            window, labels[kind], "", "CSV (*.csv)"
        )
        if not filename or not window.project_actions._unchanged(session, generation):
            return
        path = Path(filename)

        def prepare(request: SessionRequest) -> _Proposal:
            if kind in {"start", "sweep"}:
                return _heater(path, request, key, kind == "start")
            draft = load_project_json(request.data)
            if kind == "loads":
                return _load_preview(
                    request, preview_heat_loads(draft, key, path), draft
                )
            preview = preview_temperatures(
                draft, key, path, add=kind == "add", project_path=request.source_path
            )
            draft_bytes(preview.draft)
            return _Proposal(preview)

        window.jobs.start("open", prepare, self._review)

    def wiring(self) -> None:
        window = self.window
        key = window.scenario.currentText()
        session, generation = window.session, window.session.generation
        dialog = WiringFiles(window, key)
        if (
            dialog.exec() != QDialog.DialogCode.Accepted
            or not window.project_actions._unchanged(session, generation)
        ):
            return
        paths = dialog.paths()

        def prepare(request: SessionRequest) -> _Proposal:
            draft = load_project_json(request.data)
            preview = preview_wiring_csv(
                draft, key, *paths, project_path=request.source_path
            )
            return _load_preview(request, preview, draft)

        window.jobs.start("open", prepare, self._review)

    def baseline(self) -> None:
        key = self.window.scenario.currentText()

        def prepare(request: SessionRequest) -> _Proposal:
            preview = ImportPreview(
                load_project_json(request.data),
                key,
                "Classify unassigned loads at stages with incremental cooling curves.",
            )
            return _load_preview(request, preview, None)

        self.window.jobs.start("open", prepare, self._review)

    def _review(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, _Proposal):
            raise TypeError("Expected a measurement preview.")
        if not outcome.questions and draft_bytes(outcome.preview.draft) == request.data:
            self.window.show_message("No changes needed for the selected scenario.")
            return
        dialog = EditPreview(
            self.window, outcome.preview, outcome.questions, start=outcome.start
        )
        if (
            dialog.exec() != QDialog.DialogCode.Accepted
            or not self.window.session.accepts(request)
        ):
            return
        preview = dialog.proposal()
        if outcome.start:
            if not self.window.confirm_abandon() or not self.window.session.accepts(
                request
            ):
                return
            self.window.bind_session(ProjectSession({"schema_version": 2}))
        self._apply(preview.draft, preview.scenario_id)
        if outcome.start:
            self.window.show_message(
                "Stage fit ready. Save a local draft or add the remaining inputs."
            )

    def _apply(self, draft: dict[str, Any], key: str) -> None:
        window = self.window
        try:
            changed = window.session.edit(draft)
        except ValueError as exc:
            window.show_error(str(exc))
            return
        if changed:
            window.builder.set_draft(window.session.draft)
            window._changed()
            window.scenario.setCurrentText(key)
            window.pages.setCurrentWidget(window.builder)
            window.show_message(
                f"Updated {key}. Validate before analysis. Edit → Undo to reverse."
            )

    def response(self) -> None:
        key = self.window.scenario.currentText()
        self.window.jobs.start(
            "open",
            lambda req: inspect_sweep(
                load_project_json(req.data), key, project_path=req.source_path
            ),
            self._response,
        )

    def _response(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, SweepPreview):
            raise TypeError("Expected a fitted response.")
        dialog = FitDialog(self.window, outcome)
        if (
            dialog.exec() != QDialog.DialogCode.Accepted
            or not self.window.session.accepts(request)
        ):
            return
        draft, key = outcome.draft, outcome.scenario_id
        if outcome.accepted_family is None:
            family = dialog.family.currentText()
            self.window.jobs.start(
                "open", lambda _: accept_fit(draft, key, family), self._accepted
            )
            return
        power, q4 = dialog.power.text(), dialog.q4.text()

        def estimate(_: SessionRequest) -> str:
            try:
                first = float(power)
                second = float(q4) if outcome.is_plate else None
            except ValueError as exc:
                raise ValueError("Enter a numeric load for each field.") from exc
            if not outcome.is_plate:
                first = to_si(first, "uW", "W")
            value = predict_temperature(draft, key, first, second)
            load = f"{first:g} W" if second is None else f"{first:g} W and {second:g} W"
            return (
                f"Estimated temperature at {load}\n"
                f"{value:.9g} K ({value * 1000:.9g} mK)\n\n"
                f"{outcome.accepted_family} on {key}\n{outcome.applicability}\n\n"
                "This estimate leaves the heat budget and cooling curves unchanged."
            )

        self.window.jobs.start("open", estimate, self._estimated)

    def _accepted(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, dict):
            raise TypeError("Expected a calibrated copy.")
        self._apply(outcome, outcome["scenarios"][-1]["scenario_id"])
        self.window.show_message(
            "Fit applied to copy. Measurements → Review fit or estimate temperature."
        )

    def _estimated(self, request: SessionRequest, outcome: object) -> None:
        message = QMessageBox(self.window)
        message.setWindowTitle("Estimated stage temperature")
        message.setTextFormat(Qt.TextFormat.PlainText)
        message.setText(str(outcome))
        message.exec()

    def samples(self) -> None:
        parent = QFileDialog.getExistingDirectory(
            self.window, "Create a CryoOpt CSV samples folder in…"
        )
        if parent:
            self.window.jobs.start(
                "save",
                lambda _: save_measurement_samples(Path(parent)),
                lambda _, path: self.window.show_message(
                    f"Saved sample CSVs in {path}"
                ),
                mutating=True,
            )
