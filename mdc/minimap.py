"""Count other players on the minimap: red dots (yellow = you, green = NPC,
blue rings = portals). Dots that overlap merge into one blob, so blob area
is divided by the size of a single dot, taken from your own yellow dot when
it's visible."""
from __future__ import annotations

import cv2
import numpy as np

RED_LO1, RED_HI1 = (0, 120, 120), (8, 255, 255)
RED_LO2, RED_HI2 = (170, 120, 120), (180, 255, 255)
YEL_LO, YEL_HI = (20, 120, 150), (35, 255, 255)
_K = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))


def _mask(hsv: np.ndarray, lo, hi) -> np.ndarray:
    m = cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, _K)


def _blobs(mask: np.ndarray, min_area: int) -> list[tuple[int, int, int, int, int]]:
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    return [tuple(int(v) for v in st) for st in stats[1:] if st[cv2.CC_STAT_AREA] >= min_area]


def count_players(img_bgr: np.ndarray) -> int:
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    min_area = max(4, (img_bgr.shape[0] * img_bgr.shape[1]) // 6000)
    red = _mask(hsv, RED_LO1, RED_HI1) | _mask(hsv, RED_LO2, RED_HI2)
    reds = [b[4] for b in _blobs(red, min_area)]
    if not reds:
        return 0
    if len(reds) >= 3:
        # most dots stand alone, so the typical blob is one player; a dot
        # half hidden behind another must not shrink the unit (that tripled
        # the count in a busy Free Market)
        unit = float(np.median(reds))
    else:
        # few dots: size them from your own yellow dot (with its outline it
        # reads ~1.4x a red dot). Only small round blobs, the lowest one,
        # so the map icon and the WORLD button don't count.
        you = [b for b in _blobs(_mask(hsv, YEL_LO, YEL_HI), min_area)
               if 5 <= b[2] <= 14 and abs(b[2] - b[3]) <= 2]
        unit = 0.72 * max(you, key=lambda b: b[1])[4] if you else float(max(reds))
        unit = min(unit, float(max(reds)))
    return sum(max(1, round(a / unit)) for a in reds if a >= 0.4 * unit)


def find_map_box(img_bgr: np.ndarray) -> tuple[int, int, int, int] | None:
    """The minimap's picture inside its window: (x, y, w, h). The window
    grows and shrinks with each map, so a fixed region cuts it. The picture
    always sits in white (a thin frame on big maps, a white panel on small
    ones), so it's the biggest dark hole in a white area, top-left."""
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    white = cv2.inRange(hsv, np.array((0, 0, 225), np.uint8), np.array((180, 25, 255), np.uint8))
    contours, hier = cv2.findContours(white, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hier is None:
        return None
    best = None
    for i, c in enumerate(contours):
        if hier[0][i][3] < 0:              # only holes (inner contours)
            continue
        x, y, w, h = cv2.boundingRect(c)
        if w < 40 or h < 30 or x > 450 or y > 450 or y < 60:   # below the window title and map name
            continue
        if cv2.contourArea(c) < 0.85 * w * h:     # the picture is a rectangle
            continue
        inner = img_bgr[y + 2:y + h - 2, x + 2:x + w - 2]
        if inner.size == 0 or float(inner.mean()) > 205:
            continue
        if best is None or w * h > best[2] * best[3]:
            best = (int(x), int(y), int(w), int(h))
    return best
