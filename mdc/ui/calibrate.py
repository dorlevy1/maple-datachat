"""One-time setup: mark where each piece of info sits on the game screen.

Drag a box and let go: it's saved and the next step starts by itself.
Backspace / right-click = back one step, S = skip an optional step,
Esc = cancel."""
from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from ..config import REGION_NAMES, REQUIRED_REGIONS, Config, Region


class Calibrator(QWidget):
    done = Signal(bool)

    def __init__(self, cfg: Config, frame_bgr: np.ndarray, screen=None) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.cfg = cfg
        self.order = list(REGION_NAMES)
        self.idx = 0
        self.found = dict(cfg.regions)
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        self.pix = QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy())
        self.src_w, self.src_h = w, h
        self.start = self.end = None
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        scr = screen or QGuiApplication.primaryScreen()
        self.setGeometry(scr.geometry())
        self.showFullScreen()
        # A frameless window doesn't always get keyboard focus on Windows.
        self.raise_()
        self.activateWindow()
        self.setFocus()

    # The frame is drawn scaled to fit below the instruction bar.
    BAR = 92

    def _geom(self) -> tuple[float, int, int]:
        s = min(self.width() / self.src_w, (self.height() - self.BAR) / self.src_h)
        ox = int((self.width() - self.src_w * s) / 2)
        return s, ox, self.BAR

    def _to_frame(self, r: QRect) -> Region:
        s, ox, oy = self._geom()
        left = max(0, int((r.left() - ox) / s))
        top = max(0, int((r.top() - oy) / s))
        return Region(left, top, max(1, int(r.width() / s)), max(1, int(r.height() / s)))

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0b0d10"))
        s, ox, oy = self._geom()
        p.drawPixmap(ox, oy, int(self.src_w * s), int(self.src_h * s), self.pix)
        p.setFont(QFont("Segoe UI", 10, QFont.Bold))
        for i, name in enumerate(self.order):
            r = self.found.get(name)
            if not r:
                continue
            rr = QRect(ox + int(r.left * s), oy + int(r.top * s), int(r.width * s), int(r.height * s))
            p.setPen(QPen(QColor("#3ddc84"), 2))
            p.drawRect(rr)
            p.drawText(rr.left() + 3, rr.top() - 4, str(i + 1))
        if self.start and self.end:
            p.setPen(QPen(QColor("#ff9f1c"), 2, Qt.DashLine))
            p.drawRect(QRect(self.start, self.end).normalized())

        key = self.order[self.idx]
        p.fillRect(0, 0, self.width(), self.BAR, QColor(0, 0, 0, 235))
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 16, QFont.Bold))
        from ..i18n import is_rtl, tr
        p.setLayoutDirection(Qt.RightToLeft if is_rtl() else Qt.LeftToRight)
        flags = (Qt.AlignRight if is_rtl() else Qt.AlignLeft) | Qt.AlignVCenter
        p.drawText(QRect(20, 8, self.width() - 40, 40), flags,
                   tr("Setup {i}/{n}: box {v}", i=self.idx + 1, n=len(self.order), v=tr(REGION_NAMES[key])))
        p.setPen(QColor("#9aa4b2"))
        p.setFont(QFont("Segoe UI", 11))
        opt = tr("   S = skip (optional)") if key not in REQUIRED_REGIONS else ""
        p.drawText(QRect(20, 50, self.width() - 40, 34), flags,
                   tr("Drag a box and let go to save.   Backspace or right-click = back.   Esc = cancel") + opt)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.RightButton:
            self._back()
            return
        self.start = self.end = e.position().toPoint()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self.start is not None:
            self.end = e.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.LeftButton or self.start is None:
            return
        r = QRect(self.start, e.position().toPoint()).normalized()
        self.start = self.end = None
        if r.width() > 6 and r.height() > 6:
            self.found[self.order[self.idx]] = self._to_frame(r)
            self._next()
        self.update()

    def keyPressEvent(self, e) -> None:
        k = e.key()
        if k == Qt.Key_Escape:
            self.close()
            self.done.emit(False)
        elif k == Qt.Key_Backspace:
            self._back()
        elif k == Qt.Key_S and self.order[self.idx] not in REQUIRED_REGIONS:
            self.found.pop(self.order[self.idx], None)
            self._next()
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.order[self.idx] in self.found:
            self._next()  # keep the box from an earlier calibration

    def _back(self) -> None:
        if self.idx > 0:
            self.idx -= 1
            self.update()

    def _next(self) -> None:
        self.idx += 1
        if self.idx >= len(self.order):
            self.cfg.regions = {k: v for k, v in self.found.items() if k in REGION_NAMES}
            self.cfg.save()
            self.close()
            self.done.emit(True)
            return
        self.update()
