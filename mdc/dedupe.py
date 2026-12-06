"""Find which lines in a scrolling text box are new since the last read.

Chat and notification boxes scroll up: the start of the new snapshot
overlaps the end of the old one. We look for the longest such overlap,
comparing lines fuzzily because OCR output jitters between frames. Working
on positions (not a set of seen texts) keeps genuinely repeated messages,
like the same trade ad posted twice, from being dropped."""
from __future__ import annotations

from rapidfuzz import fuzz


def _same(a: str, b: str, threshold: float) -> bool:
    return a == b or fuzz.ratio(a, b) >= threshold


def new_lines(prev: list[str], cur: list[str], threshold: float = 88.0) -> list[str]:
    if not prev:
        return list(cur)
    best = 0
    max_k = min(len(prev), len(cur))
    for k in range(max_k, 0, -1):  # longest overlap first
        if all(_same(prev[len(prev) - k + i], cur[i], threshold) for i in range(k)):
            best = k
            break
    if best == 0:
        # No overlap. Either everything scrolled past, or OCR misread one
        # line of the overlap. Anchor on the last old line if we can see it.
        tail = prev[-1]
        for i in range(len(cur) - 1, -1, -1):
            if _same(tail, cur[i], threshold):
                return cur[i + 1:]
        return list(cur)
    return cur[best:]


def new_rows(prev: list[tuple[str, float]], cur: list[tuple[str, float]],
             threshold: float = 85.0) -> list[int]:
    """Notification stacks (pickups, EXP) grow at the bottom and push older
    lines up, and identical lines ('You have gained mesos (+14)' twice) are
    common, so text alone can't tell a new line from an old one. Match the
    old rows to the new ones by text *and* height, for every possible upward
    shift, and return the indexes of the rows below the old bottom."""
    if not cur:
        return []
    if not prev:
        return list(range(len(cur)))
    ys = sorted({round(y) for _t, y in prev + cur})
    gaps = [b - a for a, b in zip(ys, ys[1:]) if b - a > 6]
    pitch = sorted(gaps)[len(gaps) // 2] if gaps else 20.0
    tol = pitch * 0.35
    best_k, best_m = -1, 0
    for k in range(len(prev) + 1):
        d = -k * pitch
        m = 0
        for t, y in prev:
            if any(abs(y + d - cy) < tol and _same(t, ct, threshold) for ct, cy in cur):
                m += 1
        if m > best_m:
            best_k, best_m = k, m
    if best_k < 0:                       # nothing in common: fall back to the text overlap
        texts = [t for t, _y in cur]
        fresh = new_lines([t for t, _y in prev], texts, threshold)
        return list(range(len(cur) - len(fresh), len(cur)))
    bottom = max(y for _t, y in prev) - best_k * pitch
    return [i for i, (_t, y) in enumerate(cur) if y > bottom + tol]
