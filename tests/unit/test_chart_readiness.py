from typing import cast

import pytest
from tests.unit._chart_readiness_fixture import LoadStatus, Url, event, plot_view


def test_readiness_requires_accepted_success_and_is_read_only() -> None:
    plot = plot_view()
    assert plot.loaded_document is None
    plot.load_owned_document("/owned/chart.html")
    assert plot.loaded_document is None
    plot._loading_changed(event(plot._current_url, LoadStatus.LoadSucceededStatus))
    token = plot.loaded_document
    assert token == (plot._load_generation, plot._current_url.toString())
    with pytest.raises(AttributeError):
        plot.loaded_document = token
    assert plot.status.setText.call_args.args == (
        "Chart document loaded. Use the Table tab for exact values.",
    )


@pytest.mark.parametrize("operation", ("load", "retry", "clear", "shutdown", "reload"))
def test_each_new_load_or_reset_invalidates_the_token(operation: str) -> None:
    plot = plot_view()
    plot.load_owned_document("/owned/chart.html")
    plot._loading_changed(event(plot._current_url, LoadStatus.LoadSucceededStatus))
    token = plot.loaded_document
    if operation == "load":
        plot.load_owned_document("/owned/chart.html")
    elif operation == "retry":
        plot._show_failure("failure")
        plot._retry()
    elif operation == "reload":
        plot._loading_changed(event(plot._current_url, LoadStatus.LoadStartedStatus))
    else:
        getattr(plot, operation)()
    assert plot.loaded_document is None
    assert plot._load_generation > token[0]


@pytest.mark.parametrize(
    "status", (LoadStatus.LoadFailedStatus, LoadStatus.LoadStoppedStatus)
)
def test_failed_load_and_same_url_retry_have_distinct_identity(status: str) -> None:
    plot = plot_view()
    plot.load_owned_document("/owned/chart.html")
    plot._loading_changed(event(plot._current_url, LoadStatus.LoadSucceededStatus))
    before = plot.loaded_document
    plot._loading_changed(event(plot._current_url, LoadStatus.LoadStartedStatus))
    plot._loading_changed(event(plot._current_url, status))
    assert plot.loaded_document is None
    plot._retry()
    plot._loading_changed(event(plot._current_url, LoadStatus.LoadSucceededStatus))
    retried = cast(tuple[int, str] | None, plot.loaded_document)
    assert retried is not None
    assert retried[0] > before[0]
    assert retried[1] == before[1]


def test_old_url_events_do_not_mark_superseding_document_loaded() -> None:
    plot = plot_view()
    plot.load_owned_document("/owned/old.html")
    old = plot._current_url
    plot.load_owned_document("/owned/new.html")
    plot._loading_changed(event(old, LoadStatus.LoadSucceededStatus))
    assert plot.loaded_document is None
    plot._loading_changed(event(plot._current_url, LoadStatus.LoadSucceededStatus))
    token = plot.loaded_document
    plot._loading_changed(event(old, LoadStatus.LoadFailedStatus))
    assert plot.loaded_document == token


def test_replacement_does_not_race_a_stop_or_blank_navigation() -> None:
    plot = plot_view()
    plot.load_owned_document("/owned/old.html")
    # The first navigation may still be provisional.
    plot.browser.url.return_value = Url()
    plot.clear()
    plot.browser.hide.assert_called_once()
    plot.browser.stop.assert_not_called()
    plot._clear_timer.start.assert_called_once()
    plot._clear_timer.stop.reset_mock()
    plot.load_owned_document("/owned/new.html")
    plot._clear_timer.stop.assert_called_once()
    assert plot.browser.load.call_args.args == (plot._current_url,)


def test_clear_and_shutdown_ignore_late_success() -> None:
    plot = plot_view()
    plot.load_owned_document("/owned/chart.html")
    pending = plot._current_url
    plot.clear()
    plot._loading_changed(event(pending, LoadStatus.LoadSucceededStatus))
    assert plot.loaded_document is None
    plot.shutdown()
    plot._loading_changed(event(pending, LoadStatus.LoadSucceededStatus))
    plot.load_owned_document("/owned/chart.html")
    assert plot.loaded_document is None


def test_renderer_exit_invalidates_loaded_document() -> None:
    plot = plot_view()
    plot.load_owned_document("/owned/chart.html")
    plot._loading_changed(event(plot._current_url, LoadStatus.LoadSucceededStatus))
    plot._renderer_terminated("crashed", 9)
    assert plot.loaded_document is None
    plot._loading_changed(
        event(Url.fromLocalFile("/owned/chart.html"), LoadStatus.LoadSucceededStatus)
    )
    assert plot.loaded_document is None
