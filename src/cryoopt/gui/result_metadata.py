"""Full, keyboard-scrollable result metadata with a bounded layout footprint."""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget


class ResultMetadata(QScrollArea):
    def __init__(self, *labels: QLabel) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(
            "Complete result status, source identity and limitations"
        )
        self.setAccessibleDescription("Use arrow keys to scroll the complete text.")
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(4, 4, 4, 4)
        for label in labels:
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            layout.addWidget(label)
        self.setWidget(content)
        self._resize_for_font()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._resize_for_font()

    def _resize_for_font(self) -> None:
        self.setMinimumHeight(self.fontMetrics().height() + 12)
        self.setMaximumHeight(self.fontMetrics().height() * 3 + 12)
