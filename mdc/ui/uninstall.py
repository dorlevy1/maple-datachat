"""DataChat.exe --uninstall: the removal window, in the same look as setup."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QCheckBox, QHBoxLayout, QVBoxLayout, QWidget

from .. import setup_ops as ops
from . import setup_skin as sk


def run(app: QApplication, lang: str, quiet: bool = False) -> int:
    install_dir = str(Path(sys.argv[0]).resolve().parent)
    info = ops.read_info(install_dir) or ops.Installed(install_dir, "", False)
    if info.all_users and not ops.is_admin():
        ok = ops.run_elevated(sys.argv[0], ["--uninstall"] + (["--quiet"] if quiet else []))
        return 0 if ok else 1
    if quiet:
        ops.close_running()
        ops.uninstall(info, keep_data=True)
        return 0

    t = sk.strings(lang)
    d = Qt.RightToLeft if lang == "he" else Qt.LeftToRight
    app.setLayoutDirection(d)
    app.setStyleSheet(sk.qss())
    win = sk.SetupWindow("Data Chat")
    win.setLayoutDirection(d)
    win.set_texts(t["remove_t"], t["minimize"], t["close"])

    w, v = win.page()
    c, cv = sk.card()
    cv.setContentsMargins(22, 20, 22, 20)
    cv.setSpacing(16)
    head = QHBoxLayout()
    head.setSpacing(14)
    head.addWidget(sk.icon_box("trash", 60, 30, "badcircle", sk.DOWN))
    hv = QVBoxLayout()
    hv.setSpacing(2)
    hv.addWidget(sk.label(t["remove_q"], "h2"))
    hv.addWidget(sk.label(t["remove_sub"], "muted", wrap=True))
    head.addLayout(hv, 1)
    cv.addLayout(head)
    keep_box = QWidget()
    keep_box.setObjectName("feature")
    keep_box.setAttribute(Qt.WA_StyledBackground, True)
    kh = QVBoxLayout(keep_box)
    kh.setContentsMargins(12, 10, 12, 10)
    kh.setSpacing(2)
    keep = QCheckBox(t["keep"])
    keep.setChecked(True)
    kh.addWidget(keep)
    sub = sk.label(t["keep_sub"], "small", wrap=True)
    sub.setContentsMargins(30, 0, 30, 0)
    kh.addWidget(sub)
    cv.addWidget(keep_box)
    cv.addStretch(1)
    v.addWidget(c, 1)
    stay, remove = sk.button(t["stay"]), sk.button(t["remove"], "danger")
    stay.clicked.connect(win.close)
    v.addLayout(sk.footer(None, stay, remove))
    win.show_page(w)

    def do_remove() -> None:
        ops.close_running()
        ops.uninstall(info, keep_data=keep.isChecked())
        w2, v2 = win.page()
        c2, cv2 = sk.card()
        ok = sk.icon_box("check", 76, 38, "okcircle", sk.CREAM)
        cv2.addStretch(1)
        cv2.addWidget(ok, 0, Qt.AlignHCenter)
        h = sk.label(t["removed"], "h2")
        h.setAlignment(Qt.AlignHCenter)
        cv2.addWidget(h)
        s2 = sk.label(t["removed_sub"], "muted")
        s2.setAlignment(Qt.AlignHCenter)
        cv2.addWidget(s2)
        cv2.addStretch(1)
        v2.addWidget(c2, 1)
        fin = sk.button(t["close"])
        fin.clicked.connect(app.quit)
        v2.addLayout(sk.footer(None, fin))
        win.show_page(w2)
    remove.clicked.connect(do_remove)
    win.show()
    return app.exec()
