from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from tests.unit._chart_readiness_fixture import smoke_workflow

from cryoopt.visualization.plotly_traces import plot_traces
from cryoopt.visualization.view_plot_data import available_metrics
from cryoopt.visualization.view_types import (
    DisplayCell,
    SourceRef,
    TableColumn,
    ViewKind,
    ViewRow,
    ViewSpec,
)

TOKEN = (1, "chart.html")


def _view(identity: str, kind: ViewKind, *, empty: bool = False) -> ViewSpec:
    cell = DisplayCell(
        identity + ":margin",
        SourceRef("source-file", "/margin_w"),
        1.0,
        "W",
        1.0,
        "W",
        "1 W",
    )
    return ViewSpec(
        identity,
        kind,
        "A title unrelated to chart selection",
        "source-file",
        "source-result",
        (TableColumn("margin_w", "Margin"),),
        () if empty else (ViewRow(identity, (cell,)),),
    )


@pytest.mark.parametrize("table_count", (1, 3))
def test_chart_selection_skips_numeric_summary_views(
    monkeypatch: pytest.MonkeyPatch, table_count: int
) -> None:
    harness = smoke_workflow()
    tables = tuple(_view(f"summary-{index}", "table") for index in range(table_count))
    graph = _view("stage-graph", "stage_budget")
    harness.workflow.window.results.views = (*tables, graph)
    projection = Mock(wraps=plot_traces)
    monkeypatch.setitem(
        harness.workflow._select_chart.__globals__, "plot_traces", projection
    )
    assert available_metrics(tables[0]) == ("margin_w",)
    harness.workflow._select_chart()
    projection.assert_called_once_with(graph, None)
    harness.workflow.window.results.selector.setCurrentIndex.assert_called_once_with(
        table_count
    )
    harness.workflow.window.results.tabs.setCurrentWidget.assert_called_once_with(
        harness.plot
    )
    assert harness.workflow.report["chart_view_id"] == graph.view_id


def test_chart_selection_skips_empty_and_nonplottable_graph_views() -> None:
    harness = smoke_workflow()
    harness.workflow.window.results.views = (
        _view("empty-graph", "heat_flow", empty=True),
        _view("no-default-metrics", "cable_trade"),
        _view("stage-graph", "stage_budget"),
    )
    harness.workflow._select_chart()
    harness.workflow.window.results.selector.setCurrentIndex.assert_called_once_with(2)
    assert harness.workflow.report["chart_view_id"] == "stage-graph"


@pytest.mark.parametrize(
    "views",
    (
        (),
        (_view("summary", "table"),),
        (_view("empty-graph", "heat_flow", empty=True),),
        (_view("no-default-metrics", "cable_trade"),),
    ),
)
def test_chart_selection_fails_clearly_without_a_graph(
    views: tuple[ViewSpec, ...],
) -> None:
    harness = smoke_workflow()
    harness.workflow.window.results.views = views
    with pytest.raises(ValueError, match="requires a nonempty plotted result view"):
        harness.workflow._select_chart()
    harness.workflow.window.results.selector.setCurrentIndex.assert_not_called()
    harness.workflow.window.results.tabs.setCurrentWidget.assert_not_called()
    assert "chart_view_id" not in harness.workflow.report


def test_dom_ready_while_loading_cannot_trigger_capture() -> None:
    harness = smoke_workflow()
    harness.workflow._probe_chart()
    for callback in harness.callbacks:
        callback(True)
    harness.workflow._start_outputs()
    assert not harness.workflow.chart_ready
    harness.save.assert_not_called()
    harness.start.assert_not_called()


def test_current_load_success_still_requires_actual_chart_probe() -> None:
    harness = smoke_workflow()
    harness.plot.loaded_document = TOKEN
    harness.workflow._probe_chart()
    harness.callbacks.pop()(False)
    harness.workflow._start_outputs()
    harness.save.assert_not_called()
    harness.workflow._probe_chart()
    harness.callbacks.pop()(True)
    assert harness.workflow.chart_ready
    harness.workflow._start_outputs()
    harness.save.assert_called_once_with(
        str(harness.workflow.output / "interactive-chart.png")
    )
    harness.start.assert_called_once()
    assert harness.workflow.report["chart_document_loaded"] is True
    assert harness.workflow.phase == "outputs"
    assert "typeof Plotly === 'object'" in harness.scripts[0]
    assert (
        "document.querySelector('.js-plotly-plot').data.length > 0"
        in harness.scripts[0]
    )
    assert (
        "document.querySelectorAll('#source-table tbody tr').length > 0"
        in harness.scripts[0]
    )


@pytest.mark.parametrize("replacement", (None, (2, TOKEN[1]), (2, "other.html")))
def test_stale_probe_cannot_satisfy_retry_or_replacement(
    replacement: tuple[int, str] | None,
) -> None:
    harness = smoke_workflow()
    harness.plot.loaded_document = TOKEN
    harness.workflow._probe_chart()
    harness.plot.loaded_document = replacement
    harness.callbacks.pop()(True)
    harness.workflow._start_outputs()
    assert not harness.workflow.chart_ready
    harness.save.assert_not_called()


def test_capture_rechecks_token_after_probe_success() -> None:
    harness = smoke_workflow()
    harness.plot.loaded_document = TOKEN
    harness.workflow._probe_chart()
    harness.callbacks.pop()(True)
    harness.plot.loaded_document = (2, TOKEN[1])
    harness.workflow._start_outputs()
    harness.save.assert_not_called()
    assert not harness.workflow.chart_ready


def test_only_one_probe_is_pending_and_new_token_gets_fresh_probe() -> None:
    harness = smoke_workflow()
    harness.plot.loaded_document = TOKEN
    harness.workflow._probe_chart()
    harness.workflow._probe_chart()
    assert len(harness.callbacks) == 1
    harness.plot.loaded_document = (2, TOKEN[1])
    harness.workflow._probe_chart()
    assert len(harness.callbacks) == 1
    harness.callbacks.pop()(True)
    harness.workflow._probe_chart()
    assert len(harness.callbacks) == 1
    harness.callbacks.pop()(True)
    harness.workflow._start_outputs()
    harness.save.assert_called_once()


def test_callback_after_close_does_not_access_qt_objects() -> None:
    harness = smoke_workflow()
    harness.plot.loaded_document = TOKEN
    harness.workflow._probe_chart()
    harness.workflow.phase = "closing"
    harness.workflow.window = SimpleNamespace()
    harness.callbacks.pop()(True)
    assert not harness.workflow.probe_pending
    assert not harness.workflow.chart_ready
