"""Bounded WebEngine failure context without capturing document contents."""

from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from time import monotonic

from PySide6.QtWebEngineCore import QWebEngineLoadingInfo

from cryoopt.gui.plot_view import PlotView


class BrowserEvents:
    def __init__(self, plot: PlotView) -> None:
        self.plot = plot
        self.started = monotonic()
        self.events: deque[str] = deque(maxlen=32)
        self.loads: deque[tuple[str, bool]] = deque(maxlen=32)
        plot.page.loadingChanged.connect(self._loading)
        plot.browser.loadFinished.connect(lambda ok: self.record("loadFinished", ok))
        plot.page.renderProcessTerminated.connect(
            lambda status, code: self.record("renderer_exit", status.name, code)
        )
        plot.requests.blocked.connect(lambda url: self.record("blocked", url))

    def record(self, kind: str, *values: object) -> None:
        fields = " ".join(repr(value)[:512] for value in values)
        self.events.append(f"{monotonic() - self.started:.4f}s {kind}: {fields}")

    def _loading(self, info: QWebEngineLoadingInfo) -> None:
        status = info.status()
        url = info.url().toString()
        self.record(
            "loading",
            status.name,
            url,
            info.errorDomain().name,
            info.errorCode(),
            info.errorString(),
        )
        if status != QWebEngineLoadingInfo.LoadStatus.LoadStartedStatus:
            self.loads.append(
                (
                    url,
                    status == QWebEngineLoadingInfo.LoadStatus.LoadSucceededStatus,
                )
            )

    @contextmanager
    def diagnose(self) -> Iterator[None]:
        try:
            yield
        except Exception as error:
            self.record(
                "failure_snapshot",
                f"visible={self.plot.isVisible()}",
                f"loading={self.plot.page.isLoading()}",
                f"lifecycle={self.plot.page.lifecycleState().name}",
                f"current_url={self.plot.browser.url().toString()}",
                f"chart_status={self.plot.status.text()}",
                f"retry_enabled={self.plot.retry.isEnabled()}",
            )
            error.add_note("Browser event history:\n" + "\n".join(self.events))
            raise
