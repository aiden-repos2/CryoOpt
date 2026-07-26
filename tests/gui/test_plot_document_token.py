from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEngineLoadingInfo, QWebEnginePage
from pytestqt.qtbot import QtBot
from tests.gui.test_chart_loading import plot as plot

from cryoopt.gui.plot_view import PlotView


def test_actual_load_and_same_url_retry_receive_distinct_tokens(
    plot: PlotView, qtbot: QtBot, tmp_path: Path
) -> None:
    path = tmp_path / "chart.html"
    path.write_text("<!doctype html><title>Owned chart</title><p>Chart</p>")
    url = QUrl.fromLocalFile(str(path))

    def current_success(info: QWebEngineLoadingInfo) -> bool:
        return (
            info.url() == url
            and info.status() == QWebEngineLoadingInfo.LoadStatus.LoadSucceededStatus
        )

    assert plot.loaded_document is None
    with qtbot.waitSignal(
        plot.page.loadingChanged, timeout=20000, check_params_cb=current_success
    ):
        plot.load_owned_document(str(path))
        assert plot.loaded_document is None
    original = plot.loaded_document
    assert original is not None and original[1] == url.toString()
    plot._renderer_terminated(
        QWebEnginePage.RenderProcessTerminationStatus.CrashedTerminationStatus, 9
    )
    assert plot.loaded_document is None
    with qtbot.waitSignal(
        plot.page.loadingChanged, timeout=20000, check_params_cb=current_success
    ):
        plot.retry.click()
        assert plot.loaded_document is None
    retried = plot.loaded_document
    assert retried is not None and retried[0] > original[0]
    assert retried[1] == original[1]
    with qtbot.waitSignal(plot.browser.loadFinished, timeout=10000):
        plot.clear()
        assert plot.loaded_document is None
