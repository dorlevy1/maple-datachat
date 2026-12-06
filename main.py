"""Maple Data Chat: a read-only screen overlay for MapleStory Classic World.

    python main.py                  run the overlay (calibrates first time)
    python main.py --calibrate      mark the screen regions again
    python main.py --test IMAGE     run the readers on a screenshot, print results
"""
from __future__ import annotations

import argparse
import sys


def run_test(path: str) -> None:
    import cv2

    from mdc import minimap, parsers
    from mdc.config import Config
    from mdc.ocr import Ocr, merge_wrapped

    cfg = Config.load()
    img = cv2.imread(path)
    if img is None:
        sys.exit(f"can't read {path}")
    ocr = Ocr(upscale=cfg.ocr_upscale)
    regions = cfg.regions or {}
    if not regions:
        print("No regions saved: reading the whole image as chat.")
        for t in merge_wrapped(ocr.read_lines(img)):
            print(" ", parsers.parse_chat(t))
        return
    for name, r in regions.items():
        crop = img[r.top:r.top + r.height, r.left:r.left + r.width]
        print(f"[{name}]")
        if name == "minimap":
            print("  players:", minimap.count_players(crop))
            continue
        lines = merge_wrapped(ocr.read_lines(crop)) if name == "chat" else [l.text for l in ocr.read_lines(crop)]
        for t in lines:
            parsed = {"expbar": parsers.parse_expbar, "pickups": parsers.parse_pickup,
                      "chat": parsers.parse_chat, "channel": parsers.parse_channel}.get(name, lambda x: x)(t)
            print(f"  {t!r} -> {parsed}")


def _install_error_log() -> None:
    """pythonw has no console: send every uncaught error to data/error.log."""
    import logging
    import traceback

    from mdc.config import app_dir

    logging.basicConfig(filename=app_dir() / "error.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")

    def hook(t, v, tb):
        logging.error("".join(traceback.format_exception(t, v, tb)))
    sys.excepthook = hook
    if sys.stdout is None:  # pythonw
        sys.stdout = sys.stderr = open(app_dir() / "output.log", "a", encoding="utf-8", buffering=1)


def _load_assets(app) -> None:
    """Bundled fonts (so the window looks the same on every PC) and the icon."""
    from PySide6.QtGui import QFont, QFontDatabase, QIcon

    from mdc.config import assets_dir
    a = assets_dir()
    for f in sorted((a / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))
    for fam in ("Nunito", "Fredoka"):
        QFont.insertSubstitution(fam, "Varela Round")   # Hebrew letters
    if (a / "icon.png").exists():
        app.setWindowIcon(QIcon(str(a / "icon.png")))


def _import_legacy() -> None:
    """First start of the installed app: bring over the settings (screen
    regions, language) and history from a copy that ran from source."""
    import shutil
    from pathlib import Path

    from mdc.config import app_dir, is_compiled
    import json
    dest = app_dir()
    cfg_path = dest / "config.json"
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    except Exception:
        cfg = {}
    if not is_compiled() or cfg.get("regions"):
        return
    for old in (Path.home() / "Desktop" / "maple-datachat" / "data",
                Path.home() / "OneDrive" / "Desktop" / "maple-datachat" / "data"):
        if (old / "config.json").exists():
            try:
                merged = json.loads((old / "config.json").read_text(encoding="utf-8"))
                if cfg.get("lang"):            # the language picked in setup wins
                    merged["lang"] = cfg["lang"]
                cfg_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
                if not (dest / "datachat.sqlite3").exists():
                    shutil.copy2(old / "datachat.sqlite3", dest / "datachat.sqlite3")
            except Exception:
                pass
            return


