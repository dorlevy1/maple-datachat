"""OCR on small game regions with RapidOCR (ONNX Runtime, CPU, offline).

API per the RapidOCR docs (rapidocr >= 3): engine(img, use_det, use_cls, use_rec)
returns an output with .boxes (N,4,2), .txts and .scores.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

import cv2
import numpy as np

_CJK = re.compile(r"[　-鿿가-힯]")  # icon glyphs misread as CJK
_START = re.compile(r"^\s*(\[[^\]]{1,20}\]|[\w.\-]{2,16}\s?:)")


@dataclass
class Line:
    text: str
    score: float
    x: float
    y: float
    h: float


def notice_masks(img: np.ndarray) -> list[np.ndarray]:
    """Pixels that can be pickup text, one mask per colour: white (mesos,
    items), yellow (EXP, party bonus) and green. Kept tight on purpose: the
    sand and rocks behind the notices are beige-orange (hue ~16), the yellow
    text is hue ~30, and white text is brighter and greyer than any of it."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    white = cv2.inRange(hsv, np.array((0, 0, 165), np.uint8), np.array((180, 45, 255), np.uint8))
    yellow = cv2.inRange(hsv, np.array((23, 60, 140), np.uint8), np.array((36, 255, 255), np.uint8))
    green = cv2.inRange(hsv, np.array((45, 90, 170), np.uint8), np.array((85, 255, 255), np.uint8))
    return [_glyphs(white), _glyphs(yellow), _glyphs(green)]


