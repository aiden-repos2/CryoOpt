"""Guided array and JSON-map editing with one active row inspector."""

from collections.abc import Callable
from typing import cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cryoopt.gui.editors.draft_values import (
    DraftEdit,
    DraftPath,
    display_value,
    pointer,
)
from cryoopt.gui.editors.scalar_fields import ScalarField
from cryoopt.gui.editors.schema import ProjectSchema, Schema, TypeChoice
from cryoopt.gui.editors.type_choices import choose_initial_value
from cryoopt.json_types import JsonValue


class CollectionForm(QWidget):
    edit_requested = Signal(object)
    navigate_requested = Signal(object)

    def __init__(
        self,
        schemas: ProjectSchema,
        schema: Schema,
        path: DraftPath,
        value: list[JsonValue] | dict[str, JsonValue],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.schemas, self.schema, self.path, self.value = schemas, schema, path, value
        self.selected: str | int | None = None
        self.active: QWidget | None = None
        self.fields: dict[DraftPath, QWidget] = {}
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(
            ["Item" if isinstance(value, list) else "Field", "Authored value"]
        )
        self.tree.setAccessibleName("Collection items " + pointer(path))
        self.tree.setObjectName("collection:" + pointer(path))
        self.tree.setRootIsDecorated(False)
        self.tree.setMinimumHeight(140)
        self.tree.setMaximumHeight(340)
        entries = enumerate(value) if isinstance(value, list) else value.items()
        for key, item in entries:
            row = QTreeWidgetItem([str(key), display_value(item)])
            row.setData(0, Qt.ItemDataRole.UserRole, key)
            self.tree.addTopLevelItem(row)
        self.tree.currentItemChanged.connect(self._selection_changed)
        self.layout_box.addWidget(self.tree)
        toolbar = QHBoxLayout()
        self.key_entry = QLineEdit()
        self.key_entry.setPlaceholderText("New field name")
        self.key_entry.setAccessibleName("New map field name")
        if isinstance(value, dict):
            toolbar.addWidget(self.key_entry)
        self.add = QToolButton()
        self.add.setText("Add item" if isinstance(value, list) else "Add field")
        self.add.setAccessibleName(self.add.text())
        self.add.setMenu(QMenu(self.add))
        self._populate_add_menu()
        self.key_entry.textChanged.connect(self._populate_add_menu)
        self.add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addWidget(self.add)
        self.buttons: list[QPushButton] = []
        self._button(toolbar, "Remove", self._remove)
        if isinstance(value, list):
            self._button(toolbar, "Move up", lambda: self._move(-1))
            self._button(toolbar, "Move down", lambda: self._move(1))
        else:
            self._button(toolbar, "Rename", self._rename)
        toolbar.addStretch()
        self.layout_box.addLayout(toolbar)
        self.message = QLabel(
            "Select an item to edit. Reordering never changes stable IDs."
        )
        self.message.setWordWrap(True)
        self.message.setAccessibleDescription("Collection edit message")
        self.layout_box.addWidget(self.message)
        self.setFocusProxy(self.tree)

    def _populate_add_menu(self) -> None:
        menu = self.add.menu()
        assert menu is not None
        menu.clear()
        item_schema = (
            self.schema.get("items", {})
            if isinstance(self.value, list)
            else self.schemas.field(self.schema, self.key_entry.text(), self.value)
        )
        for choice in self.schemas.choices(item_schema):
            action = menu.addAction(choice.label)
            action.triggered.connect(
                lambda checked=False, option=choice: self._add(option)
            )

    def _button(
        self, toolbar: QHBoxLayout, text: str, callback: Callable[[], None]
    ) -> None:
        button = QPushButton(text)
        button.setAccessibleName(text + " selected item")
        button.setEnabled(False)
        button.clicked.connect(callback)
        toolbar.addWidget(button)
        self.buttons.append(button)

    def _selection_changed(
        self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None
    ) -> None:
        if self.active is not None:
            self.layout_box.removeWidget(self.active)
            self.active.deleteLater()
            self.active = None
        self.fields.clear()
        self.selected = (
            None
            if current is None
            else cast(str | int, current.data(0, Qt.ItemDataRole.UserRole))
        )
        for button in self.buttons:
            button.setEnabled(self.selected is not None)
        if self.selected is None:
            return
        key = self.selected
        value = (
            self.value[key]
            if isinstance(self.value, dict) and isinstance(key, str)
            else cast(list[JsonValue], self.value)[cast(int, key)]
        )
        path = (*self.path, key)
        schema = (
            self.schema.get("items", {})
            if isinstance(key, int)
            else self.schemas.field(self.schema, key, self.value)
        )
        if isinstance(value, (dict, list)) or value is None:
            edit = QPushButton("Edit selected item…")
            edit.setAccessibleName("Edit item " + pointer(path))
            edit.clicked.connect(lambda: self.navigate_requested.emit(path))
            self.active = edit
        else:
            scalar = ScalarField(
                path, self.schemas.resolve(schema, value), value, pointer(path)
            )
            scalar.edit_requested.connect(self._forward_scalar)
            self.fields[path] = scalar.input
            self.active = scalar
        self.layout_box.addWidget(self.active)

    def _forward_scalar(self, edit: DraftEdit) -> None:
        self.edit_requested.emit(edit)
        current = self.tree.currentItem()
        if current is not None:
            current.setText(1, display_value(edit.value))

    def _add(self, choice: TypeChoice) -> None:
        value, accepted = choose_initial_value(choice, self)
        if not accepted:
            return
        if isinstance(self.value, list):
            self.edit_requested.emit(DraftEdit(self.path, value, "append", True))
        else:
            name = self.key_entry.text()
            if name in self.value:
                self.message.setText("That field already exists; choose another name.")
                self.key_entry.setFocus()
                return
            self.edit_requested.emit(DraftEdit((*self.path, name), value, refresh=True))

    def _remove(self) -> None:
        if self.selected is not None:
            self.edit_requested.emit(
                DraftEdit((*self.path, self.selected), operation="remove", refresh=True)
            )

    def _move(self, offset: int) -> None:
        if (
            isinstance(self.selected, int)
            and isinstance(self.value, list)
            and 0 <= self.selected + offset < len(self.value)
        ):
            self.edit_requested.emit(
                DraftEdit((*self.path, self.selected), offset, "move", True)
            )

    def _rename(self) -> None:
        if not isinstance(self.selected, str):
            return
        name, accepted = QInputDialog.getText(
            self, "Rename field", "Field name", text=self.selected
        )
        if accepted:
            self.edit_requested.emit(
                DraftEdit((*self.path, self.selected), name, "rename", True)
            )

    def focus_path(self, path: DraftPath) -> bool:
        if len(path) != len(self.path) + 1:
            return False
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if item is not None and item.data(0, Qt.ItemDataRole.UserRole) == path[-1]:
                self.tree.setCurrentItem(item)
                self.fields.get(path, self.active or self.tree).setFocus()
                return True
        return False
