"""Complete guided property inspection for one authored project object."""

import json
from copy import deepcopy
from pathlib import Path
from typing import cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from cryoopt.gui.editors.collection_fields import CollectionForm
from cryoopt.gui.editors.draft_values import (
    MISSING,
    Draft,
    DraftEdit,
    DraftPath,
    display_value,
    pointer,
    value_at,
)
from cryoopt.gui.editors.scalar_fields import QuantityField, ScalarField
from cryoopt.gui.editors.schema import (
    ProjectSchema,
    Schema,
    TypeChoice,
    field_hint,
)
from cryoopt.gui.editors.type_choices import TypeChooser, choose_initial_value
from cryoopt.io.capacity_csv import CAPACITY_CSV_COLUMNS, read_capacity_csv
from cryoopt.json_types import JsonValue


class ObjectForm(QWidget):
    edit_requested = Signal(object)
    navigate_requested = Signal(object)

    def __init__(
        self,
        schemas: ProjectSchema,
        document: Draft,
        path: DraftPath,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.schemas, self.document, self.path = schemas, document, path
        self.fields: dict[DraftPath, QWidget] = {}
        self.collection: CollectionForm | None = None
        original = schemas.at(document, path)
        value = value_at(document, path)
        schema = schemas.resolve(original, value)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        chooser = TypeChooser(schemas, original, path, cast(JsonValue, value))
        chooser.edit_requested.connect(self.edit_requested.emit)
        layout.addWidget(chooser)
        if isinstance(value, dict) and schema.get("properties"):
            self._object_fields(layout, schema, value)
        elif isinstance(value, (dict, list)):
            self.collection = CollectionForm(schemas, schema, path, value)
            self.collection.edit_requested.connect(self.edit_requested.emit)
            self.collection.navigate_requested.connect(self.navigate_requested.emit)
            layout.addWidget(self.collection)
        elif value is None:
            layout.addWidget(
                QLabel("Explicit null. Choose a type above to enter a value.")
            )
        else:
            scalar = ScalarField(path, schema, value, pointer(path) or "Project")
            scalar.edit_requested.connect(self.edit_requested.emit)
            self.fields[path] = scalar.input
            layout.addWidget(scalar)
        if self.fields:
            self.setFocusProxy(next(iter(self.fields.values())))
        elif self.collection is not None:
            self.setFocusProxy(self.collection.tree)
        else:
            self.setFocusProxy(chooser.combo)
        layout.addStretch()

    def _object_fields(self, layout: QVBoxLayout, schema: Schema, value: Draft) -> None:
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        properties = schema.get("properties", {})
        for key in dict.fromkeys((*properties, *value)):
            field_schema = self.schemas.field(schema, key, value)
            field_value = value.get(key, MISSING)
            path = (*self.path, key)
            label = key.replace("_", " ").capitalize()
            if key.endswith("_id"):
                label = label.removesuffix(" id") + " ID"
            elif key == "id":
                label = "ID"
            required = key in schema.get("required", ())
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            control = self._control(path, field_schema, field_value, label)
            row_layout.addWidget(control, 1)
            self.fields.setdefault(path, control.focusProxy() or control)
            if (
                schema.get("title") == "InlineCapacityRecord"
                and key == "capacity_model"
            ):
                import_button = QPushButton("Import CSV…")
                import_button.setAccessibleName("Import cooling curve CSV")
                import_button.setToolTip(CAPACITY_CSV_COLUMNS)
                import_button.clicked.connect(
                    lambda checked=False, field=path: self._import_capacity_csv(field)
                )
                row_layout.addWidget(import_button)
            row_layout.addWidget(self._actions(path, field_schema, field_value))
            field_label = QLabel(label + (" *" if required else ""))
            field_label.setBuddy(self.fields[path])
            hint = field_hint(self.schemas.resolve(field_schema, field_value), required)
            field_label.setToolTip(hint)
            control.setToolTip(hint)
            form.addRow(field_label, row)
            if field_value is MISSING and "default" in field_schema:
                value_text = _default_label(field_schema["default"])
                default = QLabel(f"Use Options to apply the default ({value_text}).")
                default.setWordWrap(True)
                form.addRow("", default)
        layout.addLayout(form)
        layout.addWidget(QLabel("* Required field"))

    def _import_capacity_csv(self, path: DraftPath) -> None:
        parent = self.parentWidget()
        selected, _ = QFileDialog.getOpenFileName(
            self, "Import cooling curve CSV", "", "CSV files (*.csv)"
        )
        if not selected or not isValid(self) or self.parentWidget() is not parent:
            return
        try:
            curve = read_capacity_csv(Path(selected))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot import cooling curve", str(exc))
            return
        existing_curve = value_at(self.document, path)
        basis = value_at(self.document, (*path[:-1], "capacity_basis"))
        if existing_curve is not MISSING and existing_curve is not None:
            check = (
                "Confirm the source establishes total cooling power at these "
                "temperatures. Added heater power alone is insufficient."
                if basis == "total_heat_lift"
                else "Confirm the measurement source and capacity basis match."
            )
            replace = QMessageBox.question(
                self,
                "Replace cooling curve?",
                f"Replace the current model with {len(curve.knots)} CSV points? "
                f"{check}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if replace != QMessageBox.StandardButton.Yes:
                return
        if isValid(self) and self.parentWidget() is parent:
            value = cast(JsonValue, curve.model_dump(mode="json"))
            self.edit_requested.emit(DraftEdit(path, value, refresh=True))

    def _control(
        self, path: DraftPath, schema: Schema, value: object, label: str
    ) -> QWidget:
        if value is MISSING or value is None:
            return self._add_button(
                path,
                schema,
                "Add value…" if value is MISSING else "Replace null…",
            )
        resolved = self.schemas.resolve(schema, value)
        if isinstance(value, dict) and resolved.get("title") == "QuantityValue":
            quantity = QuantityField(path, value, label)
            quantity.edit_requested.connect(self.edit_requested.emit)
            self.fields.update(quantity.fields)
            return quantity
        if isinstance(value, (dict, list)):
            button = QPushButton(f"Edit ({display_value(value)})…")
            button.setAccessibleName("Edit " + label)
            button.setObjectName("field:" + pointer(path))
            button.clicked.connect(lambda: self.navigate_requested.emit(path))
            return button
        scalar = ScalarField(path, resolved, value, label)
        scalar.edit_requested.connect(self.edit_requested.emit)
        self.fields[path] = scalar.input
        return scalar

    def _add_button(self, path: DraftPath, schema: Schema, text: str) -> QToolButton:
        button = QToolButton()
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setText(text)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text) + 32)
        button.setAccessibleName(text + " " + pointer(path))
        button.setObjectName("field:" + pointer(path))
        menu = QMenu(button)
        for choice in self.schemas.choices(schema):
            action = menu.addAction(choice.label)
            action.triggered.connect(
                lambda checked=False, option=choice: self._add(path, option)
            )
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        return button

    def _add(self, path: DraftPath, choice: TypeChoice) -> None:
        value, accepted = choose_initial_value(choice, self)
        if accepted:
            self.edit_requested.emit(DraftEdit(path, value, refresh=True))

    def _actions(self, path: DraftPath, schema: Schema, value: object) -> QToolButton:
        button = QToolButton()
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setText("Options")
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance("Options") + 32)
        button.setAccessibleName("Options for " + pointer(path))
        menu = QMenu(button)
        resolved = self.schemas.resolve(schema, value)
        if value is not MISSING:
            remove = menu.addAction("Remove field")
            remove.triggered.connect(
                lambda: self.edit_requested.emit(
                    DraftEdit(path, operation="remove", refresh=True)
                )
            )
            details = menu.addAction("Inspect all nested fields…")
            details.triggered.connect(lambda: self.navigate_requested.emit(path))
        if "default" in resolved:
            value_text = _default_label(resolved["default"])
            default = menu.addAction(f"Apply default ({value_text})")
            default.triggered.connect(
                lambda: self.edit_requested.emit(
                    DraftEdit(path, deepcopy(resolved["default"]), refresh=True)
                )
            )
        nullable = any(item.get("type") == "null" for item in schema.get("anyOf", ()))
        if nullable or not schema:
            null = menu.addAction("Set explicit null")
            null.triggered.connect(
                lambda: self.edit_requested.emit(DraftEdit(path, None, refresh=True))
            )
        button.setMenu(menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        button.setEnabled(not menu.isEmpty())
        return button

    def focus_path(self, path: DraftPath) -> bool:
        if path in self.fields:
            self.fields[path].setFocus()
            return True
        return self.collection is not None and self.collection.focus_path(path)


def _default_label(value: JsonValue) -> str:
    if value == []:
        return "empty list"
    if value == {}:
        return "empty object"
    return json.dumps(value, ensure_ascii=False)