def _glyphs(mask: np.ndarray, max_h: int = 18) -> np.ndarray:
    """Keep blobs the size of letters: a bright cloud or a white wall behind
    the notices is one tall blob and would swallow the text rows."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return mask
    keep = (st[:, cv2.CC_STAT_HEIGHT] <= max_h)
    keep[0] = False
    return (keep[lab] * 255).astype(np.uint8)


def _row_colour(img: np.ndarray, union: np.ndarray, y0: int, y1: int) -> str:
    """White, yellow or green: the text pixels in the middle of the row (its
    edges can catch the line above or below)."""
    q = max(1, (y1 - y0) // 4)
    sel = union[y0 + q:y1 - q] > 0
    if sel.sum() < 5:
        sel, q = union[y0:y1] > 0, 0
    px = cv2.cvtColor(img[y0 + q:y0 + q + sel.shape[0]], cv2.COLOR_BGR2HSV)[sel]
    if not len(px):
        return "white"
    h, sat = float(np.median(px[:, 0])), float(np.median(px[:, 1]))
    if sat < 50:
        return "white"
    return "yellow" if 20 <= h <= 38 else "green" if 45 <= h <= 85 else "white"


def notice_mask(img: np.ndarray) -> np.ndarray:
    w, y, g = notice_masks(img)
    return w | y | g


def _bands(mask: np.ndarray, min_px: int, line_h: int = 22) -> list[tuple[int, int]]:
    """Rows of text in a mask; two lines that touch are split at their
    thinnest row."""
    rows = (mask > 0).sum(axis=1)
    on = rows >= min_px
    out: list[tuple[int, int]] = []
    y, H = 0, len(on)
    while y < H:
        if on[y]:
            y0 = y
            while y < H and (on[y] or (y + 1 < H and on[y + 1])):
                y += 1
            out.extend(_split(rows, y0, y, line_h))
        y += 1
    return out


def _split(rows: np.ndarray, y0: int, y1: int, line_h: int) -> list[tuple[int, int]]:
    if y1 - y0 <= line_h or y1 - y0 > 4 * line_h:
        return [(y0, y1)]
    mid = rows[y0 + 6:y1 - 6]
    if not len(mid):
        return [(y0, y1)]
    cut = y0 + 6 + int(np.argmin(mid))
    return _split(rows, y0, cut, line_h) + _split(rows, cut + 1, y1, line_h)


def _text_cols(mask: np.ndarray) -> tuple[int, int] | None:
    """The widest run of text columns (stray pixels off to the side don't
    stretch the crop)."""
    cols = np.where(mask.sum(axis=0) > 0)[0]
    if cols.size < 8:
        return None
    runs, a, b = [], cols[0], cols[0]
    for c in cols[1:]:
        if c - b > 80:
            runs.append((a, b))
            a = c
        b = c
    runs.append((a, b))
    a, b = max(runs, key=lambda r: r[1] - r[0])
    return (int(a), int(b)) if b - a >= 8 else None


def bright_text(img: np.ndarray) -> np.ndarray:
    """Game notifications are grey-white text drawn over the live map.
    Keep only bright, low-saturation pixels as black on white, so the busy
    background (trees, mobs, skills) stops confusing the detector."""
    mask = cv2.dilate(notice_mask(img), np.ones((2, 2), np.uint8))
    out = np.full_like(img, 255)
    out[mask > 0] = (0, 0, 0)
    return out


class Ocr:
    def __init__(self, upscale: float = 2.0, min_score: float = 0.6, threads: int = 2) -> None:
        import logging

        from rapidocr import RapidOCR  # heavy import, keep it lazy

        # Few threads on purpose: the game needs the CPU more than we do.
        self.engine = RapidOCR(params={
            "EngineConfig.onnxruntime.intra_op_num_threads": threads,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        })
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        self.upscale = upscale
        self.min_score = min_score
        self._cache: dict[str, tuple[str, list[Line]]] = {}
        self._rows: dict[bytes, list[str]] = {}

    def read_text_rows(self, img: np.ndarray, upscale: float = 2.0, max_rows: int = 14) -> list[str]:
        return [r[0] for r in self.read_text_rows_colored(img, upscale, max_rows)]

    def read_text_rows_colored(self, img: np.ndarray, upscale: float = 2.0,
                               max_rows: int = 14) -> list[tuple[str, str, float]]:
        """[(text, colour, y)]: colour tells your own EXP (white) from a party
        member's (yellow); y lets the caller see the stack move up."""
        """Fast path for notifications: find rows of grey-white text with a
        pixel mask, then run only the recogniser on each row. Skipping the
        detector is ~10x cheaper than full OCR of the region."""
        H = img.shape[0]
        min_px = max(3, img.shape[1] // 60)
        masks = notice_masks(img)
        union = masks[0] | masks[1] | masks[2]
        texts_rows: list[tuple[str, str, float]] = []
        bands = [(y0, y1) for y0, y1 in _bands(union, min_px) if 7 <= y1 - y0 <= 40]
        for y0, y1 in bands[-max_rows:]:
            span = _text_cols(union[y0:y1])
            if span is None:
                continue
            # one colour per row: yellow text's soft edges also pass as white
            colour = _row_colour(img, union, y0, y1)
            x0, x1 = max(0, span[0] - 4), min(img.shape[1], span[1] + 5)
            crop = img[max(0, y0 - 3):min(H, y1 + 3), x0:x1]
            key = hashlib.blake2b(crop.tobytes(), digest_size=8).digest()
            hit = self._rows.get(key)
            if hit is None:
                big = cv2.resize(crop, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
                res = self.engine(big, use_det=False, use_cls=False, use_rec=True)
                hit = [t for t, sc in ((_CJK.sub("", t).strip(), sc) for t, sc in
                                       zip(getattr(res, "txts", ()) or (), getattr(res, "scores", ()) or ()))
                       if t and sc >= self.min_score]
                if len(self._rows) > 400:          # name tags, signs: rows that sit still
                    self._rows.clear()
                self._rows[key] = hit
            texts_rows.extend((t, colour, (y0 + y1) / 2) for t in hit)
        return texts_rows

    def read_one_line(self, img: np.ndarray, key: str | None = None, upscale: float = 1.0) -> list[str]:
        """A strip that holds a single line of text (the collapsed chat bar):
        skip the text detector and only recognise, ~5-10x cheaper."""
        if key is not None:
            digest = self.digest(img)
            cached = self._cache.get(key)
            if cached is not None and cached[0] == digest:
                return [l.text for l in cached[1]]
        big = cv2.resize(img, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
        res = self.engine(big, use_det=False, use_cls=False, use_rec=True)
        texts = [_CJK.sub("", t).strip() for t, sc in zip(getattr(res, "txts", ()) or (), getattr(res, "scores", ()) or ())
                 if sc >= self.min_score]
        texts = [t for t in texts if t]
        if key is not None:
            self._cache[key] = (digest, [Line(t, 1.0, 0, 0, 0) for t in texts])
        return texts

    def _prep(self, img: np.ndarray, upscale: float) -> np.ndarray:
        if upscale != 1.0:
            img = cv2.resize(img, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
        return img

    @staticmethod
    def digest(img: np.ndarray) -> str:
        small = cv2.resize(img, (96, 48), interpolation=cv2.INTER_AREA)
        return hashlib.blake2b(small.tobytes(), digest_size=8).hexdigest()

    def read_lines(self, img: np.ndarray, key: str | None = None, upscale: float | None = None,
                   prep=None) -> list[Line]:
        """Text lines top to bottom. Skips OCR entirely when the region's
        pixels are unchanged since the last call with the same key."""
        if key is not None:
            digest = self.digest(img)
            cached = self._cache.get(key)
            if cached is not None and cached[0] == digest:
                return cached[1]
        work = prep(img) if prep else img
        res = self.engine(self._prep(work, self.upscale if upscale is None else upscale),
                          use_det=True, use_cls=False, use_rec=True)
        lines: list[Line] = []
        if res is not None and getattr(res, "txts", None):
            for box, txt, sc in zip(res.boxes, res.txts, res.scores):
                if sc < self.min_score:
                    continue
                txt = _CJK.sub("", txt).strip()
                if not txt:
                    continue
                xs, ys = box[:, 0], box[:, 1]
                lines.append(Line(txt, float(sc), float(xs.min()), float(ys.mean()), float(ys.max() - ys.min())))
        lines = _reading_order(lines)
        if key is not None:
            self._cache[key] = (digest, lines)
        return lines


def _reading_order(lines: list[Line]) -> list[Line]:
    """Top to bottom; boxes on the same row (centres within half a line
    height) are joined left to right."""
    rows: list[list[Line]] = []
    for l in sorted(lines, key=lambda l: l.y):
        if rows and abs(l.y - rows[-1][0].y) < max(rows[-1][0].h, l.h) * 0.5:
            rows[-1].append(l)
        else:
            rows.append([l])
    out = []
    for row in rows:
        row.sort(key=lambda l: l.x)
        first = row[0]
        out.append(Line(" ".join(l.text for l in row), min(l.score for l in row), first.x, first.y, first.h))
    return out


def merge_wrapped(lines: list[Line]) -> list[str]:
    """Chat wraps long messages onto extra lines. A line starts a new message
    when it looks like 'Name :' / '[Tag]', or is indented like message starts
    (an icon pushes real starts to the right). Otherwise it continues the
    previous message."""
    if not lines:
        return []
    min_x = min(l.x for l in lines)
    out: list[str] = []
    for l in lines:
        indented = l.x - min_x > max(l.h * 0.8, 6)
        starts = bool(_START.match(l.text)) or indented
        if out and not starts:
            out[-1] = f"{out[-1]} {l.text}"
        else:
            out.append(l.text)
    return out


def read_level(ocr: "Ocr", img: np.ndarray) -> int | None:
    """The LV badge draws each digit on its own orange tile, which trips up
    plain OCR (a '1' next to the tile edge reads as '0'). Find the tiles,
    keep only their white digit, and read the digits one by one."""
    from .parsers import parse_level
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    orange = cv2.inRange(hsv, np.array((5, 140, 150), np.uint8), np.array((25, 255, 255), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(orange)
    h_img = img.shape[0]
    white_all = cv2.inRange(hsv, np.array((0, 0, 190), np.uint8), np.array((180, 90, 255), np.uint8))
    cand = []
    for x, y, w, h, area in stats[1:]:
        if h < max(8, h_img * 0.15) or not (0.6 <= w / h <= 1.3) or area / (w * h) < 0.6:
            continue                                   # rocks and other orange shapes
        if white_all[y:y + h, x:x + w].mean() < 255 * 0.06:
            continue                                   # a digit tile has a white digit in it
        cand.append((int(x), int(y), int(w), int(h)))
    cand.sort()
    # tiles of one badge sit side by side at the same height
    groups: list[list[tuple[int, int, int, int]]] = []
    for t in cand:
        g = groups[-1] if groups else None
        if g and abs(t[1] - g[-1][1]) <= 3 and abs(t[3] - g[-1][3]) <= 3 and t[0] - (g[-1][0] + g[-1][2]) <= g[-1][2] * 0.6:
            g.append(t)
        else:
            groups.append([t])
    tiles = max(groups, key=len) if groups else []
    digits = ""
    for x, y, w, h in tiles[:3]:
        tile = img[y:y + h, x:x + w]
        white = cv2.inRange(cv2.cvtColor(tile, cv2.COLOR_BGR2HSV), np.array((0, 0, 190), np.uint8),
                            np.array((180, 90, 255), np.uint8))
        if white.sum() == 0:
            continue
        glyph = 255 - white                                   # black digit on white
        glyph = cv2.copyMakeBorder(glyph, 6, 6, 10, 10, cv2.BORDER_CONSTANT, value=255)
        glyph = cv2.resize(glyph, None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST)
        res = ocr.engine(cv2.cvtColor(glyph, cv2.COLOR_GRAY2BGR), use_det=False, use_cls=False, use_rec=True)
        t = "".join(getattr(res, "txts", ()) or ())
        t = t.translate(str.maketrans({"l": "1", "I": "1", "|": "1", "i": "1", "O": "0", "o": "0", "S": "5",
                                       "Z": "2", "B": "8", "g": "9", "q": "9", "A": "4"}))
        d = "".join(ch for ch in t if ch.isdigit())[:1]
        if not d:
            return None
        digits += d
    if digits:
        v = int(digits)
        return v if 1 <= v <= 200 else None
    text = " ".join(l.text for l in ocr.read_lines(img, upscale=2.0))
    return parse_level(text) or parse_level("LV " + text)


def find_expbar(ocr: "Ocr", strip: np.ndarray, upscale: float = 2.0) -> tuple[int, int, int, int] | None:
    """Where the 'EXP. 151,430 [46.70%]' text sits in a strip of the bottom
    bar: (x, y, w, h) in strip pixels. Used when the EXP area was never set
    up or was cropped somewhere else."""
    from .parsers import EXPBAR
    big = cv2.resize(strip, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
    res = ocr.engine(big, use_det=True, use_cls=False, use_rec=True)
    if res is None or not getattr(res, "txts", None):
        return None
    boxes = []
    for box, txt in zip(res.boxes, res.txts):
        xs, ys = box[:, 0] / upscale, box[:, 1] / upscale
        boxes.append((float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()), txt))
    for x0, y0, x1, y1, txt in boxes:
        if "EXP" not in txt.upper():
            continue
        # the number and percentage may be separate boxes to the right on the same row
        row = [b for b in boxes if abs((b[1] + b[3]) / 2 - (y0 + y1) / 2) < (y1 - y0) and x0 <= b[0] <= x0 + 320]
        text = " ".join(b[4] for b in sorted(row))
        if EXPBAR.search(text) or "%" in text:
            rx1 = max(b[2] for b in row)
            pad_x, pad_y = 8, 6
            x, y = max(0, int(x0 - pad_x)), max(0, int(y0 - pad_y))
            return x, y, int(rx1 - x0 + 2 * pad_x + 20), int(y1 - y0 + 2 * pad_y)
    return None
