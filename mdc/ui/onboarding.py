"""Setup without a full-screen takeover: a small window walks you through
each region. You crop it with Windows' own snipping (Win+Shift+S, or the
Crop button), the crop lands on the clipboard, and we find where it sits
in the game window by matching it against recent captures. Then we check
the crop reads right and move on by ourselves."""
from __future__ import annotations

import threading
import time
from collections import deque

import cv2
import numpy as np
from PySide6.QtCore import QObject, QPoint, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .. import minimap, parsers
from ..capture import Grabber, exclude_from_capture, find_game_window
from ..config import REGION_NAMES, REQUIRED_REGIONS, Config, Region
from ..locate import locate
from ..i18n import is_rtl, tr
from . import theme as T

TIPS = {
    "chat": "Crop the chat line(s) with the messages, not the tabs or the input line. It can stay at one line: "
            "every message passes through it and Data Chat keeps them all.",
    "level": "Crop the LV badge with your level at the left of the bottom bar, e.g. LV. 41.",
    "pickups": "Crop the empty area on the right where 'You gained EXP / mesos / an item' messages pop up. "
               "Make it tall: a few messages stack there.",
    "expbar": "Crop just the EXP text on the bottom bar, e.g. EXP. 15,712 [33.28%], with a little margin.",
    "minimap": "Open the minimap fully (press + on it) and crop the map picture, without its title bar.",
    "mapname": "Crop the map's name at the top of the minimap. Leave room for long names.",
    "channel": "If your channel number is shown somewhere, crop it. Otherwise skip.",
}
SHORT = {"chat": "chat", "pickups": "pickup messages", "expbar": "EXP bar", "level": "level", "minimap": "minimap",
         "mapname": "map name", "channel": "channel"}


