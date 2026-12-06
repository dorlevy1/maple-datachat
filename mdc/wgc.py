"""Read the game window itself with Windows Graphics Capture (the API OBS
uses for "Window Capture"). Unlike a screen grab, this still sees the game
when a browser or Discord sits on top of it. Still read-only: Windows hands
us the pixels the game already drew; no process access, no hooks, no input.

Needs the optional `windows-capture` package (setup.bat installs it). When
it's missing or fails, Grabber falls back to plain screen capture."""
from __future__ import annotations

import sys
import threading
import time

import numpy as np

IS_WIN = sys.platform == "win32"

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    try:
        _dwmapi = ctypes.windll.dwmapi
    except OSError:  # pragma: no cover
        _dwmapi = None


def _client_geometry(hwnd: int) -> tuple[int, int, int, int] | None:
    """(client screen x, client screen y, client x in frame, client y in frame).
    A window capture frame covers the window's visible bounds (DWM extended
    frame bounds), so the client area starts after the title bar/border."""
    pt = wintypes.POINT(0, 0)
    if not _user32.ClientToScreen(hwnd, ctypes.byref(pt)):
        return None
    r = wintypes.RECT()
    ok = False
    if _dwmapi is not None:
        DWMWA_EXTENDED_FRAME_BOUNDS = 9
        ok = _dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS,
                                           ctypes.byref(r), ctypes.sizeof(r)) == 0
    if not ok and not _user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return None
    return pt.x, pt.y, pt.x - r.left, pt.y - r.top


# Each frame Windows hands over is copied from the GPU, which the game feels
# when it happens often: ask for at most ~7 frames a second (we read the
# chat every 0.3 s at most) instead of every frame the game draws.
class WindowSource:
    """Keeps the latest frame of one window, refreshed on a native thread."""

    COPY_EVERY = 0.15          # s; readers poll at 0.3 s or slower

    def __init__(self) -> None:
        self.enabled = True
        self.error = ""
        self._lock = threading.Lock()
        self._buf: np.ndarray | None = None       # BGRA, whole window
        self._geom: tuple[int, int, int, int] | None = None
        self._t = 0.0
        self._hwnd = 0
        self._control = None
        self._started = 0.0
        self._retry_at = 0.0
        self._border_off = True                   # Windows 11 lets us hide the yellow frame
        self.frames = 0

    # ---------- lifecycle ----------
    def ensure(self, hwnd: int) -> None:
        """Capture this window (called about once a second with the game's HWND)."""
        if not (IS_WIN and self.enabled and hwnd):
            return
        if hwnd == self._hwnd and self._running():
            return
        now = time.time()
        if now < self._retry_at:
            return
        if hwnd == self._hwnd and self._started and self.frames == 0 and self._border_off:
            self._border_off = False              # older Windows refuses a borderless capture
        self._start(hwnd)
        self._retry_at = now + 5

    def _running(self) -> bool:
        c = self._control
        try:
            return c is not None and not c.is_finished()
        except Exception:
            return False

    def _start(self, hwnd: int) -> None:
        self.stop()
        try:
            from windows_capture import WindowsCapture
        except Exception as e:                    # not installed
            self.error = f"windows-capture: {e}"
            self.enabled = False
            return
        try:
            cap = WindowsCapture(cursor_capture=False,
                                 draw_border=False if self._border_off else None,
                                 minimum_update_interval=150, window_hwnd=int(hwnd))

            @cap.event
            def on_frame_arrived(frame, capture_control):   # noqa: ARG001 (name matters)
                self._on_frame(hwnd, frame)

            @cap.event
            def on_closed():
                with self._lock:
                    self._buf = None

            self._control = cap.start_free_threaded()
            self._hwnd = hwnd
            self._started = time.time()
            self.frames = 0
            self.error = ""
        except Exception as e:
            self.error = str(e)
            self._control = None
            if self._border_off:
                self._border_off = False
                self._retry_at = 0.0

    def stop(self) -> None:
        c, self._control = self._control, None
        if c is not None:
            try:
                c.stop()
            except Exception:
                pass
        with self._lock:
            self._buf = None

    # ---------- frames ----------
    def _on_frame(self, hwnd: int, frame) -> None:
        now = time.time()
        if now - self._t < self.COPY_EVERY:
            return
        geom = _client_geometry(hwnd)
        if geom is None:
            return
        buf = np.array(frame.frame_buffer, copy=True)  # the native view dies after this call
        with self._lock:
            self._buf, self._geom, self._t = buf, geom, now
        self.frames += 1

    def live(self, hwnd: int | None = None) -> bool:
        if not (IS_WIN and self.enabled) or self._buf is None or not self._running():
            return False
        return hwnd is None or hwnd == self._hwnd

    def crop(self, x: int, y: int, w: int, h: int) -> np.ndarray | None:
        """Screen rectangle -> BGR pixels from the window frame, or None when
        it isn't fully inside the window (the caller then grabs the screen)."""
        with self._lock:
            buf, geom = self._buf, self._geom
        if buf is None or geom is None:
            return None
        sx, sy, cx, cy = geom
        fx, fy = x - sx + cx, y - sy + cy
        H, W = buf.shape[:2]
        if fx < 0 or fy < 0 or fx + w > W or fy + h > H or w <= 0 or h <= 0:
            return None
        return np.ascontiguousarray(buf[fy:fy + h, fx:fx + w, :3])

    def describe(self) -> str:
        if self.live():
            return "window"
        return "screen"


SOURCE = WindowSource()
