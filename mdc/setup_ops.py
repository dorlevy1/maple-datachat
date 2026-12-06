"""Install / update / uninstall operations, shared by setup.exe and by
DataChat.exe --uninstall. Plain Python (zipfile, winreg, one PowerShell call
for shortcuts), no Qt, so it can be tested on its own."""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import APP_NAME, PUBLISHER, __version__

IS_WIN = sys.platform == "win32"
EXE_NAME = "DataChat.exe"
REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\DataChat"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
INFO_FILE = "install.json"
NO_WINDOW = 0x08000000


@dataclass
class Plan:
    dest: str
    all_users: bool = False
    desktop: bool = True
    start_menu: bool = True
    autostart: bool = False
    lang: str = "he"


@dataclass
class Installed:
    dest: str
    version: str
    all_users: bool
    shortcuts: list[str] = field(default_factory=list)


class Cancelled(Exception):
    pass


# ---------- where things go ----------
def default_dest(all_users: bool) -> str:
    if all_users:
        base = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files"
    else:
        base = str(Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Programs")
    return str(Path(base) / APP_NAME)


def is_admin() -> bool:
    if not IS_WIN:
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def run_elevated(exe: str, args: list[str]) -> bool:
    """Start exe again with administrator rights (Windows shows its prompt)."""
    params = subprocess.list2cmdline(args)
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    return r > 32


def free_bytes(path: str) -> int:
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return 0


# ---------- what is installed ----------
def _reg_root(all_users: bool):
    import winreg
    return winreg.HKEY_LOCAL_MACHINE if all_users else winreg.HKEY_CURRENT_USER


def find_installed() -> Installed | None:
    """An existing install (current user first, then all users)."""
    if not IS_WIN:
        return None
    import winreg
    for all_users in (False, True):
        try:
            with winreg.OpenKey(_reg_root(all_users), REG_KEY) as k:
                dest = winreg.QueryValueEx(k, "InstallLocation")[0]
                ver = winreg.QueryValueEx(k, "DisplayVersion")[0]
        except OSError:
            continue
        info = read_info(dest)
        if info:
            return info
        return Installed(dest, ver, all_users)
    return None


def read_info(dest: str | Path) -> Installed | None:
    try:
        d = json.loads((Path(dest) / INFO_FILE).read_text(encoding="utf-8"))
        return Installed(**d)
    except Exception:
        return None


# ---------- install ----------
def payload_size(payload: Path) -> int:
    with zipfile.ZipFile(payload) as z:
        return sum(i.file_size for i in z.infolist())


def close_running(timeout: float = 8.0) -> None:
    """Ask a running Data Chat to close (it saves its settings) and wait."""
    stop_running(timeout)


def _close_windows(title: str = "Data Chat", timeout: float = 8.0) -> int:
    from ctypes import wintypes
    user32 = ctypes.windll.user32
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
    for h in old:
        user32.PostMessageW(h, 0x0010, 0, 0)    # WM_CLOSE
    end = time.time() + timeout
    while old and find() and time.time() < end:
        time.sleep(0.2)
    if old:
        time.sleep(1.0)                          # let it write its settings and exit
    return len(old)


def stop_running(timeout: float = 12.0) -> None:
    """Close Data Chat politely (it saves its settings), wait for the process
    to be gone, and end it if it hangs: an update can't replace files that a
    living process still holds."""
    if not IS_WIN:
        return
    _close_windows(timeout=4.0)
    end = time.time() + timeout
    while _running_pids() and time.time() < end:
        time.sleep(0.3)
    if _running_pids():
        subprocess.run(["taskkill", "/F", "/T", "/IM", EXE_NAME], capture_output=True, creationflags=NO_WINDOW)
        end = time.time() + 5
        while _running_pids() and time.time() < end:
            time.sleep(0.3)


def _running_pids() -> list[int]:
    r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE_NAME}", "/FO", "CSV", "/NH"],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    pids = []
    for line in r.stdout.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == EXE_NAME.lower() and parts[1].isdigit():
            pids.append(int(parts[1]))
    return pids


def move_aside(dest: Path, tries: int = 12) -> Path | None:
    """Before an update: rename the old program folder in one step. If any of
    its files is still in use the rename fails and nothing is touched, so a
    failed update never leaves a half-deleted install behind."""
    if not dest.exists():
        return None
    old = dest.with_name(dest.name + f".old-{int(time.time())}")
    last: Exception | None = None
    for _ in range(tries):
        try:
            dest.rename(old)
            return old
        except OSError as e:
            last = e
            time.sleep(0.5)
    raise OSError(f"files are in use: {last}")


def clear_folder(dest: Path, tries: int = 10) -> None:
    """Empty a folder (used for a leftover, half-deleted install)."""
    if not dest.exists():
        return
    last: Exception | None = None
    for _ in range(tries):
        try:
            for p in dest.iterdir():
                if p.is_dir():
                    shutil.rmtree(p)
                else:
                    p.unlink()
            return
        except OSError as e:
            last = e
            time.sleep(0.5)
    raise OSError(f"files are in use: {last}")


