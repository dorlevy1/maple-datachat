"""Screen capture of the game window. Read-only: ordinary screenshots, no
process access, no hooks, no input."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass

import mss
import numpy as np

from .config import Region
from .wgc import SOURCE

IS_WIN = sys.platform == "win32"

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    try:  # match physical pixels so window rects line up with mss captures
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # pragma: no cover
        user32.SetProcessDPIAware()


def lower_priority() -> None:
    """Run below the game in the OS scheduler, so OCR never steals frames."""
    if IS_WIN:
        BELOW_NORMAL = 0x00004000
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), BELOW_NORMAL)
    else:  # pragma: no cover
        import os
        os.nice(5)


def exclude_from_capture(widget) -> None:
    """Hide one of our windows from screen captures (Windows 10 2004+).
    The overlay can then sit on top of the game without covering what we
    read, and it never shows up in a Win+Shift+S crop either."""
    if not IS_WIN:
        return
    try:
        WDA_EXCLUDEFROMCAPTURE = 0x11
        user32.SetWindowDisplayAffinity(int(widget.winId()), WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass


@dataclass
class WindowRect:
    left: int
    top: int
    width: int
    height: int
    foreground: bool        # True = we can read it now (name kept for old callers)
    hwnd: int = 0
    method: str = "screen"  # 'window' = read from the window itself, even when covered


def find_game_window(title_part: str) -> WindowRect | None:
    """Locate the game's client area by window title (Windows only)."""
    if not IS_WIN:
        return None
    found: list[int] = []
    title_part = title_part.lower()

    me = os.getpid()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _enum(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            if n:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                t = buf.value.lower()
                if title_part in t and "data chat" not in t:
                    found.append(hwnd)
        return True

    user32.EnumWindows(_enum, 0)
    # A browser tab like "MesoWatch - MapleStory Classic World" has the same
    # word in its title: only the game's own process counts.
    games, others = [], []
    for h in found:
        exe = _process_name(h)
        if exe == "maplestory.exe":
            games.append(h)
        elif exe not in _NOT_GAME and _pid(h) != me:
            others.append(h)
    found = games or others
    if not found:
        return None
    hwnd = found[0]
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    SOURCE.ensure(hwnd)
    if SOURCE.live(hwnd):
        # reading the window itself: other windows on top don't matter, only
        # a minimised game (it stops drawing then)
        return WindowRect(pt.x, pt.y, rect.right, rect.bottom, not user32.IsIconic(hwnd), hwnd, "window")
    fg = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    ours = pid.value == os.getpid()      # clicking our own overlay doesn't pause reading
    visible = fg == hwnd or ours
    if not visible and not user32.IsIconic(hwnd):
        # Another window has focus. With two monitors (game on one, browser
        # or Discord on the other) the game is still fully on screen, so keep
        # reading unless the focused window actually sits over the game.
        visible = not _covers(fg, pt.x, pt.y, rect.right, rect.bottom)
    return WindowRect(pt.x, pt.y, rect.right, rect.bottom, visible, hwnd, "screen")


_DESKTOP = {"progman", "workerw", "shell_traywnd", "shell_secondarytraywnd"}
_NOT_GAME = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "discord.exe",
             "explorer.exe", "notepad.exe", "code.exe", "claude.exe", "datachat.exe", "python.exe",
             "pythonw.exe", "obs64.exe", "nexon_launcher.exe", "nexon_client.exe"}


def _pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _process_name(hwnd: int) -> str:
    """'maplestory.exe' for the game window ('' if Windows won't say)."""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, _pid(hwnd))
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        k32.CloseHandle(h)


def _covers(fg: int, left: int, top: int, w: int, h: int) -> bool:
    """True when window fg overlaps the game's client area."""
    if not fg:
        return False
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(fg, buf, 64)
    if buf.value.lower() in _DESKTOP or user32.IsIconic(fg):
        return False
    r = wintypes.RECT()
    if not user32.GetWindowRect(fg, ctypes.byref(r)):
        return True
    ix = min(r.right, left + w) - max(r.left, left)
    iy = min(r.bottom, top + h) - max(r.top, top)
    return ix > 8 and iy > 8


def close_other_instances(title: str = "Data Chat", timeout: float = 5.0) -> int:
    """Starting the app again replaces the copy already running: ask its
    window to close (it saves its settings on the way out) and wait."""
    if not IS_WIN:
        return 0
    import time
    me = os.getpid()

    def find() -> list[int]:
        hits: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum(hwnd, _):
            n = user32.GetWindowTextLengthW(hwnd)
            if n == len(title):
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if buf.value == title and pid.value != me and user32.IsWindowVisible(hwnd):
                    hits.append(hwnd)
            return True
        user32.EnumWindows(_enum, 0)
        return hits

    old = find()
    WM_CLOSE = 0x0010
    for h in old:
        user32.PostMessageW(h, WM_CLOSE, 0, 0)
    end = time.time() + timeout
    while old and find() and time.time() < end:
        time.sleep(0.2)
    if old:
        time.sleep(0.5)   # let it finish writing its settings
    return len(old)


class Grabber:
    """Pixels of a screen rectangle: from the game window's own frame when
    window capture runs (sees through windows on top), else from the screen
    with mss (one instance per thread; mss >= 10.2 makes that safe)."""

    def __init__(self) -> None:
        self._sct = mss.mss()

    def grab(self, region: Region, origin: tuple[int, int] = (0, 0)) -> np.ndarray:
        if SOURCE.live():
            img = SOURCE.crop(region.left + origin[0], region.top + origin[1], region.width, region.height)
            if img is not None:
                return img
        shot = self._sct.grab(region.as_dict(*origin))
        # Array-interface conversion gives HWC uint8 BGRA; drop alpha for OpenCV.
        return np.asarray(shot)[:, :, :3].copy()

    def grab_full(self, origin_rect: WindowRect | None = None) -> np.ndarray:
        if origin_rect:
            r = Region(0, 0, origin_rect.width, origin_rect.height)
            return self.grab(r, (origin_rect.left, origin_rect.top))
        mon = self._sct.monitors[1]
        return np.asarray(self._sct.grab(mon))[:, :, :3].copy()

    def close(self) -> None:
        self._sct.close()
