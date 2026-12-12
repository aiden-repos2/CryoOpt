"""Choose related tables, review an import and inspect a measured response."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from cryoopt.application.heater_sweep import SweepPreview
from cryoopt.application.load_baseline import BaselineQuestion, classify_loads
from cryoopt.contracts.capacity import AccountingClass
from cryoopt.io.measurement_csv import ImportPreview


def _label(message: str) -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setText(message)
    return label


def _buttons(dialog: QDialog, layout: QVBoxLayout, text: str) -> QPushButton:
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
    ok.setText(text)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return ok


def _summary(layout: QVBoxLayout, text: str) -> None:
    summary = QPlainTextEdit(text)
    summary.setReadOnly(True)
    summary.setAccessibleName("Proposed edits and measured response details")
    summary.setTabChangesFocus(True)
    layout.addWidget(summary, 1)


class WiringFiles(QDialog):
    def __init__(self, parent: QWidget, scenario_id: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import wiring and materials")
        self.resize(640, 280)
        layout = QVBoxLayout(self)
        layout.addWidget(
            _label(
                f"Scenario {scenario_id}. Choose cables and anchors. Supply geometry "
                "for new constructions and conductivity data for new materials. "
                "A part number alone cannot establish these properties."
            )
        )
        form = QFormLayout()
        self.fields = []
        for label in (
            "Cables",
            "Anchors",
            "Geometry (optional)",
            "Conductivity (optional)",
        ):
            row = QHBoxLayout()
            field = QLineEdit()
            field.setAccessibleName(label + " CSV")
            field.textChanged.connect(self._changed)
            self.fields.append(field)
            browse = QPushButton("Browse…")
            browse.setAccessibleName("Choose " + label + " CSV")
            browse.clicked.connect(
                lambda checked=False, target=field: self._browse(target)
            )
            row.addWidget(field)
            row.addWidget(browse)
            form.addRow(label, row)
        layout.addLayout(form)
        self.ok = _buttons(self, layout, "Preview")
        self._changed()

    def _browse(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, target.accessibleName(), "", "CSV (*.csv)"
        )
        if path:
            target.setText(path)

    def _changed(self) -> None:
        self.ok.setEnabled(all(field.text().strip() for field in self.fields[:2]))

    def paths(self) -> tuple[Path, Path, Path | None, Path | None]:
        cables, anchors, geometry, conductivity = (
            f.text().strip() for f in self.fields
        )
        return (
            Path(cables),
            Path(anchors),
            Path(geometry) if geometry else None,
            Path(conductivity) if conductivity else None,
        )


class EditPreview(QDialog):
    def __init__(
        self,
        parent: QWidget,
        preview: ImportPreview,
        questions: tuple[BaselineQuestion, ...] = (),
        *,
        start: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preview measurement import")
        self.resize(690, 490)
        self.preview = preview
        layout = QVBoxLayout(self)
        target = "New version 2 draft" if start else "Current project"
        layout.addWidget(_label(f"{target}   •   Scenario {preview.scenario_id}"))
        _summary(layout, preview.summary)
        self.choices: dict[BaselineQuestion, QComboBox] = {}
        if questions:
            layout.addWidget(
                _label(
                    "Which loads were already present when the baseline was measured? "
                    "Only added loads use the remaining cooling power."
                )
            )
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            panel = QWidget()
            form = QFormLayout(panel)
            for item in questions:
                choice = QComboBox()
                choice.addItem("Choose how to count this load")
                choice.addItem(
                    "Already in baseline",
                    AccountingClass.INCLUDED_IN_SOURCE_BASELINE.value,
                )
                choice.addItem(
                    "Added above baseline", AccountingClass.INCREMENTAL_EXTERNAL.value
                )
                caption = f"{item.stage_id} / {item.owner_id} ({item.baseline_id})"
                choice.setAccessibleName(caption)
                choice.currentIndexChanged.connect(self._changed)
                form.addRow(caption, choice)
                self.choices[item] = choice
            scroll.setWidget(panel)
            layout.addWidget(scroll, 1)
        layout.addWidget(
            _label(
                "Apply all changes together. Use Edit → Undo to reverse this import."
            )
        )
        self.ok = _buttons(self, layout, "Open draft" if start else "Apply")
        self._changed()

    def _changed(self) -> None:
        self.ok.setEnabled(all(c.currentIndex() > 0 for c in self.choices.values()))

    def proposal(self) -> ImportPreview:
        if not self.choices:
            return self.preview
        answers = {
            key: AccountingClass(c.currentData()) for key, c in self.choices.items()
        }
        return classify_loads(self.preview, tuple(self.choices), answers)


class FitDialog(QDialog):
    """Accept a method on a separate scenario or query a saved fit."""

    def __init__(self, parent: QWidget, fit: SweepPreview) -> None:
        super().__init__(parent)
        self.setWindowTitle("Measured stage response")
        self.resize(700, 540)
        self.fit = fit
        layout = QVBoxLayout(self)
        layout.addWidget(
            _label(
                f"Scenario {fit.scenario_id}   •   Stage {fit.dataset.target_stage_id}"
            )
        )
        _summary(layout, fit.summary)
        self.family = QComboBox()
        self.family.setAccessibleName("Response to apply to a new scenario")
        self.family.addItems(fit.families)
        self.power, self.q4 = QLineEdit(), QLineEdit()
        self.conditions = QCheckBox(
            "My load uses these conditions and the same zero reference."
        )
        if fit.accepted_family is None:
            layout.addWidget(
                _label(
                    "Choose a response for a copy of this scenario. The prescribed "
                    "stage temperatures and cooling curves stay unchanged."
                )
            )
            layout.addWidget(self.family)
            self.ok = _buttons(self, layout, "Apply fit to a copy")
            self.ok.setEnabled(bool(fit.families))
            return
        layout.addWidget(_label(f"Accepted {fit.accepted_family}. {fit.applicability}"))
        form = QFormLayout()
        form.addRow(
            "50 K load (W)" if fit.is_plate else "Added heater power (uW)", self.power
        )
        if fit.is_plate:
            form.addRow("4 K load (W)", self.q4)
        layout.addLayout(form)
        layout.addWidget(self.conditions)
        self.ok = _buttons(self, layout, "Estimate temperature")
        self.conditions.toggled.connect(self._changed)
        self.power.textChanged.connect(self._changed)
        self.q4.textChanged.connect(self._changed)
        self._changed()

    def _changed(self) -> None:
        self.ok.setEnabled(
            self.conditions.isChecked()
            and bool(self.power.text().strip())
            and (not self.fit.is_plate or bool(self.q4.text().strip()))
        )
