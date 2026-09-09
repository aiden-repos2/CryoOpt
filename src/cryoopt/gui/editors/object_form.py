"""Complete guided property inspection for one authored project object."""

from copy import deepcopy
from typing import cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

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
            required = key in schema.get("required", ())
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            control = self._control(path, field_schema, field_value, label)
            row_layout.addWidget(control, 1)
            self.fields.setdefault(path, control.focusProxy() or control)
            row_layout.addWidget(self._actions(path, field_schema, field_value))
            field_label = QLabel(label + (" *" if required else ""))
            field_label.setBuddy(self.fields[path])
            hint = field_hint(self.schemas.resolve(field_schema, field_value), required)
            field_label.setToolTip(hint)
            control.setToolTip(hint)
            form.addRow(field_label, row)
            if field_value is MISSING and "default" in field_schema:
                default = QLabel(
                    f"Not provided. Schema default: {field_schema['default']!r}; "
                    "use Options to apply it explicitly."
                )
                default.setWordWrap(True)
                form.addRow("", default)
        layout.addLayout(form)
        layout.addWidget(
            QLabel(
                "* Required by the project schema. Validation remains authoritative."
            )
        )

    def _control(
        self, path: DraftPath, schema: Schema, value: object, label: str
    ) -> QWidget:
        if value is MISSING or value is None:
            return self._add_button(
                path,
                schema,
                "Add value…" if value is MISSING else "Explicit null — enter value…",
            )
        resolved = self.schemas.resolve(schema, value)
        if isinstance(value, dict) and resolved.get("title") == "QuantityValue":
            quantity = QuantityField(path, value, label)
            quantity.edit_requested.connect(self.edit_requested.emit)
            self.fields.update(quantity.fields)
            return quantity
        if isinstance(value, (dict, list)):
            button = QPushButton(display_value(value) + " — Edit…")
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
        button.setAccessibleName("Options for " + pointer(path))
        menu = QMenu(button)
        resolved = self.schemas.resolve(schema, value)
        if value is not MISSING:
            remove = menu.addAction("Remove field (leave not provided)")
            remove.triggered.connect(
                lambda: self.edit_requested.emit(
                    DraftEdit(path, operation="remove", refresh=True)
                )
            )
            details = menu.addAction("Inspect all nested fields…")
            details.triggered.connect(lambda: self.navigate_requested.emit(path))
        if "default" in resolved:
            default = menu.addAction(f"Apply schema default: {resolved['default']!r}")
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
        return button

    def focus_path(self, path: DraftPath) -> bool:
        if path in self.fields:
            self.fields[path].setFocus()
            return True
        return self.collection is not None and self.collection.focus_path(path)