def _selftest(out: str) -> None:
    """build.bat runs the compiled program once with this, to catch a module
    or data file the compiler left out before it goes into setup.exe."""
    import json
    import time
    import traceback
    res: dict = {}

    def check(name, fn):
        t0 = time.time()
        try:
            res[name] = {"ok": True, "value": fn(), "s": round(time.time() - t0, 2)}
        except Exception:
            res[name] = {"ok": False, "error": traceback.format_exc(limit=4)}

    def ocr():
        import cv2
        import numpy as np

        from mdc.ocr import Ocr
        img = np.full((60, 420, 3), 255, np.uint8)
        cv2.putText(img, "EXP 15,712 [33.28%]", (8, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
        return " ".join(l.text for l in Ocr(upscale=1.0).read_lines(img))

    def capture():
        from mdc.capture import Grabber
        from mdc.config import Region
        g = Grabber()
        shape = g.grab(Region(0, 0, 50, 40)).shape
        g.close()
        return list(shape)

    def wgc():
        import windows_capture  # noqa: F401
        return "import ok"

    def qt():
        from PySide6.QtSvg import QSvgRenderer  # noqa: F401
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        _load_assets(app)
        from PySide6.QtGui import QFontDatabase
        return [f for f in QFontDatabase.families() if f in ("Nunito", "Fredoka", "Varela Round")]

    def data():
        from mdc.config import assets_dir
        from mdc.gamedata import GameData
        return {"assets": str(assets_dir()), "mobs": len(GameData().mobs)}

    def fuzzy():
        from rapidfuzz import fuzz
        return fuzz.ratio("Blue Potion", "Blue Pot1on")

    for name, fn in (("ocr", ocr), ("capture", capture), ("window_capture", wgc), ("qt", qt),
                     ("gamedata", data), ("rapidfuzz", fuzzy)):
        check(name, fn)
    res["all_ok"] = all(v["ok"] for v in res.values() if isinstance(v, dict))
    from pathlib import Path
    Path(out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    sys.exit(0 if res["all_ok"] else 1)


def _uninstall(quiet: bool) -> None:
    """Started from Windows' Installed apps (or the Start menu entry)."""
    from PySide6.QtWidgets import QApplication

    from mdc.config import Config
    from mdc.ui import uninstall
    app = QApplication(sys.argv)
    _load_assets(app)
    lang = Config.load().lang or "en"
    sys.exit(uninstall.run(app, lang, quiet))


def main() -> None:
    _install_error_log()
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--test", metavar="IMAGE")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--selftest", metavar="OUT")
    ap.add_argument("--quiet", action="store_true")
    args, _ = ap.parse_known_args()
    if args.test:
        return run_test(args.test)
    if args.uninstall:
        return _uninstall(args.quiet)
    if args.selftest:
        return _selftest(args.selftest)

    from PySide6.QtWidgets import QApplication

    from mdc.capture import Grabber, find_game_window
    from mdc.config import Config
    from mdc.ui.calibrate import Calibrator
    from mdc.ui.overlay import Overlay
    from mdc.worker import Worker

    from PySide6.QtCore import QLocale, Qt

    from mdc import i18n

    from mdc.capture import close_other_instances
    close_other_instances()         # a second start replaces the running copy

    from PySide6.QtCore import QCoreApplication, Qt as _Qt
    QCoreApplication.setAttribute(_Qt.AA_ShareOpenGLContexts)   # the meso.watch tab's web engine needs it
    app = QApplication(sys.argv)
    app.setApplicationName("Data Chat")
    _load_assets(app)
    _import_legacy()
    cfg = Config.load()
    if not cfg.lang:   # first run: follow Windows, changeable any time
        cfg.lang = "he" if QLocale.system().language() == QLocale.Hebrew else "en"
        cfg.save()
    i18n.set_lang(cfg.lang)
    from mdc.wgc import SOURCE
    SOURCE.enabled = cfg.window_capture
    app.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
    state: dict = {}

    def set_lang(code: str) -> None:
        """Rebuild the window in the new language (session numbers restart)."""
        cfg.lang = code
        cfg.save()
        i18n.set_lang(code)
        app.setLayoutDirection(Qt.RightToLeft if i18n.is_rtl() else Qt.LeftToRight)
        ov = state.get("overlay")
        pos = ov.pos() if ov else None
        if ov:
            ov.close()
        start_overlay()
        if pos is not None:
            state["overlay"].move(pos)

    def start_overlay() -> None:
        worker = Worker(cfg)
        ov = Overlay(cfg, worker, on_calibrate=lambda: onboard(restart=True),
                     on_manual=lambda: calibrate(restart=True), on_lang=set_lang)
        state.update(worker=worker, overlay=ov)
        if len(cfg.overlay_pos) == 2:
            from PySide6.QtCore import QPoint
            p = QPoint(*cfg.overlay_pos)
            if app.screenAt(p + QPoint(40, 20)):      # still on a connected monitor
                ov.move(p)
        ov.show()
        from mdc.capture import exclude_from_capture
        exclude_from_capture(ov)     # never covers what we read, never shows in a crop
        worker.start()

    def calibrate(restart: bool = False) -> None:
        if restart and "overlay" in state:
            state["overlay"].close()
        import logging

        from PySide6.QtCore import QPoint
        win = find_game_window(cfg.window_title)
        logging.info("calibrate: game window %s", win)
        grab = Grabber()
        frame = grab.grab_full(win)
        grab.close()
        screen = None
        if win:  # open the setup screen on the monitor the game is on
            screen = app.screenAt(QPoint(win.left + win.width // 2, win.top + win.height // 2))
        cal = Calibrator(cfg, frame, screen)
        state["cal"] = cal

        def finished(ok: bool) -> None:
            if ok or not cfg.missing_regions():
                start_overlay()
            else:
                app.quit()
        cal.done.connect(finished)

    def onboard(restart: bool = False) -> None:
        """Small setup window: crop each region with Win+Shift+S."""
        from mdc.ui.onboarding import Onboarding
        if restart and "overlay" in state:
            state["overlay"].close()
        ob = Onboarding(cfg)
        state["onboarding"] = ob

        def finished(ok: bool) -> None:
            if ok or not cfg.missing_regions():
                start_overlay()
            else:
                app.quit()
        ob.finished.connect(finished)
        ob.show()

    if args.calibrate:
        calibrate()
    elif cfg.missing_regions():
        onboard()
    else:
        start_overlay()
    code = app.exec()
    # Leave for sure: the native window-capture thread and OCR threads must
    # not keep a closed Data Chat alive (an update needs its files free).
    try:
        SOURCE.stop()
    except Exception:
        pass
    import logging
    import os
    logging.shutdown()
    os._exit(code)


if __name__ == "__main__":
    main()
