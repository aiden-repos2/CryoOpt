"""Guided project navigation and detached draft-edit composition."""

from copy import deepcopy

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from cryoopt.gui.editors.draft_values import (
    MISSING,
    Draft,
    DraftEdit,
    DraftPath,
    apply_edit,
    pointer,
    pointer_parts,
    value_at,
)
from cryoopt.gui.editors.navigation import NavigationEntry, navigation_entries
from cryoopt.gui.editors.object_form import ObjectForm
from cryoopt.gui.editors.schema import ProjectSchema


class SystemBuilder(QWidget):
    """Edit authored JSON only; callers own validation, persistence and history."""

    draft_changed = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._draft: Draft = {}
        self._path: DraftPath = ()
        self.schemas = ProjectSchema()
        self.form: ObjectForm | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        notice = QLabel(
            "Enter the values, units and sources for each stage. "
            "Choose Validate to check the project before analysis."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.navigation = QTreeWidget()
        self.navigation.setHeaderLabel("System Builder")
        self.navigation.setAccessibleName("Project and system navigation")
        self.navigation.setMinimumWidth(180)
        self.navigation.currentItemChanged.connect(self._selected)
        split.addWidget(self.navigation)
        panel = QWidget()
        right = QVBoxLayout(panel)
        right.setContentsMargins(0, 0, 0, 0)
        breadcrumb = QHBoxLayout()
        self.up = QPushButton("Up")
        self.up.setAccessibleName("Inspect containing object")
        self.up.clicked.connect(lambda: self._show_path(self._path[:-1]))
        breadcrumb.addWidget(self.up)
        self.location = QLineEdit()
        self.location.setReadOnly(True)
        self.location.setAccessibleName("Current project field path")
        breadcrumb.addWidget(self.location, 1)
        right.addLayout(breadcrumb)
        self.editor_scroll = QScrollArea()
        self.editor_scroll.setWidgetResizable(True)
        self.editor_scroll.setAccessibleName("Guided property editor")
        right.addWidget(self.editor_scroll)
        split.addWidget(panel)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 4)
        layout.addWidget(split, 1)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setAccessibleDescription("Builder edit message")
        layout.addWidget(self.message)
        self.set_draft({})

    def set_draft(self, draft: Draft) -> None:
        """Bind a detached draft without coercing values or emitting an edit."""
        if not isinstance(draft, dict):
            raise TypeError("a project draft must be a JSON object")
        self._draft = deepcopy(draft)
        self._select_schema()
        self.message.clear()
        self._refresh_navigation()
        self._show_path(self._nearest_path(self._path))

    def focus_path(self, field_pointer: str) -> bool:
        """Focus the relevant input field or the nearest available editor."""
        try:
            parts = pointer_parts(field_pointer)
        except ValueError:
            return False
        path, exact = self.schemas.diagnostic_path(self._draft, parts)
        value = value_at(self._draft, path)
        if isinstance(value, (dict, list)) or not path:
            self._show_path(path)
            if self.form is not None:
                self.form.setFocus()
            return exact
        self._show_path(self._nearest_path(path[:-1]))
        focused = self.form is not None and self.form.focus_path(path)
        return exact and focused

    def _nearest_path(self, path: DraftPath) -> DraftPath:
        while path and value_at(self._draft, path) is MISSING:
            path = path[:-1]
        return path

    def _selected(
        self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None
    ) -> None:
        if current is None:
            return
        value = current.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(value, str):
            path, _ = self.schemas.diagnostic_path(self._draft, pointer_parts(value))
            self._show_path(path)

    def _show_path(self, path: DraftPath) -> None:
        self._path = self._nearest_path(path)
        self.location.setText(pointer(self._path) or "/ (project)")
        self.up.setEnabled(bool(self._path))
        # Replacing a focused editor must not activate the navigation fallback.
        with QSignalBlocker(self.navigation):
            previous = self.editor_scroll.takeWidget()
            if previous is not None:
                previous.deleteLater()
            self.form = ObjectForm(self.schemas, self._draft, self._path)
            self.form.edit_requested.connect(self._edit)
            self.form.navigate_requested.connect(self._show_path)
            self.editor_scroll.setWidget(self.form)
            self._highlight_path()
        self.editor_scroll.verticalScrollBar().setValue(0)

    def _highlight_path(self) -> None:
        target = pointer(self._path)
        closest: QTreeWidgetItem | None = None
        length = -1
        for item in self.navigation.findItems(
            "*", Qt.MatchFlag.MatchWildcard | Qt.MatchFlag.MatchRecursive
        ):
            item_path = str(item.data(0, Qt.ItemDataRole.UserRole))
            if (target == item_path or target.startswith(item_path + "/")) and len(
                item_path
            ) > length:
                closest, length = item, len(item_path)
        if closest is not None:
            self.navigation.setCurrentItem(closest)
            parent = closest.parent()
            while parent is not None:
                parent.setExpanded(True)
                parent = parent.parent()

    def _edit(self, edit: DraftEdit) -> None:
        try:
            apply_edit(self._draft, edit)
        except (ValueError, KeyError, IndexError) as exc:
            self.message.setText(str(exc))
            return
        self._select_schema()
        self.message.clear()
        self._refresh_navigation()
        if edit.refresh:
            self._show_path(self._path)
        self.draft_changed.emit(deepcopy(self._draft))

    def _select_schema(self) -> None:
        version = self._draft.get("schema_version")
        selected = 2 if version == 2 else 1
        if self.schemas.version != selected:
            self.schemas = ProjectSchema(selected)

    def _refresh_navigation(self) -> None:
        current = self.navigation.currentItem()
        selected = (
            None if current is None else current.data(0, Qt.ItemDataRole.UserRole)
        )
        expanded: set[str] = set()
        for item in self.navigation.findItems(
            "*", Qt.MatchFlag.MatchWildcard | Qt.MatchFlag.MatchRecursive
        ):
            if item.isExpanded():
                expanded.add(str(item.data(0, Qt.ItemDataRole.UserRole)))
        blocked = self.navigation.blockSignals(True)
        self.navigation.clear()
        for entry in navigation_entries(self._draft):
            self.navigation.addTopLevelItem(self._tree_item(entry, expanded))
        for item in self.navigation.findItems(
            "*", Qt.MatchFlag.MatchWildcard | Qt.MatchFlag.MatchRecursive
        ):
            if item.data(0, Qt.ItemDataRole.UserRole) == selected:
                self.navigation.setCurrentItem(item)
        self.navigation.blockSignals(blocked)

    def _tree_item(self, entry: NavigationEntry, expanded: set[str]) -> QTreeWidgetItem:
        item = QTreeWidgetItem([entry.label])
        item.setData(0, Qt.ItemDataRole.UserRole, pointer(entry.path))
        item.setToolTip(0, pointer(entry.path) or "Project")
        for child in entry.children:
            item.addChild(self._tree_item(child, expanded))
        item.setExpanded(pointer(entry.path) in expanded or len(entry.path) < 2)
        return item
