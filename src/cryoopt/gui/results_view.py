"""Desktop result status, view selection and its accessible source table."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cryoopt.gui.plot_view import PlotView
from cryoopt.gui.presented_result import PresentedResult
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
        self._chart_pending = False
        self._result: PresentedResult | None = None
        self._reserve_dialog: QDialog | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        selection = QHBoxLayout()
        headline_font = QFont()
        headline_font.setBold(True)
        self.headline = QLabel("Feasible")
        self.reserve_button = QPushButton("Feasible *")
        self.reserve_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.reserve_button.setAccessibleName("Feasible, cooling reserve target missed")
        reserve_help = "Open the cooling reserve details."
        self.reserve_button.setAccessibleDescription(reserve_help)
        self.reserve_button.setToolTip(reserve_help)
        self.reserve_button.clicked.connect(self._show_reserve_details)
        for control in (self.headline, self.reserve_button):
            control.setFont(headline_font)
            selection.addWidget(control)
            control.hide()
        self.selector = QComboBox()
        self.selector.setAccessibleName("Result view")
        self.selector.currentIndexChanged.connect(self._selected)
        selection.addWidget(self.selector, 1)
        self.details = QCheckBox("Show details")
        self.details.setAccessibleName("Show complete result status and source details")
        self.details.setChecked(True)
        selection.addWidget(self.details)
        layout.addLayout(selection)
        self.status = QLabel("No analysis result.")
        self.status.setWordWrap(True)
        self.status.setAccessibleDescription("Result status and source identity")
        self.notices = QLabel()
        self.notices.setWordWrap(True)
        self.notices.setAccessibleDescription("View limitations and status")
        self.summary = ResultMetadata(self.status, self.notices)
        self.details.toggled.connect(self.summary.setVisible)
        layout.addWidget(self.summary)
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
        self.tabs.currentChanged.connect(self._request_visible_chart)
        layout.addWidget(self.tabs, 1)

    @property
    def selected_view(self) -> ViewSpec | None:
        index = self.selector.currentIndex()
        return self._views[index] if 0 <= index < len(self._views) else None

    @property
    def views(self) -> tuple[ViewSpec, ...]:
        return self._views

    def set_result(self, result: PresentedResult | None) -> None:
        if self._reserve_dialog is not None:
            self._reserve_dialog.reject()
        self._result = result
        self.set_result_current(result is not None)
        self.set_views(result.views if result is not None else ())

    def set_result_current(self, current: bool) -> None:
        if not current and self._reserve_dialog is not None:
            self._reserve_dialog.reject()
        result = self._result
        status = result.status if result is not None else "No result."
        self.status.setText(
            ("CURRENT\n" if current else "STALE / no current result\n") + status
        )
        feasible = current and result is not None and result.capacity_feasible
        reserve_missed = result is not None and bool(result.reserve_details)
        self.headline.setVisible(feasible and not reserve_missed)
        self.reserve_button.setVisible(feasible and reserve_missed)

    def _show_reserve_details(self) -> None:
        if (
            self._reserve_dialog is not None
            or self._result is None
            or not self._result.reserve_details
        ):
            return
        dialog = QDialog(self)
        dialog.setObjectName("cooling-reserve-details")
        dialog.setWindowTitle("Cooling reserve details")
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.resize(500, 260)
        layout = QVBoxLayout(dialog)
        breakdown = QPlainTextEdit(self._result.reserve_details)
        breakdown.setObjectName("cooling-reserve-breakdown")
        breakdown.setAccessibleName("Cooling reserve breakdown")
        breakdown.setReadOnly(True)
        breakdown.setTabChangesFocus(True)
        layout.addWidget(breakdown)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.finished.connect(self._reserve_details_closed)
        self._reserve_dialog = dialog
        dialog.open()

    def _reserve_details_closed(self) -> None:
        self._reserve_dialog = None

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
        self._selected(self.selector.currentIndex(), metric=metric)
        if not display_ready and self.temperature.currentText() != "K":
            self._temperature_selected(self.temperature.currentIndex())

    def _temperature_selected(self, index: int) -> None:
        if self._views:
            self.temperature_requested.emit(self._views, self.temperature.currentText())

    def _selected(self, index: int, *, metric: str | None = None) -> None:
        view = self.selected_view
        self.table.set_view(view)
        self.metrics.blockSignals(True)
        self.metrics.clear()
        self.metrics.addItem("Default chart metrics", None)
        if view is not None:
            for name in available_metrics(view):
                self.metrics.addItem(name, name)
            if metric is not None:
                self.metrics.setCurrentIndex(max(0, self.metrics.findData(metric)))
        self.metrics.blockSignals(False)
        if view is None:
            self._chart_pending = False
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
        self.plot.clear()
        self._chart_pending = True
        self._request_visible_chart()

    def _request_visible_chart(self) -> None:
        if not self._chart_pending or self.tabs.currentWidget() is not self.plot:
            return
        self._chart_pending = False
        view = self.selected_view
        if view is not None:
            self.view_requested.emit(view, self.metrics.currentData())
