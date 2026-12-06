"""Read the current channel from the game's Change Channel window.

When that window is open, the channel you're on is the one blue tile in a
grid of grey 'CH.n' tiles. We find that tile by colour (cheap, on a
half-size frame), then read only its text."""
from __future__ import annotations

import re

import cv2
import numpy as np

_BLUE_LO, _BLUE_HI = np.array((92, 140, 160), np.uint8), np.array((107, 255, 255), np.uint8)
_CH = re.compile(r"C?H\s*\.?\s*([0-9OolIS]{1,2})\b|^\s*([0-9OolIS]{1,2})\s*$", re.I)


def _gray_frac(hsv: np.ndarray) -> float:
    if hsv.size == 0:
        return 0.0
    s, v = hsv[..., 1], hsv[..., 2]
    return float(((s < 30) & (v > 140) & (v < 215)).mean())


def find_selected_tile(img: np.ndarray, scale: float = 0.5) -> tuple[int, int, int, int] | None:
    """(x, y, w, h) of the highlighted channel tile in full-size pixels, or None."""
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale != 1 else img
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(hsv, _BLUE_LO, _BLUE_HI)
    blue = cv2.morphologyEx(blue, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))   # fill the white text
    n, _, stats, _ = cv2.connectedComponentsWithStats(blue)
    best = None
    for x, y, w, h, area in stats[1:]:
        hf = h / scale
        if not (16 <= hf <= 50) or not (2.4 <= w / h <= 4.4) or area < 0.75 * w * h:
            continue
        # a channel tile sits in a grid: grey tiles of the same size beside or above/below it
        sides = [hsv[y:y + h, max(0, x - w - 4):max(0, x - 4)],
                 hsv[y:y + h, x + w + 4:x + 2 * w + 4],
                 hsv[max(0, y - h - 3):max(0, y - 3), x:x + w],
                 hsv[y + h + 3:y + 2 * h + 3, x:x + w]]
        grey = sum(_gray_frac(sd) > 0.45 for sd in sides)
        if grey >= 2 and (best is None or grey > best[0]):
            best = (grey, (int(x / scale), int(y / scale), int(w / scale), int(h / scale)))
    return best[1] if best else None


def read_tile(ocr, img: np.ndarray, rect: tuple[int, int, int, int]) -> int | None:
    x, y, w, h = rect
    tile = img[y:y + h, x:x + w]
    if tile.size == 0:
        return None
    hsv = cv2.cvtColor(tile, cv2.COLOR_BGR2HSV)
    white = cv2.inRange(hsv, np.array((0, 0, 190), np.uint8), np.array((180, 70, 255), np.uint8))
    glyph = cv2.copyMakeBorder(255 - white, 6, 6, 10, 10, cv2.BORDER_CONSTANT, value=255)
    glyph = cv2.resize(glyph, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    res = ocr.engine(cv2.cvtColor(glyph, cv2.COLOR_GRAY2BGR), use_det=False, use_cls=False, use_rec=True)
    text = " ".join(getattr(res, "txts", ()) or ())
    return parse_tile(text)


def parse_tile(text: str) -> int | None:
    m = _CH.search(text.strip())
    if not m:
        return None
    raw = (m.group(1) or m.group(2)).translate(str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "S": "5"}))
    try:
        v = int(raw)
    except ValueError:
        return None
    return v if 1 <= v <= 99 else None


class ChannelWatcher:
    """Turns sightings of the Change Channel window into channel updates.

    Opening the window shows the channel you're on: that's applied at once.
    Picking another tile and pressing Change Channel closes the window and
    the screen fades to black while the game switches: only then is the new
    channel applied (closing with Cancel leaves it alone)."""

    def __init__(self) -> None:
        self.open = False
        self.first: int | None = None
        self.last: int | None = None
        self._miss = 0
        self._seen: int | None = None
        self.pending: int | None = None
        self.pending_until = 0.0

    def feed(self, ch: int | None, visible: bool, dark: bool, now: float) -> int | None:
        """Call about once a second. Returns a channel to apply, or None."""
        if visible and ch:
            self._miss = 0
            confirmed = ch == self._seen          # two equal reads in a row
            self._seen = ch
            if not confirmed:
                return None
            if not self.open:
                self.open, self.first, self.last = True, ch, ch
                self.pending = None
                return ch
            self.last = ch
            return None
        if self.open and not visible:
            self._miss += 1
            if self._miss >= 2:
                self.open = False
                self._seen = None
                if self.last and self.last != self.first:
                    self.pending, self.pending_until = self.last, now + 15
        if self.pending and dark:
            ch, self.pending = self.pending, None
            return ch
        if self.pending and now > self.pending_until:
            self.pending = None
        return None