def extract(payload: Path, dest: Path, progress=None, cancelled=lambda: False) -> int:
    """Unpack the program. progress(done_bytes, total_bytes, name)."""
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(payload) as z:
        infos = z.infolist()
        total = sum(i.file_size for i in infos) or 1
        done = 0
        root = dest.resolve()
        for i in infos:
            if cancelled():
                raise Cancelled()
            target = (dest / i.filename).resolve()
            if root not in target.parents and target != root:
                raise ValueError(f"bad path in payload: {i.filename}")
            if i.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(target, "wb") as out:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total, i.filename)
                    if cancelled():
                        raise Cancelled()
    return total


def _ps(script: str) -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", script], capture_output=True, text=True, creationflags=NO_WINDOW,
                       timeout=60)
    if r.returncode != 0:
        raise OSError(r.stderr.strip() or "powershell failed")
    return r.stdout


def make_shortcuts(plan: Plan) -> list[str]:
    exe = str(Path(plan.dest) / EXE_NAME)
    folders = []
    if plan.desktop:
        folders.append("CommonDesktopDirectory" if plan.all_users else "Desktop")
    if plan.start_menu:
        folders.append("CommonPrograms" if plan.all_users else "Programs")
    if not folders:
        return []
    q = lambda s: "'" + s.replace("'", "''") + "'"
    lines = ["$ws = New-Object -ComObject WScript.Shell"]
    for f in folders:
        lines += [f"$p = Join-Path ([Environment]::GetFolderPath({q(f)})) {q(APP_NAME + '.lnk')}",
                  "$s = $ws.CreateShortcut($p)",
                  f"$s.TargetPath = {q(exe)}",
                  f"$s.WorkingDirectory = {q(plan.dest)}",
                  f"$s.IconLocation = {q(exe + ',0')}",
                  "$s.Description = 'Data Chat'",
                  "$s.Save()",
                  "Write-Output $p"]
    out = _ps("; ".join(lines))
    return [l.strip() for l in out.splitlines() if l.strip().lower().endswith(".lnk")]


def register(plan: Plan, size_bytes: int) -> None:
    import winreg
    exe = str(Path(plan.dest) / EXE_NAME)
    with winreg.CreateKeyEx(_reg_root(plan.all_users), REG_KEY, 0, winreg.KEY_WRITE) as k:
        vals = {
            "DisplayName": APP_NAME,
            "DisplayVersion": __version__,
            "Publisher": PUBLISHER,
            "DisplayIcon": f"{exe},0",
            "InstallLocation": plan.dest,
            "UninstallString": f'"{exe}" --uninstall',
            "QuietUninstallString": f'"{exe}" --uninstall --quiet',
        }
        for name, v in vals.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, v)
        winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, int(size_bytes // 1024))
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    set_autostart(plan.all_users, exe if plan.autostart else None)


def set_autostart(all_users: bool, exe: str | None) -> None:
    import winreg
    try:
        with winreg.CreateKeyEx(_reg_root(all_users), RUN_KEY, 0, winreg.KEY_WRITE) as k:
            if exe:
                winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, f'"{exe}"')
            else:
                try:
                    winreg.DeleteValue(k, APP_NAME)
                except OSError:
                    pass
    except OSError:
        pass


def write_info(plan: Plan, shortcuts: list[str]) -> None:
    info = Installed(plan.dest, __version__, plan.all_users, shortcuts)
    (Path(plan.dest) / INFO_FILE).write_text(json.dumps(asdict(info), indent=1), encoding="utf-8")


def set_language(lang: str) -> None:
    """The language picked in setup is the app's language too."""
    d = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    p = d / "config.json"
    try:
        cfg = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:
        cfg = {}
    cfg["lang"] = lang
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def launch(dest: str) -> None:
    exe = Path(dest) / EXE_NAME
    if IS_WIN:
        # not as a child of setup.exe: it must outlive the installer
        subprocess.Popen([str(exe)], cwd=dest, creationflags=0x00000008 | 0x00000200,
                         close_fds=True)


# ---------- uninstall ----------
def uninstall(info: Installed, keep_data: bool) -> None:
    """Remove shortcuts and registry entries now; the program folder goes
    once this process has exited (a running exe can't delete itself)."""
    import winreg
    for s in info.shortcuts:
        try:
            Path(s).unlink()
        except OSError:
            pass
    try:
        winreg.DeleteKey(_reg_root(info.all_users), REG_KEY)
    except OSError:
        pass
    set_autostart(info.all_users, None)
    if not keep_data:
        shutil.rmtree(Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME, ignore_errors=True)
    _delete_after_exit(Path(info.dest))


def _delete_after_exit(folder: Path) -> None:
    pid = os.getpid()
    script = Path(tempfile.gettempdir()) / f"datachat-uninstall-{pid}.cmd"
    script.write_text(
        "@echo off\r\n"
        f":wait\r\ntasklist /FI \"PID eq {pid}\" | find \"{pid}\" >nul && (timeout /t 1 /nobreak >nul & goto wait)\r\n"
        f"rmdir /s /q \"{folder}\"\r\n"
        "del \"%~f0\"\r\n", encoding="utf-8")
    subprocess.Popen(["cmd", "/c", str(script)], creationflags=NO_WINDOW | 0x00000008,
                     close_fds=True, cwd=tempfile.gettempdir())
