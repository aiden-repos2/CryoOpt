"""Accessible literal scalar controls, including paired authored quantities."""

from PySide6.QtCore import QEvent, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QWidget,
)

from cryoopt.gui.editors.draft_values import (
    MISSING,
    DraftEdit,
    DraftPath,
    display_value,
    json_kind,
    numeric_text,
    pointer,
)
from cryoopt.gui.editors.schema import Schema
from cryoopt.json_types import JsonValue


class ReadableLineEdit(QLineEdit):
    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FontChange:
            self.setMinimumHeight(self.fontMetrics().height() + 8)
        return super().event(event)


class ScalarField(QWidget):
    edit_requested = Signal(object)

    def __init__(
        self,
        path: DraftPath,
        schema: Schema,
        value: object,
        label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self.kind = str(schema.get("type", json_kind(value)))
        text = "" if value is MISSING else display_value(value)
        options: tuple[JsonValue, ...] = tuple(schema.get("enum", ()))
        if "const" in schema:
            options = (schema["const"],)
        if self.kind == "boolean":
            options = (True, False)
        self.input: QWidget
        if options:
            combo = QComboBox()
            combo.setEditable(True)
            combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            for option in options:
                combo.addItem(display_value(option), option)
            line = combo.lineEdit()
            assert line is not None
            line.setMaxLength(2_147_483_647)
            combo.setCurrentText(text)
            combo.textActivated.connect(lambda _: self._choice_changed(combo, options))
            line.textEdited.connect(lambda _: self._choice_changed(combo, options))
            self.input = combo
        elif self.kind == "string" and (
            schema.get("maxLength", 0) > 500 or len(text) > 500 or "\n" in text
        ):
            multiline = QPlainTextEdit(text)
            multiline.setMinimumHeight(70)
            multiline.setMaximumHeight(150)
            multiline.textChanged.connect(lambda: self._emit(multiline.toPlainText()))
            self.input = multiline
        else:
            line = ReadableLineEdit()
            line.setMaxLength(2_147_483_647)
            line.setText(text)
            line.textEdited.connect(self._text_changed)
            self.input = line
        self.input.setObjectName("field:" + pointer(path))
        self.input.setAccessibleName(label)
        self.input.setToolTip(label)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.input)
        self.setFocusProxy(self.input)

    def _text_changed(self, text: str) -> None:
        self._emit(numeric_text(text) if self.kind in {"number", "integer"} else text)

    def _choice_changed(self, combo: QComboBox, options: tuple[JsonValue, ...]) -> None:
        text = combo.currentText()
        value = next((item for item in options if display_value(item) == text), text)
        self._emit(value)

    def _emit(self, value: JsonValue) -> None:
        self.edit_requested.emit(DraftEdit(self.path, value))


class QuantityField(QWidget):
    edit_requested = Signal(object)

    def __init__(
        self,
        path: DraftPath,
        value: dict[str, JsonValue],
        label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.fields: dict[DraftPath, QWidget] = {}
        for key, kind in (("value", "number"), ("unit", "string")):
            field = ScalarField(
                (*path, key), {"type": kind}, value.get(key, MISSING), f"{label} {key}"
            )
            field.edit_requested.connect(self.edit_requested.emit)
            field_label = QLabel(
                key.title() + (" (not provided)" if key not in value else "")
            )
            field_label.setBuddy(field.input)
            layout.addWidget(field_label)
            layout.addWidget(field, 2 if key == "value" else 1)
            self.fields[(*path, key)] = field.input
        self.setFocusProxy(next(iter(self.fields.values())))
