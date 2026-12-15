"""A metric selection never relabels a chart retained from an earlier metric."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEngineLoadingInfo
from pytestqt.qtbot import QtBot

from cryoopt.application.analyze_project import analyze_project_bytes
from cryoopt.contracts.run import AnalysisRun
from cryoopt.gui.plot_documents import PlotDocuments
from cryoopt.gui.results_view import ResultsView
from cryoopt.visualization.run_views import run_views
from cryoopt.visualization.view_types import ViewSpec


@pytest.fixture
def result_panel(qtbot: QtBot) -> Iterator[tuple[ResultsView, PlotDocuments]]:
    panel = ResultsView()
    documents = PlotDocuments()
    panel.resize(1100, 800)
    with qtbot.waitExposed(panel, timeout=10000):
        panel.show()
    try:
        yield panel, documents
    finally:
        panel.close()
        with qtbot.waitSignal(panel.plot.disposed, timeout=10000):
            panel.plot.shutdown()
        panel.deleteLater()
        documents.close()


@pytest.fixture
def views(reference_bytes: bytes) -> tuple[ViewSpec, ...]:
    outcome = analyze_project_bytes(reference_bytes)
    assert isinstance(outcome, AnalysisRun)
    return run_views(outcome)


def _javascript(panel: ResultsView, qtbot: QtBot, script: str) -> object:
    values: list[object] = []
    panel.plot.page.runJavaScript(script, values.append)
    qtbot.waitUntil(lambda: bool(values), timeout=10000)
    return values[0]


def test_metric_change_clears_loaded_chart_before_undelivered_render(
    result_panel: tuple[ResultsView, PlotDocuments],
    qtbot: QtBot,
    views: tuple[ViewSpec, ...],
) -> None:
    panel, documents = result_panel
    stage = next(view for view in views if view.kind == "stage_budget")
    panel.set_views((stage,))
    panel.metrics.setCurrentIndex(1)
    previous_metric = panel.metrics.currentData()
    assert isinstance(previous_metric, str)
    panel.tabs.setCurrentWidget(panel.plot)
    path = documents.render(stage, metric_id=previous_metric)
    url = QUrl.fromLocalFile(path)
    with qtbot.waitSignal(
        panel.plot.page.loadingChanged,
        timeout=20000,
        check_params_cb=lambda info: (
            info.url() == url
            and info.status() == QWebEngineLoadingInfo.LoadStatus.LoadSucceededStatus
        ),
    ):
        panel.plot.load_owned_document(path)
    qtbot.waitUntil(
        lambda: (
            _javascript(
                panel,
                qtbot,
                "(() => { const graph = document.querySelector('.js-plotly-plot'); "
                "return Boolean(graph && graph.data && graph.data.length && "
                "graph.querySelector('.main-svg')); })()",
            )
            is True
        ),
        timeout=20000,
    )
    requested: list[tuple[object, object, bool]] = []

    def leave_render_pending(view: object, metric: object) -> None:
        cleared = (
            panel.plot._current_url.isEmpty()
            and panel.plot.page.allowed == QUrl("about:blank")
            and panel.plot.requests.allowed == QUrl("about:blank")
            and not panel.plot.retry.isEnabled()
        )
        requested.append((view, metric, cleared))

    panel.view_requested.connect(leave_render_pending)
    panel.metrics.setCurrentIndex(2)
    selected_metric = panel.metrics.currentData()
    assert isinstance(selected_metric, str) and selected_metric != previous_metric
    assert requested == [(stage, selected_metric, True)]
    qtbot.waitUntil(lambda: panel.plot.browser.url() == QUrl("about:blank"))
    assert (
        _javascript(panel, qtbot, "document.querySelector('.js-plotly-plot') === null")
        is True
    )
    assert panel.plot.status.text() == "No chart document loaded."
    assert panel.selected_view is panel.table.source_model.view is stage
    panel.tabs.setCurrentWidget(panel.table)
    assert panel.table.isVisible()
    model = panel.table.source_model
    assert model.rowCount() == len(stage.rows)
    assert model.columnCount() == len(stage.columns)
    for row_index, row in enumerate(stage.rows):
        for column_index, cell in enumerate(row.cells):
            assert model.data(model.index(row_index, column_index)) == cell.display_text


def test_chart_tab_requests_only_the_latest_table_selection(
    result_panel: tuple[ResultsView, PlotDocuments],
    views: tuple[ViewSpec, ...],
) -> None:
    panel, _ = result_panel
    stage = next(view for view in views if view.kind == "stage_budget")
    requests: list[tuple[object, object]] = []
    panel.view_requested.connect(lambda view, metric: requests.append((view, metric)))
    panel.set_views(views)
    panel.selector.setCurrentIndex(views.index(stage))
    panel.metrics.setCurrentIndex(1)
    metric = panel.metrics.currentData()
    assert isinstance(metric, str)
    assert requests == []
    panel.tabs.setCurrentWidget(panel.plot)
    assert requests == [(stage, metric)]
    panel.tabs.setCurrentWidget(panel.table)
    panel.tabs.setCurrentWidget(panel.plot)
    assert requests == [(stage, metric)]
    panel.set_views(views, display_ready=True)
    assert requests == [(stage, metric), (stage, metric)]
    panel.tabs.setCurrentWidget(panel.table)
    panel.metrics.setCurrentIndex(2)
    panel.set_views(())
    panel.tabs.setCurrentWidget(panel.plot)
    assert len(requests) == 2


def test_view_selection_clears_once_and_empty_view_still_clears(
    result_panel: tuple[ResultsView, PlotDocuments],
    views: tuple[ViewSpec, ...],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    panel, _ = result_panel
    panel.tabs.setCurrentWidget(panel.plot)
    calls: list[str] = []
    clear = panel.plot.clear

    def record_clear() -> None:
        calls.append("clear")
        clear()

    monkeypatch.setattr(panel.plot, "clear", record_clear)
    panel.view_requested.connect(lambda *_: calls.append("request"))
    panel.set_views(views)
    assert calls == ["clear", "request"]
    calls.clear()
    panel.selector.setCurrentIndex(1)
    assert calls == ["clear", "request"]
    calls.clear()
    panel.set_views(())
    assert calls == ["clear"]
    assert panel.selected_view is panel.table.source_model.view is None
    assert panel.plot._current_url.isEmpty()
