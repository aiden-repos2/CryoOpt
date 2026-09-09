"""Bounded status fields whose complete messages remain keyboard-readable."""

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit, QSizePolicy, QStatusBar, QWidget


class StatusText(QLineEdit):
    def __init__(self, name: str, text: str = "") -> None:
        super().__init__()
        self.setReadOnly(True)
        self.setMaxLength(2**31 - 1)
        self.setAccessibleName(name)
        self.setAccessibleDescription(
            "Read-only status; use Home, End and arrow keys to inspect the full text."
        )
        self.setMinimumWidth(80)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setText(text)

    def setText(self, text: str | None) -> None:
        super().setText(text)
        self.setCursorPosition(0)

    def sizeHint(self) -> QSize:
        return QSize(160, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(80, super().minimumSizeHint().height())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.modifiers() == Qt.KeyboardModifier.NoModifier and event.key() in (
            Qt.Key.Key_Home,
            Qt.Key.Key_End,
        ):
            position = 0 if event.key() == Qt.Key.Key_Home else len(self.text())
            self.setCursorPosition(position)
            event.accept()
            return
        super().keyPressEvent(event)


class SessionStatusBar(QStatusBar):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.message = StatusText("Operation status")
        self.addPermanentWidget(self.message, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clearMessage)

    def showMessage(self, text: str, timeout: int | None = 0) -> None:
        self._timer.stop()
        self.message.setText(text)
        self.messageChanged.emit(text)
        if timeout is not None and timeout > 0:
            self._timer.start(timeout)

    def currentMessage(self) -> str:
        return self.message.text()

    def clearMessage(self) -> None:
        self.showMessage("")
