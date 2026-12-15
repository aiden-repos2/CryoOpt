"""Drive the modal dialogs opened by a desktop check."""

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QApplication, QDialog


class DialogWatcher(QObject):
    def __init__(self, parent: QObject, respond: Callable[[], None]) -> None:
        super().__init__(parent)
        self._respond = respond
        self._timer = QTimer(self)
        self._timer.timeout.connect(respond)

    def start(self) -> None:
        app = QApplication.instance()
        if app is None:
            raise RuntimeError("Dialog checks require a running application")
        app.installEventFilter(self)
        self._timer.start(25)

    def stop(self) -> None:
        self._timer.stop()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QDialog):
            # Cocoa can defer timer events while entering a modal loop. Queue
            # the first response on show and keep polling for controls that
            # need another event, such as the filename editor.
            QTimer.singleShot(0, self, lambda: self._shown(watched))
        return False

    def _shown(self, dialog: QDialog) -> None:
        if self._timer.isActive() and QApplication.activeModalWidget() is dialog:
            self._respond()
