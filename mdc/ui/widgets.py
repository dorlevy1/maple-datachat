"""Small shared widgets and the background loader for game data + icons."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

from .. import gamedata


def panel() -> QFrame:
    f = QFrame(objectName="panel")
    return f


def chip(caption: str) -> tuple[QFrame, QLabel, QLabel]:
    """Small stat tile: caption, big value, small sub line."""
    f = QFrame(objectName="chip")
    v = QVBoxLayout(f)
    v.setContentsMargins(8, 5, 8, 6)
    v.setSpacing(0)
    cap = QLabel(caption.upper(), objectName="cap")
    val = QLabel("–", objectName="big")
    sub = QLabel("", objectName="sub")
    for w in (cap, val, sub):
        v.addWidget(w)
    return f, val, sub


class DataLoader(QObject):
    """Loads OSMS game data off the UI thread: cached copy first (instant),
    then checks for updates, then fetches monster icons."""
    loaded = Signal(object)      # GameData
    icon = Signal(int, str)      # mob id, local path

    def __init__(self) -> None:
        super().__init__()
        self.gd: gamedata.GameData | None = None

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        gd = gamedata.GameData()
        if gd.ok:
            self.gd = gd
            self.loaded.emit(gd)
        from .. import drops
        if gamedata.update() or drops.update() or not gd.ok:
            gd = gamedata.GameData()
            self.gd = gd
            self.loaded.emit(gd)
        for m in list(gd.mobs.values()):
            p = gamedata.image_path(m.get("icon_url", ""))
            if p:
                self.icon.emit(m["id"], str(p))
        # MeowDB's community drop lists, refreshed weekly in the background (slow on purpose)
        if drops.update_meowdb(gd.mobs.keys()):
            gd = gamedata.GameData()
            self.gd = gd
            self.loaded.emit(gd)


_pix_cache: dict[str, QPixmap] = {}


def pixmap(path: str, size: int) -> QPixmap:
    key = f"{path}@{size}"
    if key not in _pix_cache:
        pm = QPixmap(path)
        if not pm.isNull():
            pm = pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        _pix_cache[key] = pm
    return _pix_cache[key]


def icon(path: str) -> QIcon:
    return QIcon(pixmap(path, 32))


class NavTabs(QFrame):
    """Tabs drawn as one orange strip of buttons over a cream page.
    Replaces QTabWidget, whose native tab shapes render unevenly on Windows."""

    def __init__(self) -> None:
        from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QStackedWidget
        super().__init__(objectName="tabs")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.strip = QFrame(objectName="tabstrip")
        self.row = QHBoxLayout(self.strip)
        self.row.setContentsMargins(6, 6, 6, 6)
        self.row.setSpacing(4)
        self.stack = QStackedWidget(objectName="tabpage")
        v.addWidget(self.strip)
        v.addWidget(self.stack, 1)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.group.idClicked.connect(self.stack.setCurrentIndex)

    def addTab(self, w, label: str) -> int:
        from PySide6.QtWidgets import QPushButton, QSizePolicy
        i = self.stack.addWidget(w)
        b = QPushButton(label, objectName="tab", checkable=True)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        b.setCursor(Qt.PointingHandCursor)
        self.group.addButton(b, i)
        self.row.addWidget(b)
        if i == 0:
            b.setChecked(True)
        return i

    def setCurrentIndex(self, i: int) -> None:
        self.group.button(i).setChecked(True)
        self.stack.setCurrentIndex(i)


class Stepper(QFrame):
    """Number field in the MesoWatch look: [-] 25 [+] in a cream pill.
    Drop-in for QSpinBox (value, setValue, valueChanged). Click the number
    to type it, or use the mouse wheel."""
    from PySide6.QtCore import Signal as _Signal
    valueChanged = _Signal(int)

    def __init__(self, minimum: int = 0, maximum: int = 99, value: int = 0, prefix: str = "") -> None:
        from PySide6.QtGui import QIntValidator
        from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton
        super().__init__(objectName="stepper")
        self.setFixedHeight(36)
        self._min, self._max, self._v, self._prefix = minimum, maximum, value, prefix
        h = QHBoxLayout(self)
        h.setContentsMargins(3, 3, 3, 3)
        h.setSpacing(4)
        self.minus = QPushButton("−", objectName="stepbtn")
        self.plus = QPushButton("+", objectName="stepbtn")
        for b in (self.minus, self.plus):
            b.setFixedSize(26, 26)
            b.setCursor(Qt.PointingHandCursor)
            b.setAutoRepeat(True)
            b.setAutoRepeatDelay(350)
            b.setAutoRepeatInterval(60)
        self.edit = QLineEdit(objectName="stepval", alignment=Qt.AlignCenter)
        self.edit.setValidator(QIntValidator(minimum, maximum, self))
        self.edit.setFixedWidth(max(44, 14 * len(str(maximum)) + 16 + 9 * len(prefix)))
        self.minus.clicked.connect(lambda: self.setValue(self._v - 1))
        self.plus.clicked.connect(lambda: self.setValue(self._v + 1))
        self.edit.editingFinished.connect(self._typed)
        h.addWidget(self.minus)
        h.addWidget(self.edit)
        h.addWidget(self.plus)
        self._show()

    def value(self) -> int:
        return self._v

    def setValue(self, v: int) -> None:
        v = max(self._min, min(self._max, int(v)))
        changed = v != self._v
        self._v = v
        self._show()
        if changed and not self.signalsBlocked():
            self.valueChanged.emit(v)

    def _typed(self) -> None:
        t = self.edit.text().replace(self._prefix, "").strip()
        self.setValue(int(t) if t.isdigit() else self._v)

    def _show(self) -> None:
        self.edit.setText(f"{self._prefix}{self._v}")
        self.minus.setEnabled(self._v > self._min)
        self.plus.setEnabled(self._v < self._max)

    def wheelEvent(self, e) -> None:
        self.setValue(self._v + (1 if e.angleDelta().y() > 0 else -1))


class AsyncIcon(QLabel):
    """A game image that downloads in the background the first time."""

    def __init__(self, url: str, size: int = 32) -> None:
        super().__init__()
        self.url, self.size_ = url, size
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        if not self._try() and url:
            from .mapview import loader
            loader().done.connect(self._loaded)
            loader().fetch(url)

    def _try(self) -> bool:
        p = gamedata.cached_image(self.url)
        if p:
            self.setPixmap(pixmap(str(p), self.size_))
            return True
        return False

    def _loaded(self, url: str) -> None:
        if url == self.url:
            self._try()


class Clickable(QFrame):
    """A frame that acts like a button (keyboard focus + Enter/Space too)."""
    from PySide6.QtCore import Signal as _Signal
    clicked = _Signal()

    def __init__(self, name: str = "tile") -> None:
        super().__init__(objectName=name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)
