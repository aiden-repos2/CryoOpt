"""Explicit scenario selection and background validation/analysis workflows."""

from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
)

from cryoopt.contracts.validation import ValidationReport
from cryoopt.gui.presented_result import PresentedResult, present_result
from cryoopt.gui.session_requests import SessionRequest
from cryoopt.gui.task_operations import analyze_draft, compare_draft, validate_draft
from cryoopt.json_types import JsonValue

if TYPE_CHECKING:
    from cryoopt.gui.main_window import MainWindow


def scenario_ids(draft: dict[str, JsonValue]) -> tuple[str, ...]:
    scenarios = draft.get("scenarios")
    if not isinstance(scenarios, list):
        return ()
    found: list[str] = []
    for item in scenarios:
        if isinstance(item, dict):
            identifier = item.get("scenario_id")
            if isinstance(identifier, str):
                found.append(identifier)
    return tuple(found)


class AnalysisActions:
    def __init__(self, window: "MainWindow") -> None:
        self.window = window

    def validate(self) -> None:
        self.window.jobs.start("validate", validate_draft, self._validated)

    def analyze(self) -> None:
        ids = scenario_ids(self.window.session.draft)
        selected = self.window.scenario.currentText() if ids else None
        self.window.jobs.start(
            "analyze",
            lambda request: present_result(analyze_draft(request, selected)),
            self._analyzed,
        )

    def compare(self) -> None:
        session = self.window.session
        generation = session.generation
        ids = scenario_ids(self.window.session.draft)
        if len(ids) < 2 or len(set(ids)) != len(ids):
            self.window.show_error("Choose at least two different scenarios.")
            return
        selection = _DiffDialog(ids, self.window)
        if selection.exec() != QDialog.DialogCode.Accepted:
            return
        if self.window.session is not session or session.generation != generation:
            self.window.show_message(
                "The project changed while the dialog was open; choose scenarios again."
            )
            return
        selected = tuple(item.text() for item in selection.scenarios.selectedItems())
        baseline = selection.baseline.currentText()
        self.window.jobs.start(
            "compare",
            lambda request: present_result(compare_draft(request, baseline, selected)),
            self._analyzed,
        )

    def _validated(self, request: SessionRequest, outcome: object) -> None:
        if not isinstance(outcome, ValidationReport):
            raise TypeError("Expected a validation report.")
        self.window.session.finish(request, outcome)
        self.window.diagnostics.set_diagnostics(outcome.diagnostics)
        self.window.show_message(f"Validation: {outcome.status.value}")

    def _analyzed(self, request: SessionRequest, result: object) -> None:
        if not isinstance(result, PresentedResult):
            raise TypeError("Expected a worker-composed result.")
        self.window.report.clear()
        self.window.report_generation = None
        self.window.session.finish(request, result.outcome)
        self.window.result_summary = result.status
        self.window.diagnostics.set_diagnostics(result.diagnostics)
        self.window.pages.setCurrentWidget(self.window.results)
        self.window.results.set_views(result.views)
        self.window.show_message(
            "Analysis returned. Inspect statuses before using results."
        )


class _DiffDialog(QDialog):
    def __init__(self, ids: tuple[str, ...], window: "MainWindow") -> None:
        super().__init__(window)
        self.setWindowTitle("Compare named scenarios")
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Select scenarios and an explicit baseline."))
        self.scenarios = QListWidget()
        self.scenarios.setAccessibleName("Scenarios to compare")
        self.scenarios.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for scenario in ids:
            self.scenarios.addItem(QListWidgetItem(scenario))
        layout.addWidget(self.scenarios)
        self.baseline = QComboBox()
        self.baseline.setAccessibleName("Baseline scenario")
        self.baseline.addItems(ids)
        layout.addWidget(self.baseline)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
