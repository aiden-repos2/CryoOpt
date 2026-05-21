"""Offline-only WebEngine surface for application-owned Plotly documents."""

from PySide6.QtCore import QUrl, Signal
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget


class _LocalRequests(QWebEngineUrlRequestInterceptor):
    blocked = Signal(str)

    def __init__(self, parent: QWebEngineProfile) -> None:
        super().__init__(parent)
        self.allowed = QUrl()

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        url = info.requestUrl()
        if url != self.allowed and url.scheme() not in {"data", "about"}:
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
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.profile = QWebEngineProfile(self)
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies
        )
        self.profile.downloadRequested.connect(lambda download: download.cancel())
        self.requests = _LocalRequests(self.profile)
        self.profile.setUrlRequestInterceptor(self.requests)
        self.browser = QWebEngineView(self)
        self.browser.setAccessibleName(
            "Interactive chart; exact values are in the Table tab"
        )
        self.page = _LocalPage(self.profile, self.browser)
        self.page.permissionRequested.connect(lambda permission: permission.deny())
        self.browser.setPage(self.page)
        for attribute in (
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
            QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls,
            QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows,
            QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard,
        ):
            self.page.settings().setAttribute(attribute, False)
        layout.addWidget(self.browser)

    def shutdown(self) -> None:
        if self._disposing:
            return
        self._disposing = True
        self.browser.stop()
        self.profile.setParent(None)
        self.profile.destroyed.connect(self.disposed)
        self.page.destroyed.connect(self.profile.deleteLater)
        self.page.deleteLater()

    def load_owned_document(self, absolute_path: str) -> None:
        url = QUrl.fromLocalFile(absolute_path)
        self.page.allowed = url
        self.requests.allowed = url
        self.browser.load(url)

    def clear(self) -> None:
        self.page.allowed = QUrl("about:blank")
        self.requests.allowed = QUrl("about:blank")
        self.browser.load(QUrl("about:blank"))
