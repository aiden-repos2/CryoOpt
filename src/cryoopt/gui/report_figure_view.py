"""Aspect-preserving preview of an already-rendered report PNG."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap, QResizeEvent
from PySide6.QtWidgets import QLabel, QSizePolicy


class ReportFigureView(QLabel):
    def __init__(self) -> None:
        super().__init__()
        self._original = QPixmap()
        self._zoom: float | None = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(1, 1)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setAccessibleName("Rendered report figure; exact values are in its table")
        self.clear()

    def clear(self) -> None:
        self._original = QPixmap()
        super().clear()
        self.setText("No rendered figure. Select a figure to preview.")

    def set_png(self, data: bytes) -> None:
        image = QPixmap()
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or not image.loadFromData(data):
            self.clear()
            raise ValueError("Report figure preview requires valid PNG bytes.")
        self._original = image
        self._scale()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._scale()

    def set_zoom(self, scale: float | None) -> None:
        if scale not in {None, 1.0, 1.5, 2.0}:
            raise ValueError("Report preview zoom must be Fit, 100%, 150% or 200%.")
        self._zoom = scale
        self._scale()

    def _scale(self) -> None:
        if not self._original.isNull():
            size = (
                self.contentsRect().size()
                if self._zoom is None
                else QSize(
                    round(self._original.width() * self._zoom),
                    round(self._original.height() * self._zoom),
                )
            )
            if self._zoom is not None and self.size() != size:
                self.resize(size)
            self.setPixmap(
                self._original.scaled(
                    size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
