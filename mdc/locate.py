"""Find where a cropped screenshot (Win+Shift+S) came from on the screen.

The clipboard only holds the picture, not its position, so we look for it
inside recent captures of the game window with template matching. A coarse
pass at half size finds the spot fast; a full-size pass around it gives
the exact pixel."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Found:
    x: int
    y: int
    w: int
    h: int
    score: float
    frame: int     # index of the capture it matched best


def _gray(img: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img


def locate_one(tpl: np.ndarray, frame: np.ndarray) -> tuple[int, int, float] | None:
    t, f = _gray(tpl), _gray(frame)
    th, tw = t.shape
    fh, fw = f.shape
    if th > fh or tw > fw or th < 6 or tw < 6:
        return None
    if min(th, tw) >= 24:
        # coarse at half size, then refine at full size near the hit
        ts = cv2.resize(t, (tw // 2, th // 2), interpolation=cv2.INTER_AREA)
        fs = cv2.resize(f, (fw // 2, fh // 2), interpolation=cv2.INTER_AREA)
        r = cv2.matchTemplate(fs, ts, cv2.TM_CCOEFF_NORMED)
        _, _, _, (cx, cy) = cv2.minMaxLoc(r)
        x0, y0 = max(0, cx * 2 - 6), max(0, cy * 2 - 6)
        x1, y1 = min(fw, cx * 2 + tw + 6), min(fh, cy * 2 + th + 6)
        win = f[y0:y1, x0:x1]
        if win.shape[0] >= th and win.shape[1] >= tw:
            r2 = cv2.matchTemplate(win, t, cv2.TM_CCOEFF_NORMED)
            _, s2, _, (dx, dy) = cv2.minMaxLoc(r2)
            if s2 >= 0.6:
                return x0 + dx, y0 + dy, float(s2)
    r = cv2.matchTemplate(f, t, cv2.TM_CCOEFF_NORMED)
    _, s, _, (x, y) = cv2.minMaxLoc(r)
    return x, y, float(s)


def locate(tpl: np.ndarray, frames: list[np.ndarray], good: float = 0.92) -> Found | None:
    """Best match over the captures, newest first; stops at a near-perfect hit."""
    best: Found | None = None
    th, tw = tpl.shape[:2]
    for i in range(len(frames) - 1, -1, -1):
        hit = locate_one(tpl, frames[i])
        if not hit:
            continue
        x, y, s = hit
        if best is None or s > best.score:
            best = Found(x, y, tw, th, s, i)
        if s >= good:
            break
    return best
