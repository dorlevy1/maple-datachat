"""A map picture with markers: where the monster spawns, where the NPC
stands, portals and hidden portals. Click it for a big view."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QScrollArea, QVBoxLayout, QWidget

from ..gamedata import GameData, Marker, cached_image, image_path, map_markers
from ..i18n import tr
from . import theme as T

COLORS = {"mob": QColor("#e0352b"), "npc": QColor(T.ORANGE), "portal": QColor("#1aa3d9"),
          "hidden": QColor("#8b3fd6")}


class _Loader(QObject):
    done = Signal(str)          # url

    def fetch(self, url: str) -> None:
        threading.Thread(target=lambda: (image_path(url), self.done.emit(url)), daemon=True).start()


_loader: _Loader | None = None
_scaled: dict[tuple[str, int], tuple[QPixmap, float]] = {}


def loader() -> _Loader:
    global _loader
    if _loader is None:
        _loader = _Loader()
    return _loader


def scaled(url: str, width: int) -> tuple[QPixmap, float] | None:
    """The map render scaled to `width` and the scale factor from map
    coordinates. Renders are 3000+ px: decode once, keep only the copy."""
    key = (url, width)
    if key in _scaled:
        return _scaled[key]
    p = cached_image(url)
    if not p:
        return None
    full = QPixmap(str(p))
    if full.isNull():
        return None
    pm = full.scaledToWidth(min(width, full.width()), Qt.SmoothTransformation)
    _scaled[key] = (pm, pm.width() / full.width())
    return _scaled[key]


def paint_markers(p: QPainter, markers: list[Marker], s: float, big: bool = False) -> None:
    p.setRenderHint(QPainter.Antialiasing)
    r = 7 if big else 5
    # portals first, then monsters, the NPC on top
    for kind in ("portal", "hidden", "mob", "npc"):
        for m in (x for x in markers if x.kind == kind):
            c = COLORS[kind]
            pt = QPointF(m.x * s, m.y * s)
            if kind == "mob":
                p.setPen(QPen(QColor("white"), 2))
                p.setBrush(c)
                p.drawEllipse(pt, r, r)
            elif kind == "npc":
                path = QPainterPath()
                h = 26 if big else 20
                path.moveTo(pt)
                path.cubicTo(pt.x() - h * .55, pt.y() - h * .55, pt.x() - h * .45, pt.y() - h * 1.05, pt.x(), pt.y() - h)
                path.cubicTo(pt.x() + h * .45, pt.y() - h * 1.05, pt.x() + h * .55, pt.y() - h * .55, pt.x(), pt.y())
                p.setPen(QPen(QColor(T.WOOD_DARK), 2))
                p.setBrush(c)
                p.drawPath(path)
                p.setBrush(QColor("white"))
                p.drawEllipse(QPointF(pt.x(), pt.y() - h * .62), h * .17, h * .17)
                if m.label:
                    f = QFont("Segoe UI", 9 if not big else 11, QFont.Bold)
                    p.setFont(f)
                    w = p.fontMetrics().horizontalAdvance(m.label) + 12
                    box = QRectF(pt.x() - w / 2, pt.y() - h - 24, w, 18)
                    p.setPen(QPen(QColor(T.WOOD), 2))
                    p.setBrush(QColor(T.CREAM))
                    p.drawRoundedRect(box, 6, 6)
                    p.setPen(QColor(T.INK))
                    p.drawText(box, Qt.AlignCenter, m.label)
            else:
                pen = QPen(c, 3)
                if kind == "hidden":
                    pen.setStyle(Qt.DashLine)
                p.setPen(pen)
                p.setBrush(QBrush(QColor(c.red(), c.green(), c.blue(), 60)))
                p.drawEllipse(pt, r + 4, r + 4)
                if kind == "hidden":
                    p.setPen(QColor("white"))
                    p.setFont(QFont("Segoe UI", 8, QFont.Black))
                    p.drawText(QRectF(pt.x() - 8, pt.y() - 8, 16, 16), Qt.AlignCenter, "?")


class MapView(QWidget):
    """Map thumbnail. Loads the render in the background on first show."""

    def __init__(self, gd: GameData, map_id: int, mob_ids: list[int] | None = None,
                 npc_id: int | None = None, width: int = 380) -> None:
        super().__init__()
        self.gd, self.map_id, self.w = gd, map_id, width
        m = gd.maps.get(map_id, {})
        self.url = m.get("render_url", "")
        self.title = m.get("name", "")
        self.markers: list[Marker] = []
        for mid in mob_ids or [None]:
            self.markers += [x for x in map_markers(gd, map_id, mid, npc_id) if x not in self.markers]
        self.pm: QPixmap | None = None
        self.s = 1.0
        self.setFixedSize(width, int(width * 0.6))
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Click for the big map"))
        if not self._try():
            loader().done.connect(self._loaded)
            loader().fetch(self.url)

    def _try(self) -> bool:
        got = scaled(self.url, self.w)
        if not got:
            return False
        self.pm, self.s = got
        self.setFixedSize(self.pm.width(), self.pm.height())
        self.update()
        return True

    def _loaded(self, url: str) -> None:
        if url == self.url:
            self._try()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        p.setClipPath(path)
        if self.pm:
            p.fillRect(self.rect(), QColor("#1d2230"))   # caves and sky edges are transparent
            p.drawPixmap(0, 0, self.pm)
            paint_markers(p, self.markers, self.s)
        else:
            p.fillRect(self.rect(), QColor(T.CREAM_2))
            p.setPen(QColor(T.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, tr("Loading map…"))
        p.setClipping(False)
        p.setPen(QPen(QColor(T.WOOD), 2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.LeftButton and self.pm:
            BigMap(self).exec()


class BigMap(QDialog):
    def __init__(self, view: MapView) -> None:
        super().__init__(view.window(), Qt.Dialog | Qt.WindowStaysOnTopHint)
        self.setWindowTitle(view.title)
        self.setStyleSheet(T.QSS + f"QDialog {{ background: {T.CREAM}; }}")
        scr = self.screen().availableGeometry()
        width = int(min(1400, scr.width() * 0.75))
        got = scaled(view.url, width)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(view.title, objectName="title"))
        legend = QLabel(f"<span style='color:#e0352b'>●</span> {tr('monster spawn')} &nbsp; "
                        f"<span style='color:{T.ORANGE}'>▼</span> {tr('NPC')} &nbsp; "
                        f"<span style='color:#1aa3d9'>◯</span> {tr('portal')} &nbsp; "
                        f"<span style='color:#8b3fd6'>◌ ?</span> {tr('hidden portal (press Up there)')}")
        v.addWidget(legend)
        if got:
            pm, s = got
            canvas = QPixmap(pm.size())
            canvas.fill(QColor("#1d2230"))   # caves and sky edges are transparent
            p = QPainter(canvas)
            p.drawPixmap(0, 0, pm)
            paint_markers(p, view.markers, s, big=True)
            p.end()
            lab = QLabel()
            lab.setPixmap(canvas)
            area = QScrollArea()
            area.setWidget(lab)
            v.addWidget(area, 1)
            self.resize(min(width + 40, scr.width()), min(canvas.height() + 120, int(scr.height() * 0.9)))
        hidden = [m.label for m in view.markers if m.kind == "hidden"]
        if hidden:
            v.addWidget(QLabel(tr("Hidden portals here: {v}", v=", ".join(dict.fromkeys(hidden))), wordWrap=True))
