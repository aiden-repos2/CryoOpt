"""Offline-only WebEngine surface for application-owned Plotly documents."""

from PySide6.QtCore import QDir, Qt, QTimer, QUrl, Signal
from PySide6.QtWebEngineCore import (
    QWebEngineLoadingInfo,
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class _LocalRequests(QWebEngineUrlRequestInterceptor):
    blocked = Signal(str)

    def __init__(self, parent: QWebEngineProfile) -> None:
        super().__init__(parent)
        self.allowed = QUrl()

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        url = info.requestUrl()
        target = QUrl(url.toString().split("#", 1)[0])
        if target != self.allowed and url.scheme() not in {"data", "about"}:
            info.block(True)
            self.blocked.emit(url.toString())


class _LocalPage(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile, parent: QWidget) -> None:
        super().__init__(profile, parent)
        self.allowed = QUrl()

    def acceptNavigationRequest(
        self,
        url: QUrl | str,
        type: QWebEnginePage.NavigationType,
        isMainFrame: bool,
    ) -> bool:
        target = QUrl(QUrl(url).toString().split("#", 1)[0])
        return target == self.allowed or target == QUrl("about:blank")


class PlotView(QWidget):
    disposed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._disposing = False
        self._current_url = QUrl()
        self._loading = False
        self._load_generation = 0
        self._loaded_document: tuple[int, str] | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel("No chart document loaded.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.status.setAccessibleDescription("Chart loading status")
        self.retry = QPushButton("Retry chart")
        self.retry.setAccessibleName("Retry loading the current chart")
        self.retry.setEnabled(False)
        self.retry.clicked.connect(self._retry)
        feedback = QHBoxLayout()
        feedback.addWidget(self.status, 1)
        feedback.addWidget(self.retry)
        layout.addLayout(feedback)
        self.profile = QWebEngineProfile(self)
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies
        )
        self.profile.downloadRequested.connect(lambda download: download.cancel())
        self.requests = _LocalRequests(self.profile)
        self.profile.setUrlRequestInterceptor(self.requests)
        self.browser = QWebEngineView(self)
        self._clear_timer = QTimer(self)
        self._clear_timer.setSingleShot(True)
        self._clear_timer.timeout.connect(
            lambda: self.browser.load(QUrl("about:blank"))
        )
        self.browser.setAccessibleName(
            "Interactive chart; exact values are in the Table tab"
        )
        self.page = _LocalPage(self.profile, self.browser)
        self.page.permissionRequested.connect(lambda permission: permission.deny())
        self.browser.setPage(self.page)
        self.page.loadingChanged.connect(self._loading_changed)
        self.page.renderProcessTerminated.connect(self._renderer_terminated)
        for attribute in (
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,
            QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows,
            QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard,
        ):
            self.page.settings().setAttribute(attribute, False)
        layout.addWidget(self.browser, 1)

    @property
    def loaded_document(self) -> tuple[int, str] | None:
        return self._loaded_document

    def _invalidate_document(self) -> None:
        self._load_generation += 1
        self._loaded_document = None

    def shutdown(self) -> None:
        if self._disposing:
            return
        self._disposing = True
        self._clear_timer.stop()
        self._invalidate_document()
        self._current_url = QUrl()
        self._loading = False
        self.retry.setEnabled(False)
        self.browser.stop()
        self.profile.setParent(None)
        self.profile.destroyed.connect(self.disposed)
        self.page.destroyed.connect(self.profile.deleteLater)
        self.page.deleteLater()

    def load_owned_document(self, absolute_path: str) -> None:
        if self._disposing:
            return
        url = QUrl.fromLocalFile(absolute_path)
        if (
            not QDir.isAbsolutePath(absolute_path)
            or not url.isLocalFile()
            or url.host()
        ):
            raise ValueError("Chart document must be an absolute local file path.")
        self._current_url = url
        self.page.allowed = url
        self.requests.allowed = url
        self._load_current()

    def clear(self) -> None:
        if self._disposing:
            return
        had_chart = self._current_url.isLocalFile()
        self._invalidate_document()
        self._current_url = QUrl()
        self._loading = False
        self.status.setText("No chart document loaded.")
        self.retry.setEnabled(False)
        self.page.allowed = QUrl("about:blank")
        self.requests.allowed = QUrl("about:blank")
        # Hide the stale chart now. Let the replacement or blank navigation
        # supersede the old load, so a queued stop cannot cancel the new chart.
        self.browser.hide()
        if had_chart:
            self._clear_timer.start(250)

    def _load_current(self) -> None:
        self._clear_timer.stop()
        # A superseding navigation can finish without a separate start signal.
        self._invalidate_document()
        self._loading = True
        self.status.setText(
            "Loading chart document. Use the Table tab for exact values."
        )
        self.retry.setEnabled(False)
        self.browser.load(self._current_url)
        self.browser.show()

    def _retry(self) -> None:
        if (
            self._disposing
            or not self.retry.isEnabled()
            or not self._current_url.isLocalFile()
            or self.page.allowed != self._current_url
            or self.requests.allowed != self._current_url
        ):
            return
        self._load_current()

    def _loading_changed(self, info: QWebEngineLoadingInfo) -> None:
        if self._disposing or self._current_url.isEmpty():
            return
        target = QUrl(info.url().toString().split("#", 1)[0])
        if target != self._current_url:
            return
        status = info.status()
        if status == QWebEngineLoadingInfo.LoadStatus.LoadStartedStatus:
            if not self._loading:
                self._invalidate_document()
            self._loading = True
            self.status.setText(
                "Loading chart document. Use the Table tab for exact values."
            )
            self.retry.setEnabled(False)
            return
        if not self._loading:
            return
        if status == QWebEngineLoadingInfo.LoadStatus.LoadSucceededStatus:
            self._loading = False
            self._loaded_document = (
                self._load_generation,
                self._current_url.toString(),
            )
            self.status.setText(
                "Chart document loaded. Use the Table tab for exact values."
            )
            self.retry.setEnabled(False)
        elif status in (
            QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus,
            QWebEngineLoadingInfo.LoadStatus.LoadStoppedStatus,
        ):
            self._show_failure(f"Chart could not load (error {info.errorCode()}).")

    def _renderer_terminated(
        self, status: QWebEnginePage.RenderProcessTerminationStatus, exit_code: int
    ) -> None:
        if self._disposing or self._current_url.isEmpty():
            return
        current = QUrl(self.page.url().toString().split("#", 1)[0])
        requested = QUrl(self.page.requestedUrl().toString().split("#", 1)[0])
        if self._current_url not in (current, requested):
            return
        self._show_failure(f"Chart display stopped (exit code {exit_code}).")

    def _show_failure(self, message: str) -> None:
        self._loading = False
        self._loaded_document = None
        self.status.setText(f"{message} Use the Table tab for exact values.")
        self.retry.setEnabled(True)
