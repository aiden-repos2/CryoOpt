"""Explicit, previewed changes between supported draft object shapes."""

from copy import deepcopy

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QWidget,
)

from cryoopt.gui.editors.draft_values import (
    DraftEdit,
    DraftPath,
    json_kind,
    numeric_text,
)
from cryoopt.gui.editors.schema import ProjectSchema, Schema, TypeChoice, initial_value
from cryoopt.json_types import JsonValue


def replacement_value(choice: TypeChoice, previous: JsonValue) -> JsonValue:
    if choice.tag is None or not isinstance(previous, dict):
        return initial_value(choice)
    properties = choice.schema.get("properties", {})
    value = {key: deepcopy(item) for key, item in previous.items() if key in properties}
    for key, field in properties.items():
        if "const" in field:
            value[key] = deepcopy(field["const"])
    value[choice.tag[0]] = choice.tag[1]
    return value


def choose_initial_value(choice: TypeChoice, parent: QWidget) -> tuple[JsonValue, bool]:
    if not choice.prompt_value:
        return initial_value(choice), True
    if choice.schema.get("type") == "boolean":
        text, accepted = QInputDialog.getItem(
            parent,
            "Enter Boolean",
            "Choose the authored value",
            ["true", "false"],
            editable=False,
        )
        return text == "true", accepted
    text, accepted = QInputDialog.getText(
        parent, "Enter number", "Authored JSON number"
    )
    return numeric_text(text), accepted


class TypeChooser(QWidget):
    edit_requested = Signal(object)

    def __init__(
        self,
        schemas: ProjectSchema,
        schema: Schema,
        path: DraftPath,
        value: JsonValue,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.path, self.value = path, value
        self.choices = schemas.choices(schema)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox()
        self.combo.setAccessibleName("Selected object type")
        for choice in self.choices:
            self.combo.addItem(choice.label)
        self.combo.setCurrentIndex(-1)
        self.combo.setPlaceholderText("Choose a type explicitly")
        kind = json_kind(value)
        for index, choice in enumerate(self.choices):
            if (
                choice.tag
                and isinstance(value, dict)
                and value.get(choice.tag[0]) == choice.tag[1]
            ) or (
                choice.tag is None
                and choice.schema.get("type")
                in (kind, "integer" if type(value) is int else kind)
            ):
                self.combo.setCurrentIndex(index)
        label = QLabel("Type")
        label.setBuddy(self.combo)
        layout.addWidget(label)
        layout.addWidget(self.combo, 1)
        apply_button = QPushButton("Apply type…")
        apply_button.setAccessibleName("Apply selected object type")
        apply_button.setEnabled(len(self.choices) > 1 or self.combo.currentIndex() < 0)
        apply_button.clicked.connect(self._apply)
        layout.addWidget(apply_button)

    def _apply(self) -> None:
        index = self.combo.currentIndex()
        if index < 0:
            self.combo.setFocus()
            return
        choice = self.choices[index]
        if choice.prompt_value:
            replacement, accepted = choose_initial_value(choice, self)
            if not accepted:
                return
        else:
            replacement = replacement_value(choice, self.value)
        if type(replacement) is type(self.value) and replacement == self.value:
            return
        changed = []
        if isinstance(self.value, dict) and isinstance(replacement, dict):
            changed = [
                key
                for key in self.value
                if key not in replacement or self.value[key] != replacement[key]
            ]
        elif self.value not in (None, "", [], {}):
            changed = ["the existing value"]
        if changed:
            answer = QMessageBox.question(
                self,
                "Change authored type?",
                "This explicit type change removes or replaces: "
                + ", ".join(changed)
                + ". Other compatible fields are retained. You can undo this change.",
                QMessageBox.StandardButton.Apply | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Apply:
                return
        self.edit_requested.emit(DraftEdit(self.path, replacement, refresh=True))