def qimage_to_bgr(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    arr = np.frombuffer(img.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)[:, :w * 3]
    return cv2.cvtColor(arr.reshape(h, w, 3), cv2.COLOR_RGB2BGR).copy()


def bgr_to_pixmap(img: np.ndarray, max_w: int, max_h: int) -> QPixmap:
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    q = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(q).scaled(max_w, max_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class _Checker(QObject):
    """Reads the crop off the UI thread (OCR takes a moment the first time)."""
    done = Signal(str, bool, str)     # region, ok, message

    def __init__(self) -> None:
        super().__init__()
        self._ocr = None

    def check(self, name: str, crop: np.ndarray) -> None:
        threading.Thread(target=self._run, args=(name, crop), daemon=True).start()

    def _run(self, name: str, crop: np.ndarray) -> None:
        try:
            ok, msg = self._validate(name, crop)
        except Exception as e:     # never block setup on a check
            ok, msg = True, tr("Saved (couldn't check it: {e})", e=e)
        self.done.emit(name, ok, msg)

    def _text(self, crop: np.ndarray, upscale: float = 2.0) -> list[str]:
        if self._ocr is None:
            from ..ocr import Ocr
            self._ocr = Ocr(threads=2)
        return [l.text for l in self._ocr.read_lines(crop, upscale=upscale)]

    def _validate(self, name: str, crop: np.ndarray) -> tuple[bool, str]:
        if name == "minimap":
            n = minimap.count_players(crop)
            return True, tr("Minimap found · {n} other players on it right now", n=n)
        if name == "pickups":
            rows = self._text(crop) if crop.size < 2_500_000 else []
            hit = next((r for r in rows if parsers.parse_pickup(r)), None)
            return True, tr("Read a pickup: “{v}”", v=hit) if hit else tr("Saved. Mesos, EXP and drops will be read from here.")
        lines = self._text(crop)
        joined = " ".join(lines)
        if name == "expbar":
            bar = parsers.parse_expbar(joined)
            if bar:
                return True, tr("Reads EXP {e} ({p}%)", e=f"{bar.exp:,}", p=f"{bar.pct:.2f}")
            return False, tr("Couldn't read EXP numbers here (saw “{v}”). Crop the EXP. 12,345 [12.34%] text.",
                             v=joined[:40])
        if name == "chat":
            if lines:
                return True, tr("Reads {n} lines, e.g. “{v}”", n=len(lines), v=lines[-1][:40])
            return False, tr("No text found. Crop the part of the chat box with messages in it.")
        if name == "level":
            from ..ocr import read_level
            lv = read_level(self._ocr, crop)
            return (True, tr("Reads level {n}", n=lv)) if lv else \
                (False, tr("No level found here (saw “{v}”). Crop the LV. 41 badge.", v=joined[:30]))
        if name == "channel":
            ch = parsers.parse_channel(joined)
            return (True, tr("Channel {v}", v=ch)) if ch else (False, tr("No channel number found (saw “{v}”)", v=joined[:30]))
        if name == "mapname":
            return (True, tr("Map: {v}", v=joined)) if joined else (False, tr("No map name found here."))
        return True, tr("Saved")


class Onboarding(QWidget):
    finished = Signal(bool)

    def __init__(self, cfg: Config) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Data Chat setup")
        self.cfg = cfg
        self.order = list(REGION_NAMES)
        self.found: dict[str, Region] = dict(cfg.regions)
        self.idx = 0
        self.frames: deque[np.ndarray] = deque(maxlen=14)
        self.origin = (0, 0)
        self.grabber = Grabber()
        self.checker = _Checker()
        self.checker.done.connect(self._checked)
        self._drag: QPoint | None = None
        self._waiting_since = 0.0
        self._last_clip_key = None

        root = QWidget(self, objectName="root")
        root.setStyleSheet(T.QSS)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        card = QFrame(objectName="panel")
        c = QVBoxLayout(card)
        c.setContentsMargins(14, 12, 14, 14)
        c.setSpacing(8)
        top = QHBoxLayout()
        self.step = QLabel("", objectName="cap")
        top.addWidget(self.step)
        top.addStretch(1)
        self.lang_btns = {}
        for code, label in (("en", "EN"), ("he", "עב")):
            b = QPushButton(label, objectName="seg", checkable=True)
            b.setFixedWidth(42)
            b.setToolTip("English" if code == "en" else "עברית")
            b.clicked.connect(lambda _=False, c=code: self._switch_lang(c))
            self.lang_btns[code] = b
            top.addWidget(b)
        close = QPushButton("✕", objectName="flat")
        close.setFixedWidth(34)
        close.setToolTip(tr("Close setup"))
        close.clicked.connect(lambda: self._finish(False))
        top.addWidget(close)
        c.addLayout(top)
        self.dots = QHBoxLayout()
        self.dots.setSpacing(4)
        c.addLayout(self.dots)
        self.title = QLabel("", objectName="title", wordWrap=True)
        c.addWidget(self.title)
        self.tip = QLabel("", wordWrap=True)
        c.addWidget(self.tip)
        keys = QLabel(tr("Press <b>Win + Shift + S</b> in the game and drag a box around it, or use the button. "
                         "That's all: it's picked up by itself."), wordWrap=True)
        keys.setStyleSheet(f"background:{T.CREAM}; border:2px dashed {T.WOOD}; border-radius:10px; padding:8px;")
        c.addWidget(keys)
        self.keys = keys
        self.close_btn = close
        self.preview = QLabel(alignment=Qt.AlignCenter)
        self.preview.setMinimumHeight(90)
        self.preview.setStyleSheet(f"background:#1d2230; border:2px solid {T.WOOD}; border-radius:10px; color:{T.CREAM};")
        c.addWidget(self.preview)
        self.status = QLabel("", wordWrap=True)
        self.status.setStyleSheet("font-weight:800;")
        c.addWidget(self.status)
        row = QHBoxLayout()
        self.back = QPushButton(tr("Back"), objectName="flat")
        self.back.clicked.connect(self._back)
        self.skip = QPushButton(tr("Skip"), objectName="flat")
        self.skip.clicked.connect(self._skip)
        self.keep = QPushButton(tr("Keep current"), objectName="flat")
        self.keep.setToolTip(tr("Use the area you set up last time"))
        self.keep.clicked.connect(self._next)
        self.crop = QPushButton(tr("✂  Crop now"))
        self.crop.setMinimumHeight(36)
        self.crop.clicked.connect(self._crop_clicked)
        row.addWidget(self.back)
        row.addWidget(self.skip)
        row.addWidget(self.keep)
        row.addWidget(self.crop, 1)
        c.addLayout(row)
        v.addWidget(card)
        foot = QLabel(tr("Drag this window anywhere so it doesn't cover what you crop."), objectName="muted",
                      alignment=Qt.AlignCenter, wordWrap=True)
        v.addWidget(foot)
        self.foot = foot
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self.resize(400, 460)

        QGuiApplication.clipboard().dataChanged.connect(self._clipboard)
        self.buffer_timer = QTimer(self, interval=1000, timeout=self._capture)
        self.buffer_timer.start()
        self._capture()
        self._place()
        self._retranslate()
        QTimer.singleShot(0, lambda: exclude_from_capture(self))

    # ---------------------------------------------------------------- captures
    def _capture(self) -> None:
        """Keep the last ~14 s of the game window: Win+Shift+S freezes the
        screen when you press it, so the crop matches a capture from then."""
        win = find_game_window(self.cfg.window_title)
        try:
            if win:
                self.origin = (win.left, win.top)
            self.frames.append(self.grabber.grab_full(win))
        except Exception:
            pass

    def _place(self) -> None:
        win = find_game_window(self.cfg.window_title)
        scr = self.screen().availableGeometry()
        if win:
            s = QGuiApplication.screenAt(QPoint(win.left + win.width // 2, win.top + 10))
            if s:
                scr = s.availableGeometry()
        self.move(scr.right() - self.width() - 24, scr.top() + 80)

    # ---------------------------------------------------------------- steps
    def _render(self) -> None:
        while self.dots.count():
            it = self.dots.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for i, k in enumerate(self.order):
            d = QFrame()
            d.setFixedHeight(6)
            color = T.UP if k in self.found and i != self.idx else T.ORANGE if i == self.idx else "#e5c999"
            d.setStyleSheet(f"background:{color}; border-radius:3px;")
            self.dots.addWidget(d)
        if self.idx >= len(self.order):
            self._summary()
            return
        key = self.order[self.idx]
        opt = "" if key in REQUIRED_REGIONS else tr(" · optional")
        self.step.setText(tr("SETUP {i} OF {n}", i=self.idx + 1, n=len(self.order)) + opt)
        self.title.setText(tr("Crop {v}", v=tr(REGION_NAMES[key])))
        self.tip.setText(tr(TIPS.get(key, "")))
        self.skip.setVisible(key not in REQUIRED_REGIONS)
        self.keys.show()
        self.keep.setText(tr("Keep current"))
        self.keep.setVisible(key in self.found)
        self.preview.setStyleSheet(f"background:#1d2230; border:2px solid {T.WOOD}; border-radius:10px;"
                                   f"color:{T.CREAM};")
        self.back.setEnabled(self.idx > 0)
        self.crop.setEnabled(True)
        self.crop.setText(tr("✂  Crop now"))
        self.preview.setPixmap(QPixmap())
        self.preview.setText(tr("Waiting for your crop…"))
        self.status.setText("")
        self._waiting_since = time.time()

    def _summary(self) -> None:
        self.step.setText(tr("ALL SET"))
        self.title.setText(tr("Ready to go"))
        done = [tr(SHORT[k]) for k in self.order if k in self.found]
        self.tip.setText(tr("Set up: {v}.\nChange any of them later from the right-click menu.", v=" · ".join(done)))
        self.keys.hide()
        self.preview.setPixmap(QPixmap())
        self.preview.setText("✓")
        self.preview.setStyleSheet(f"background:{T.UP}; border:2px solid {T.WOOD}; border-radius:10px;"
                                   "color:white; font-size:40px; font-weight:900;")
        self.status.setText("")
        self.skip.hide()
        self.keep.hide()
        self.crop.setText(tr("Start Data Chat"))

    def _switch_lang(self, code: str) -> None:
        from .. import i18n
        from PySide6.QtWidgets import QApplication
        self.cfg.lang = code
        self.cfg.save()
        i18n.set_lang(code)
        QApplication.instance().setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        self._retranslate()

    def _retranslate(self) -> None:
        self.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        for code, b in self.lang_btns.items():
            b.setChecked(code == ("he" if is_rtl() else "en"))
        self.close_btn.setToolTip(tr("Close setup"))
        self.keys.setText(tr("Press <b>Win + Shift + S</b> in the game and drag a box around it, or use the button. "
                             "That's all: it's picked up by itself."))
        self.back.setText(tr("Back"))
        self.skip.setText(tr("Skip"))
        self.keep.setToolTip(tr("Use the area you set up last time"))
        self.foot.setText(tr("Drag this window anywhere so it doesn't cover what you crop."))
        self._render()

    def _next(self) -> None:
        self.idx += 1
        self._render()

    def _back(self) -> None:
        if self.idx > 0:
            self.idx -= 1
            self._render()

    def _skip(self) -> None:
        self.found.pop(self.order[self.idx], None)
        self._next()

    def _crop_clicked(self) -> None:
        if self.idx >= len(self.order):
            self._finish(True)
        else:
            self._open_snip()

    def _open_snip(self) -> None:
        # the same tool as Win+Shift+S
        self._capture()
        QDesktopServices.openUrl(QUrl("ms-screenclip:"))
        self.status.setText(tr("Drag a box around it…"))

    # ---------------------------------------------------------------- the crop arrives
    def _clipboard(self) -> None:
        if self.idx >= len(self.order):
            return
        md = QGuiApplication.clipboard().mimeData()
        if not md or not md.hasImage():
            return
        img = QGuiApplication.clipboard().image()
        if img.isNull():
            return
        key = (img.width(), img.height(), img.cacheKey())
        if key == self._last_clip_key:
            return
        self._last_clip_key = key
        crop = qimage_to_bgr(img)
        self._capture()          # the newest frame helps when the game didn't move
        hit = locate(crop, list(self.frames))
        name = self.order[self.idx]
        self.preview.setStyleSheet(f"background:#1d2230; border:2px solid {T.WOOD}; border-radius:10px;")
        self.preview.setPixmap(bgr_to_pixmap(crop, 340, 120))
        if not hit or hit.score < 0.75:
            self.status.setStyleSheet(f"font-weight:800; color:{T.DOWN};")
            self.status.setText(tr("Couldn't find that crop in the game window. Keep the game visible and crop "
                                   "inside it, then try again."))
            return
        self.found[name] = Region(hit.x, hit.y, hit.w, hit.h)
        self.status.setStyleSheet(f"font-weight:800; color:{T.MUTED};")
        self.status.setText(tr("Found it · checking that it reads…"))
        self.crop.setEnabled(False)
        self.checker.check(name, crop)

    def _checked(self, name: str, ok: bool, msg: str) -> None:
        if self.idx >= len(self.order) or self.order[self.idx] != name:
            return
        self.crop.setEnabled(True)
        if ok:
            self.status.setStyleSheet(f"font-weight:800; color:{T.UP};")
            self.status.setText(tr("✓ {msg}", msg=msg))
            QTimer.singleShot(1300, lambda: self._next() if self.idx < len(self.order)
                              and self.order[self.idx] == name else None)
        else:
            self.status.setStyleSheet(f"font-weight:800; color:{T.DOWN};")
            self.status.setText(tr("{msg} Crop again, or press Next to keep it.", msg=msg))
            self.keep.setText(tr("Next"))
            self.keep.show()

    # ---------------------------------------------------------------- finish
    def _finish(self, ok: bool) -> None:
        self.buffer_timer.stop()
        try:
            QGuiApplication.clipboard().dataChanged.disconnect(self._clipboard)
        except Exception:
            pass
        if ok:
            self.cfg.regions = {k: v for k, v in self.found.items() if k in REGION_NAMES}
            self.cfg.save()
        self.frames.clear()
        self.grabber.close()
        self.close()
        self.finished.emit(ok)

    # drag the frameless window
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e) -> None:
        self._drag = None
