"""meso.watch inside Data Chat: a small browser tab. The web engine only
starts the first time the tab is opened (it costs memory and CPU, and the
game comes first), and keeps your sign-in between runs."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..config import app_dir
from ..i18n import tr

HOME = "https://meso.watch"


class WebTab(QWidget):
    def __init__(self, url: str = HOME, zoom: float = 0.8) -> None:
        super().__init__()
        self.url, self.zoom = url, zoom
        self.view = None
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(6)
        bar = QHBoxLayout()
        bar.setSpacing(4)
        self._btns = []
        for text, tip, fn in (("◀", tr("Back"), lambda: self.view and self.view.back()),
                              ("⟳", tr("Reload"), lambda: self.view and self.view.reload()),
                              ("⌂", "meso.watch", lambda: self.view and self.view.setUrl(QUrl(self.url))),
                              ("−", tr("Smaller"), lambda: self._zoom(-0.1)),
                              ("+", tr("Bigger"), lambda: self._zoom(0.1))):
            b = QPushButton(text, objectName="flat")
            b.setFixedWidth(34)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bar.addWidget(b)
        self.addr = QLabel(self.url, objectName="muted")
        self.addr.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bar.addWidget(self.addr, 1)
        ext = QPushButton(tr("Open in browser"), objectName="flat")
        ext.clicked.connect(lambda: QDesktopServices.openUrl(self.view.url() if self.view else QUrl(self.url)))
        bar.addWidget(ext)
        v.addLayout(bar)
        self.holder = QVBoxLayout()
        self.msg = QLabel(tr("Loading meso.watch…"), objectName="muted", alignment=Qt.AlignCenter)
        self.holder.addWidget(self.msg, 1)
        v.addLayout(self.holder, 1)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.view is None:
            self._start()

    def _start(self) -> None:
        try:
            from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
            from PySide6.QtWebEngineWidgets import QWebEngineView
        except Exception as e:                          # web engine missing from this install
            self.msg.setText(tr("The built-in browser isn't available here ({e}). Use Open in browser.", e=e))
            self.view = False
            return
        d = app_dir() / "web"
        d.mkdir(parents=True, exist_ok=True)
        # a named profile keeps cookies and sign-ins on disk between runs
        self.profile = QWebEngineProfile("datachat", self)
        self.profile.setPersistentStoragePath(str(d / "storage"))
        self.profile.setCachePath(str(d / "cache"))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
        self.view = QWebEngineView(self)
        self.view.setPage(QWebEnginePage(self.profile, self.view))
        self.view.setZoomFactor(self.zoom)
        self.view.urlChanged.connect(lambda u: self.addr.setText(u.toString()))
        self.msg.hide()
        self.holder.addWidget(self.view, 1)
        self.view.setUrl(QUrl(self.url))

    def _zoom(self, d: float) -> None:
        if self.view:
            self.zoom = max(0.4, min(2.0, round(self.zoom + d, 2)))
            self.view.setZoomFactor(self.zoom)
