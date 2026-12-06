"""setup.exe: installs Data Chat in the app's own look.

    setup.exe                     the wizard
    setup.exe --go --dest D ...   resume after the administrator prompt
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import tempfile
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))     # run from source: the project root

from PySide6.QtCore import QLocale, Qt, QThread, Signal   # noqa: E402
from PySide6.QtGui import QIcon                           # noqa: E402
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFileDialog, QHBoxLayout,  # noqa: E402
                               QLabel, QLineEdit, QProgressBar, QVBoxLayout, QWidget)

from mdc import __version__, setup_ops as ops          # noqa: E402
from mdc.ui import setup_skin as sk                     # noqa: E402


def _exe_path() -> str:
    c = globals().get("__compiled__")
    return getattr(c, "original_argv0", None) or sys.argv[0]


def _resource(name: str) -> Path:
    """Files packed into setup.exe sit next to this module once unpacked."""
    for base in (HERE, HERE / "build", HERE.parent):
        p = base / name
        if p.exists():
            return p
    return HERE / name


LOG = Path(tempfile.gettempdir()) / "datachat-setup.log"


def _setup_log() -> None:
    handlers = [logging.FileHandler(LOG, encoding="utf-8")]
    beside = Path(_exe_path()).resolve().parent
    if (beside / "setup-debug.flag").exists():           # for testing a build
        handlers.append(logging.FileHandler(beside / "setup-log.txt", encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, handlers=handlers, format="%(asctime)s %(message)s")


class Job(QThread):
    step = Signal(int, str)          # index, 'run' | 'ok'
    progress = Signal(int, str)      # 0..1000, file name
    done = Signal(bool, str)

    def __init__(self, plan: ops.Plan, payload: Path, updating: bool) -> None:
        super().__init__()
        self.plan, self.payload, self.updating = plan, payload, updating
        self.cancel = False

    def run(self) -> None:
        p = self.plan
        dest = Path(p.dest)
        fresh = not dest.exists()
        try:
            self.step.emit(0, "run")
            total = ops.payload_size(self.payload)
            if ops.free_bytes(p.dest) < total * 1.05:
                return self.done.emit(False, "nospace")
            self.step.emit(0, "ok")

            self.step.emit(1, "run")
            ops.close_running()
            self.step.emit(1, "ok")

            self.step.emit(2, "run")
            old = None
            if dest.exists() and any(dest.iterdir()):
                try:
                    old = ops.move_aside(dest)
                except OSError as e:
                    logging.info("old version still in use: %s", e)
                    return self.done.emit(False, "inuse")
            try:
                ops.extract(self.payload, dest,
                            lambda d, t, n: self.progress.emit(int(d * 1000 / t), n),
                            lambda: self.cancel)
            except BaseException:
                if old is not None:          # put the previous version back
                    import shutil
                    shutil.rmtree(dest, ignore_errors=True)
                    old.rename(dest)
                    old = None
                raise
            finally:
                if old is not None:
                    import shutil
                    shutil.rmtree(old, ignore_errors=True)
            self.step.emit(2, "ok")

            self.step.emit(3, "run")
            try:
                shortcuts = ops.make_shortcuts(p)
            except Exception as e:      # not worth failing the install over
                logging.info("shortcuts failed: %s", e)
                shortcuts = []
            self.step.emit(3, "ok")

            self.step.emit(4, "run")
            ops.register(p, total)
            ops.write_info(p, shortcuts)
            ops.set_language(p.lang)
            self.step.emit(4, "ok")
            logging.info("installed %s to %s", __version__, p.dest)
            self.done.emit(True, "")
        except ops.Cancelled:
            if fresh:
                import shutil
                shutil.rmtree(dest, ignore_errors=True)
            self.done.emit(False, "cancelled")
        except Exception as e:
            logging.error(traceback.format_exc())
            self.done.emit(False, str(e))


class Setup:
    def __init__(self, args) -> None:
        self.args = args
        self.payload = Path(args.payload) if args.payload else _resource("payload.zip")
        self.existing = ops.find_installed()
        sys_he = QLocale.system().language() == QLocale.Hebrew
        self.lang = args.lang or ("he" if sys_he else "en")
        self.detected = args.lang is None
        all_users = bool(args.all_users or (self.existing and self.existing.all_users))
        dest = args.dest or (self.existing.dest if self.existing else ops.default_dest(all_users))
        opts = set((args.opts or "desktop,start").split(","))
        self.plan = ops.Plan(dest=dest, all_users=all_users, desktop="desktop" in opts,
                             start_menu="start" in opts, autostart="auto" in opts, lang=self.lang)
        self.win = sk.SetupWindow("Data Chat")
        self.win.closeEvent = self._on_close
        self.job: Job | None = None
        if args.go:
            self._apply_lang()
            self.page_progress()
        else:
            self.page_lang()
        self.win.show()

    # ---------- helpers ----------
    @property
    def t(self) -> dict[str, str]:
        return sk.strings(self.lang)

    def _apply_lang(self) -> None:
        d = Qt.RightToLeft if self.lang == "he" else Qt.LeftToRight
        QApplication.instance().setLayoutDirection(d)
        self.win.setLayoutDirection(d)
        self.plan.lang = self.lang
        self.win.set_texts(self.t["setup"], self.t["minimize"], self.t["close"])

    def _on_close(self, e) -> None:
        if self.job and self.job.isRunning():
            self.job.cancel = True
            self.job.wait(5000)
        e.accept()

    # ---------- 0: language ----------
    def page_lang(self) -> None:
        w, v = self.win.page()
        self.win.setLayoutDirection(Qt.LeftToRight)
        self.win.set_texts("Data Chat", "Minimize · מזער", "Close · סגור")
        c, cv = sk.card()
        cv.setSpacing(10)
        top = QVBoxLayout()
        top.setSpacing(0)
        ic = sk.icon_box("globe", 50, 24, "logo_l", sk.CREAM)
        ic.setObjectName("badcircle")
        ic.setPixmap(sk.svg_pixmap("globe", 24, sk.WOOD, 2.2))
        top.addWidget(ic, 0, Qt.AlignHCenter)
        h1 = sk.label(sk.strings("he")["lang_he"], "h2")
        h1.setAlignment(Qt.AlignHCenter)
        h1.setLayoutDirection(Qt.RightToLeft)
        h2 = sk.label(sk.S["en"]["lang_en"], "h3")
        h2.setAlignment(Qt.AlignHCenter)
        top.addWidget(h1)
        top.addWidget(h2)
        cv.addLayout(top)
        group = QButtonGroup(w)
        row = QHBoxLayout()
        row.setSpacing(12)
        en = sk.Choice("English", sk.S["en"]["en_sub"], group, Qt.LeftToRight)
        he = sk.Choice("עברית", sk.S["he"]["he_sub"], group, Qt.RightToLeft)
        row.addWidget(en)
        row.addWidget(he)
        cv.addLayout(row)
        (he if self.lang == "he" else en).radio.setChecked(True)
        if self.detected:
            pill = sk.label(sk.S["en"]["detected"], "pill")
            cv.addWidget(pill, 0, Qt.AlignHCenter)
        cv.addStretch(1)
        v.addWidget(c, 1)
        go = sk.button(sk.S["en"]["cont_both"])

        def pick() -> None:
            self.lang = "he" if he.radio.isChecked() else "en"
            self._apply_lang()
            self.page_welcome()
        go.clicked.connect(pick)
        v.addLayout(sk.footer(sk.label(sk.S["en"]["later"], "foot"), go))
        self.win.show_page(w)

    # ---------- 1: welcome ----------
    def page_welcome(self) -> None:
        t = self.t
        w, v = self.win.page()
        c, cv = sk.card()
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(sk.icon_box("logo", 68, 38, "logo_l", sk.CREAM))
        hv = QVBoxLayout()
        hv.setSpacing(2)
        hv.addWidget(sk.label("Data Chat", "h1"))
        hv.addWidget(sk.label(t["tagline"], "muted", wrap=True))
        head.addLayout(hv, 1)
        cv.addLayout(head)
        for ic, a, b in (("trend", "f1", "f1s"), ("map", "f2", "f2s"), ("eye", "f3", "f3s")):
            cv.addWidget(sk.feature(ic, t[a], t[b]))
        if self.existing:
            cv.addWidget(sk.label(t["update_note"].format(old=self.existing.version), "b", wrap=True))
        cv.addStretch(1)
        v.addWidget(c, 1)
        left = QWidget()
        lh = QHBoxLayout(left)
        lh.setContentsMargins(0, 0, 0, 0)
        lh.setSpacing(10)
        lh.addWidget(sk.dots(4, 0))
        lh.addWidget(sk.label(t["version"].format(v=__version__), "foot"))
        cancel, nxt = sk.button(t["cancel"], "secondary"), sk.button(t["continue"])
        cancel.clicked.connect(self.win.close)
        nxt.clicked.connect(self.page_options)
        v.addLayout(sk.footer(left, cancel, nxt))
        self.win.show_page(w)

    # ---------- 2: options ----------
    def page_options(self) -> None:
        t = self.t
        w, v = self.win.page()
        c, cv = sk.card()
        cv.setSpacing(6)
        cv.setContentsMargins(18, 12, 18, 14)
        cv.addWidget(sk.label(t["where"], "h2"))
        row = QHBoxLayout()
        path = QLineEdit(self.plan.dest)
        path.setLayoutDirection(Qt.LeftToRight)
        browse = sk.button(t["browse"], "small")
        row.addWidget(path, 1)
        row.addWidget(browse)
        cv.addLayout(row)
        need = sk.label("", "small")
        cv.addWidget(need)
        try:
            total = ops.payload_size(self.payload)
        except Exception:
            total = 0

        def refresh_need() -> None:
            need.setText(t["need"].format(mb=max(1, total // 2**20), free=ops.free_bytes(path.text()) // 2**30))
        refresh_need()
        path.textChanged.connect(lambda _: refresh_need())

        def pick_dir() -> None:
            d = QFileDialog.getExistingDirectory(self.win, t["where"], path.text())
            if d:
                d = str(Path(d))
                path.setText(d if Path(d).name == "Data Chat" else str(Path(d) / "Data Chat"))
        browse.clicked.connect(pick_dir)

        cv.addWidget(sk.label(t["for_whom"], "b"))
        group = QButtonGroup(w)
        srow = QHBoxLayout()
        srow.setSpacing(8)
        me = sk.Choice(t["me"], t["me_sub"], group)
        al = sk.Choice(t["all"], t["all_sub"], group)
        for ch in (me, al):
            ch.findChild(QLabel, "h2").setObjectName("b")
            srow.addWidget(ch)
        cv.addLayout(srow)
        (al if self.plan.all_users else me).radio.setChecked(True)
        locked = self.existing is not None          # an update stays where it is

        def scope_changed() -> None:
            all_users = al.radio.isChecked()
            if not locked and path.text() in (ops.default_dest(True), ops.default_dest(False)):
                path.setText(ops.default_dest(all_users))
        al.radio.toggled.connect(lambda _: scope_changed())
        if locked:
            for wdg in (me, al, path, browse):
                wdg.setEnabled(False)

        desk, start, auto = QCheckBox(t["desk"]), QCheckBox(t["start"]), QCheckBox(t["auto"])
        desk.setChecked(self.plan.desktop)
        start.setChecked(self.plan.start_menu)
        auto.setChecked(self.plan.autostart)
        cv.addSpacing(4)
        for cb in (desk, start, auto):
            cv.addWidget(cb)
        err = sk.label("", "err", wrap=True)
        err.hide()
        cv.addWidget(err)
        cv.addStretch(1)
        v.addWidget(c, 1)

        back = sk.button(t["back"], "secondary")
        go = sk.button(t["update"] if self.existing else t["install"])
        back.clicked.connect(self.page_welcome)

        def start_install() -> None:
            self.plan.dest = path.text().strip()
            self.plan.all_users = al.radio.isChecked()
            self.plan.desktop, self.plan.start_menu = desk.isChecked(), start.isChecked()
            self.plan.autostart = auto.isChecked()
            if self.plan.all_users and not ops.is_admin():
                opts = ",".join(k for k, on in (("desktop", desk.isChecked()), ("start", start.isChecked()),
                                                 ("auto", auto.isChecked())) if on)
                ok = ops.run_elevated(_exe_path(), ["--go", "--all-users", "--lang", self.lang,
                                                    "--dest", self.plan.dest, "--opts", opts or "none"])
                if ok:
                    QApplication.instance().quit()
                else:
                    err.setText(t["all_sub"])
                    err.show()
                return
            self.page_progress()
        go.clicked.connect(start_install)
        v.addLayout(sk.footer(sk.dots(4, 1), back, go))
        self.win.show_page(w)

    # ---------- 3: progress ----------
    def page_progress(self) -> None:
        t = self.t
        w, v = self.win.page()
        c, cv = sk.card()
        cv.addWidget(sk.label(t["updating"] if self.existing else t["installing"], "h2"))
        cv.addWidget(sk.label(t["keep_playing"], "muted"))
        now = sk.label(t["s1"], "b")
        cv.addWidget(now)
        bar = QProgressBar()
        bar.setRange(0, 1000)
        bar.setFormat("%p%")
        cv.addWidget(bar)
        marks: list[QLabel] = []
        texts: list[QLabel] = []
        for key in ("s1", "s2", "s3", "s4", "s5"):
            h = QHBoxLayout()
            h.setSpacing(10)
            m = QLabel()
            m.setFixedSize(24, 24)
            m.setAlignment(Qt.AlignCenter)
            tx = sk.label(t[key], "muted")
            h.addWidget(m)
            h.addWidget(tx, 1)
            cv.addLayout(h)
            marks.append(m)
            texts.append(tx)
            self._mark(m, tx, "wait")
        cv.addStretch(1)
        v.addWidget(c, 1)
        cancel = sk.button(t["cancel"], "secondary")
        v.addLayout(sk.footer(sk.dots(4, 2), cancel))
        self.win.show_page(w)

        self.job = Job(self.plan, self.payload, self.existing is not None)
        cancel.clicked.connect(lambda: setattr(self.job, "cancel", True))

        def on_step(i: int, state: str) -> None:
            self._mark(marks[i], texts[i], state)
            if state == "run":
                now.setText(texts[i].text())
                bar.setValue({0: 10, 1: 30, 2: 60, 3: 960, 4: 980}[i])

        def on_progress(p: int, name: str) -> None:
            bar.setValue(60 + int(p * 0.89))
            now.setText(t["copying"].format(name=Path(name).name))

        def on_done(ok: bool, msg: str) -> None:
            if ok:
                bar.setValue(1000)
                self.page_done()
            elif msg == "cancelled":
                self.win.close()
            else:
                self.page_fail(t.get(msg, msg))
        self.job.step.connect(on_step)
        self.job.progress.connect(on_progress)
        self.job.done.connect(on_done)
        self.job.start()

    def _mark(self, m: QLabel, tx: QLabel, state: str) -> None:
        if state == "ok":
            m.setStyleSheet(f"background:{sk.UP}; border:2px solid #155224; border-radius:12px;")
            m.setPixmap(sk.svg_pixmap("check", 13, sk.CREAM, 3.4))
            tx.setObjectName("b")
        elif state == "run":
            m.setStyleSheet(f"background:{sk.ORANGE}; border:2px solid {sk.WOOD_D}; border-radius:12px;")
            m.setPixmap(sk.QPixmap())
            tx.setObjectName("b")
        else:
            m.setStyleSheet(f"background:{sk.CREAM}; border:2px solid #c9a46a; border-radius:12px;")
            tx.setObjectName("muted")
        tx.style().unpolish(tx)
        tx.style().polish(tx)

    # ---------- 4: done / failed ----------
    def page_done(self) -> None:
        t = self.t
        w, v = self.win.page()
        c, cv = sk.card()
        cv.setSpacing(10)
        ok = sk.icon_box("check", 76, 38, "okcircle", sk.CREAM)
        ok.setPixmap(sk.svg_pixmap("check", 38, sk.CREAM, 3))
        cv.addWidget(ok, 0, Qt.AlignHCenter)
        h = sk.label(t["done_u"] if self.existing else t["done"], "h2")
        h.setAlignment(Qt.AlignHCenter)
        cv.addWidget(h)
        if self.plan.desktop:
            s = sk.label(t["done_sub"], "muted")
            s.setAlignment(Qt.AlignHCenter)
            cv.addWidget(s)
        if not self.existing:
            tip = QWidget()
            tip.setObjectName("tip")
            tip.setAttribute(Qt.WA_StyledBackground, True)
            th = QHBoxLayout(tip)
            th.setContentsMargins(12, 10, 12, 10)
            th.setSpacing(12)
            key = sk.label("Win + Shift + S", "key")
            key.setLayoutDirection(Qt.LeftToRight)
            th.addWidget(key)
            th.addWidget(sk.label(t["tip"], "b", wrap=True), 1)
            cv.addWidget(tip)
        launch = QCheckBox(t["launch"])
        launch.setChecked(True)
        cv.addWidget(launch, 0, Qt.AlignHCenter)
        cv.addStretch(1)
        v.addWidget(c, 1)
        fin = sk.button(t["finish"])

        def finish() -> None:
            if launch.isChecked():
                ops.launch(self.plan.dest)
            QApplication.instance().quit()
        fin.clicked.connect(finish)
        v.addLayout(sk.footer(sk.dots(4, 3), fin))
        self.win.show_page(w)

    def page_fail(self, message: str) -> None:
        t = self.t
        w, v = self.win.page()
        c, cv = sk.card()
        head = QHBoxLayout()
        head.setSpacing(14)
        bad = sk.icon_box("alert", 60, 30, "badcircle", sk.DOWN)
        head.addWidget(bad)
        head.addWidget(sk.label(t["fail"], "h2"), 1)
        cv.addLayout(head)
        cv.addWidget(sk.label(message, "err", wrap=True))
        log = sk.label(str(LOG), "small", wrap=True)
        log.setLayoutDirection(Qt.LeftToRight)
        log.setTextInteractionFlags(Qt.TextSelectableByMouse)
        cv.addWidget(log)
        cv.addStretch(1)
        v.addWidget(c, 1)
        close, retry = sk.button(t["close"], "secondary"), sk.button(t["retry"])
        close.clicked.connect(QApplication.instance().quit)
        retry.clicked.connect(self.page_options)
        v.addLayout(sk.footer(None, close, retry))
        self.win.show_page(w)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=("he", "en"))
    ap.add_argument("--dest")
    ap.add_argument("--all-users", action="store_true")
    ap.add_argument("--opts")
    ap.add_argument("--go", action="store_true")
    ap.add_argument("--payload")
    args, _ = ap.parse_known_args()
    _setup_log()
    if os.name == "nt":
        try:   # our own taskbar icon instead of python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DataChat.Setup")
        except Exception:
            pass
    app = QApplication(sys.argv)
    assets = _resource("assets")
    sk.load_fonts(assets)
    app.setStyleSheet(sk.qss())
    if (assets / "icon.png").exists():
        app.setWindowIcon(QIcon(str(assets / "icon.png")))
    s = Setup(args)   # noqa: F841 (keeps the wizard alive)
    _close_splash()
    sys.exit(app.exec())


def _close_splash() -> None:
    """setup.exe shows a splash while it unpacks; drop it once we're on screen."""
    parent = os.environ.get("NUITKA_ONEFILE_PARENT")
    if parent:
        f = Path(tempfile.gettempdir()) / f"onefile_{int(parent)}_splash_feedback.tmp"
        try:
            f.unlink()
        except OSError:
            pass


if __name__ == "__main__":
    main()
