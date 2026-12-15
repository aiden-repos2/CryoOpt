"""Click the real diagnostic dialogs; never replace their return values."""

from collections import deque
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialogButtonBox,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMessageBox,
)

from tools.desktop.dialog_watcher import DialogWatcher


@dataclass(frozen=True)
class DialogChoice:
    title: str
    button: str
    value: str | None = None


class RecoveryDialogs(QObject):
    def __init__(self, parent: QObject) -> None:
        super().__init__(parent)
        self.choices: deque[DialogChoice] = deque()
        self.clicked: list[str] = []
        self.selected_file: tuple[QFileDialog, str] | None = None
        self.watcher = DialogWatcher(self, self.advance)
        self.watcher.start()

    def expect(self, *choices: DialogChoice) -> None:
        self.choices.extend(choices)

    def advance(self) -> None:
        dialog = QApplication.activeModalWidget()
        if not self.choices or dialog is None:
            return
        choice = self.choices[0]
        messages = {
            "Inspect local draft": (
                "Recovery opens an editable copy; it never overwrites the source."
            ),
            "Save local draft": "Save an unvalidated local draft?",
        }
        message_matches = (
            isinstance(dialog, QMessageBox)
            and choice.title in messages
            and messages[choice.title] in dialog.text()
        )
        if dialog.windowTitle() != choice.title and not message_matches:
            return
        button: QAbstractButton | None
        if isinstance(dialog, QInputDialog):
            if choice.button != "OK":
                return
            if choice.value is not None:
                dialog.setTextValue(choice.value)
            box = dialog.findChild(QDialogButtonBox)
            button = box.button(QDialogButtonBox.StandardButton.Ok) if box else None
        elif isinstance(dialog, QFileDialog):
            if choice.button != "Save":
                return
            if choice.value is not None:
                if self.selected_file != (dialog, choice.value):
                    editor = dialog.findChild(QLineEdit, "fileNameEdit")
                    if editor is None:
                        return
                    self.selected_file = (dialog, choice.value)
                    editor.setFocus()
                    editor.selectAll()
                    editor.insert(choice.value)
                    return
                # Qt may return forward slashes even for a Windows filename.
                if [Path(name) for name in dialog.selectedFiles()] != [
                    Path(choice.value)
                ]:
                    return
            box = dialog.findChild(QDialogButtonBox)
            button = box.button(QDialogButtonBox.StandardButton.Save) if box else None
        elif isinstance(dialog, QMessageBox):
            button = next(
                (
                    item
                    for item in dialog.buttons()
                    if item.text().replace("&", "") == choice.button
                ),
                None,
            )
        else:
            return
        if button is not None and button.isEnabled():
            self.choices.popleft()
            self.clicked.append(choice.title + ": " + choice.button)
            button.click()

    def stop(self) -> None:
        self.watcher.stop()
        self.choices.clear()
