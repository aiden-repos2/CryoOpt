"""Interactive view selection and its equivalent accessible source table."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cryoopt.gui.plot_view import PlotView
from cryoopt.gui.result_metadata import ResultMetadata
from cryoopt.gui.view_table import ViewTable
from cryoopt.visualization.view_plot_data import available_metrics
from cryoopt.visualization.view_types import ViewSpec


class ResultsView(QWidget):
    view_requested = Signal(object, object)
    temperature_requested = Signal(object, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._views: tuple[ViewSpec, ...] = ()
        layout = QVBoxLayout(self)
        self.status = QLabel("No analysis result.")
        self.status.setWordWrap(True)
        self.status.setAccessibleName("Result status and source identity")
        self.notices = QLabel()
        self.notices.setWordWrap(True)
        self.notices.setAccessibleName("View limitations and status")
        self.summary = ResultMetadata(self.status, self.notices)
        layout.addWidget(self.summary)
        self.selector = QComboBox()
        self.selector.setAccessibleName("Result view")
        self.selector.currentIndexChanged.connect(self._selected)
        selection = QHBoxLayout()
        selection.addWidget(self.selector, 1)
        self.details = QToolButton()
        self.details.setText("Details")
        self.details.setAccessibleName("Show complete result status and source details")
        self.details.setCheckable(True)
        self.details.setChecked(True)
        self.details.toggled.connect(self.summary.setVisible)
        selection.addWidget(self.details)
        layout.addLayout(selection)
        self.temperature = QComboBox()
        self.temperature.setAccessibleName("Temperature display unit")
        self.temperature.addItems(("K", "mK"))
        self.temperature.currentIndexChanged.connect(self._temperature_selected)
        options = QHBoxLayout()
        options.addWidget(self.temperature)
        self.metrics = QComboBox()
        self.metrics.setAccessibleName("Chart metric")
        self.metrics.currentIndexChanged.connect(self._metric_selected)
        options.addWidget(self.metrics, 1)
        layout.addLayout(options)
        self.tabs = QTabWidget()
        self.table = ViewTable()
        self.plot = PlotView()
        self.tabs.addTab(self.table, "&Table")
        self.tabs.addTab(self.plot, "&Chart")
        layout.addWidget(self.tabs, 1)

    @property
    def selected_view(self) -> ViewSpec | None:
        index = self.selector.currentIndex()
        return self._views[index] if 0 <= index < len(self._views) else None

    @property
    def views(self) -> tuple[ViewSpec, ...]:
        return self._views

    def set_views(
        self, views: tuple[ViewSpec, ...], *, display_ready: bool = False
    ) -> None:
        selected = self.selector.currentIndex() if display_ready else 0
        metric = self.metrics.currentData() if display_ready else None
        if not display_ready:
            self.details.setChecked(True)
        self._views = views
        self.selector.blockSignals(True)
        self.selector.clear()
        self.selector.addItems([view.title for view in views])
        self.selector.setCurrentIndex(selected if selected < len(views) else 0)
        self.selector.blockSignals(False)
        self._selected(self.selector.currentIndex())
        if metric is not None:
            self.metrics.setCurrentIndex(self.metrics.findData(metric))
        if not display_ready and self.temperature.currentText() != "K":
            self._temperature_selected(self.temperature.currentIndex())

    def _temperature_selected(self, index: int) -> None:
        if self._views:
            self.temperature_requested.emit(self._views, self.temperature.currentText())

    def _selected(self, index: int) -> None:
        view = self.selected_view
        self.table.set_view(view)
        self.metrics.blockSignals(True)
        self.metrics.clear()
        self.metrics.addItem("Default chart metrics", None)
        if view is not None:
            for metric in available_metrics(view):
                self.metrics.addItem(metric, metric)
        self.metrics.blockSignals(False)
        if view is None:
            self.plot.clear()
            self.notices.clear()
            return
        self.notices.setText(
            "\n".join(
                (
                    *(f"{tag.name}: {tag.value}" for tag in view.statuses),
                    *view.notices,
                )
            )
        )
        self._metric_selected(0)

    def _metric_selected(self, index: int) -> None:
        view = self.selected_view
        if view is not None:
            self.plot.clear()
            self.view_requested.emit(view, self.metrics.currentData())
