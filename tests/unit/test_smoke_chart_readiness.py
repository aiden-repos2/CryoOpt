from types import SimpleNamespace

import pytest
from tests.unit._chart_readiness_fixture import smoke_workflow

TOKEN = (1, "chart.html")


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
    harness.save.assert_called_once_with("/disposable/output/interactive-chart.png")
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
